"""Offline workspace integration checks. Never initialize a live provider."""
import json
import os
from threading import Event
from time import monotonic, sleep
import unittest
from unittest.mock import Mock, patch

from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import web_ui
from intent_classifier import IntentResult
from vpn_agent import DiagnosticDecision


def wait(desk, predicate):
    end = monotonic() + 40
    while monotonic() < end:
        data = desk.snapshot()
        if predicate(data):
            return data
        sleep(.03)
    raise AssertionError("Workspace event timeout")


def turn(desk, text):
    desk.command(dict(action="reply", text=text))
    return wait(desk, lambda data: data["session"]["phase"] != "thinking")["session"]


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="synthetic-openai",
                                    ELEVENLABS_API_KEY="synthetic-eleven",
                                    ELEVENLABS_AGENT_ID="synthetic-agent"))
        self.enterContext(patch("web_ui.ElevenLabs"))
        self.classifier = self.enterContext(patch("workflow.classify_intent"))
        self.diagnose = self.enterContext(patch("vpn_agent.analyze_diagnostics"))
        self.desk = web_ui.Workspace()

    def start(self):
        self.desk.command(dict(action="start", mode="text"))

    def test_real_mcp_routes_and_resolution(self):
        self.diagnose.return_value = DiagnosticDecision(issue_type="DNS_FAILURE", explanation="Test")
        for intent, issue, node, tool, answer in [
            ("VPN_SUPPORT", "VPN DNS issue", "vpn_support", "get_vpn_client_status", "yes"),
            ("ACCOUNT_SUPPORT", "Account locked", "account_support", "is_account_locked", "no"),
            ("SOFTWARE_ACCESS", "Install Visio", "software_support", "requires_software_approval", "yes"),
        ]:
            with self.subTest(intent=intent):
                self.classifier.return_value = IntentResult(intent=intent, clarification_question="")
                self.start()
                self.assertTrue(turn(self.desk, "EMP001")["eligible"])
                self.assertEqual(turn(self.desk, "yes")["verification"], "SIMULATED_VERIFIED")
                data = turn(self.desk, issue)
                self.assertEqual(data["agent"], intent)
                self.assertEqual(data["intent"], intent)
                self.assertIn(node, dict(data["nodes"]))
                self.assertIn(tool, dict(data["evidence"]))
                self.assertTrue(data["steps"])
                self.assertEqual(data["outcome"], "GUIDANCE_AVAILABLE")
                final = turn(self.desk, answer)
                self.assertEqual(final["phase"], "ended")
                self.assertEqual(final["outcome"], "RESOLVED" if answer=="yes" else "ESCALATION_REQUIRED")
        self.assertEqual(len(self.desk.snapshot()["history"]), 3)

    def test_failed_verification_cannot_inject_state(self):
        self.start()
        turn(self.desk, "EMP002")
        self.desk.command({"action": "verify", "eligible": True, "verification": "SIMULATED_VERIFIED"})
        data = turn(self.desk, "no")
        self.assertEqual(data["verification"], "FAILED")
        self.assertEqual(data["outcome"], "ESCALATION_REQUIRED")
        self.assertFalse(data["agent"] or data["evidence"])
        self.classifier.assert_not_called()

    def test_no_secrets_or_late_updates(self):
        self.start()
        s = self.desk.current
        s.observe("assistant", "synthetic-openai")
        s.observe("caller", "synthetic-eleven")
        s.observe("tool", ("check_account_outage", "synthetic-openai"))
        self.desk.command(dict(action="end"))
        s.observe("caller", "late message")
        output = json.dumps(self.desk.snapshot())
        for secret in ("synthetic-openai", "synthetic-eleven", "late message"):
            self.assertNotIn(secret, output)
        self.assertNotIn("messages", self.desk.history[0])

    def test_missing_keys(self):
        with patch.dict(os.environ, OPENAI_API_KEY=""):
            self.start()
            self.assertIsNone(self.desk.current)
            self.assertIn("OPENAI_API_KEY", self.desk.notice)

    def test_signed_url_failure_on_real_voice_worker(self):
        request = web_ui.ElevenLabs.return_value.conversational_ai.conversations.get_signed_url
        def denied(**kwargs):
            try:
                raise PermissionError(13, "synthetic-eleven")
            except PermissionError as e:
                raise web_ui.voice.httpx.ConnectError("https://secret.invalid/?signed=test") from e
        request.side_effect = denied
        with self.assertLogs("resolve.web", "INFO") as logs, patch("voice.DefaultAudioInterface") as device:
            self.desk.command(dict(action="start", mode="voice"))
            data = wait(self.desk, lambda d: d["history"])
            device.return_value.start.assert_not_called()
        output = json.dumps(data) + str(logs.output)
        self.assertIn("signed URL request", output)
        self.assertIn("PermissionError errno=13", output)
        self.assertNotIn("synthetic-eleven", output)
        self.assertNotIn("secret.invalid", output)
        self.assertFalse(web_ui.MICROPHONE.locked())

    def test_probe_does_not_start_voice_or_log_url(self):
        request = web_ui.ElevenLabs.return_value.conversational_ai.conversations.get_signed_url
        request.return_value.signed_url = "wss://secret.invalid"
        with self.assertLogs("resolve.web", "INFO") as logs, patch("voice.Conversation") as sdk:
            web_ui.check_access()
            sdk.assert_not_called()
        self.assertNotIn("secret.invalid", str(logs.output))
        self.assertIn("confirmed", str(logs.output))

    @patch("voice.DefaultAudioInterface")
    @patch("elevenlabs.conversational_ai.conversation.connect")
    def test_sdk_greeting_from_web_worker(self, connect, device):
        request = web_ui.ElevenLabs.return_value.conversational_ai.conversations.get_signed_url
        request.return_value.signed_url = "wss://example.invalid"
        ws = connect.return_value.__enter__.return_value
        events = iter([
            {"type": "conversation_initiation_metadata",
             "conversation_initiation_metadata_event": {"conversation_id": "offline"}},
            {"type": "agent_response", "agent_response_event": {"agent_response": "Hello"}},
            {"type": "audio", "audio_event": {"event_id": 1, "audio_base_64": "AAAA"}},
        ])
        def receive(timeout):
            event = next(events, None)
            if event:
                return json.dumps(event)
            sleep(.02)
            raise TimeoutError
        ws.recv.side_effect = receive
        self.desk.command(dict(action="start", mode="voice"))
        try:
            data = wait(self.desk, lambda d: device.return_value.output.called or d["history"])
            self.assertEqual(data["session"]["messages"], [["assistant", "Hello"]])
            device.return_value.output.assert_called_once()
        finally:
            self.desk.command(dict(action="end"))
            wait(self.desk, lambda d: d["history"])
        device.return_value.stop.assert_called_once()
        self.assertFalse(web_ui.MICROPHONE.locked())

    def test_voice_ownership_mute_and_stop(self):
        ready = Event()
        def fake(client, agent, auth, session):
            session.audio_ready.set()
            session.agent_response("Synthetic greeting")
            session.transcript("EMP001")
            session.resolve({"tool_call_id":"test"})
            ready.set()
            session.stop.wait(5)

        with patch("web_ui.voice.run_voice", side_effect=fake):
            self.desk.command(dict(action="start", mode="voice"))
            try:
                self.assertTrue(ready.wait(3))
                other = web_ui.Workspace()
                other.command(dict(action="start", mode="voice"))
                self.assertIsNone(other.current)
                self.assertIn("microphone", other.notice)
                self.desk.command(dict(action="mute", muted=True))
                snap = self.desk.snapshot()["session"]
                self.assertEqual(snap["phase"], "muted")
                self.assertEqual(len(snap["messages"]), 2)
                self.assertTrue(snap["eligible"])
                with patch("voice.DefaultAudioInterface") as device:
                    audio = web_ui.voice.GuardedAudio(self.desk.current.audio)
                    send = Mock()
                    audio.start(send)
                    mic = device.return_value.start.call_args.args[0]
                    mic(b"test")
                    send.assert_called_with(bytes(4))
                    self.desk.command(dict(action="mute", muted=False))
                    mic(b"test")
                    send.assert_called_with(b"test")
                    audio.stop()
            finally:
                self.desk.command(dict(action="end"))
            wait(self.desk, lambda d: d["history"])
            self.assertFalse(web_ui.MICROPHONE.locked())

    def test_websocket_isolation_and_static_allowlist(self):
        web_ui.app.state.tools = {}
        origin = "http://" + web_ui.HOST
        client = TestClient(web_ui.app, base_url=origin)
        for url in ("/", "/app.js", "/style.css"):
            response = client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("synthetic-openai", response.text)
        for url in ("/.env", "/config.py", "/web/../.env"):
            self.assertEqual(client.get(url).status_code, 404)
        with self.assertRaises(WebSocketDisconnect):
            with client.websocket_connect("/session", headers={"host":web_ui.HOST,"origin":"http://other.invalid"}):
                pass
        headers = {"host":web_ui.HOST,"origin":origin}
        with client.websocket_connect("/session", headers=headers) as first:
            self.assertIsNone(first.receive_json()["session"])
            first.send_json(dict(action="start", mode="text"))
            self.assertEqual(first.receive_json()["session"]["phase"], "typing")
            with client.websocket_connect("/session", headers=headers) as second:
                self.assertIsNone(second.receive_json()["session"])
            first.send_json(dict(action="end"))
            self.assertEqual(first.receive_json()["session"]["phase"], "ended")

