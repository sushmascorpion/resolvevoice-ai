import asyncio
import json
import unittest
from threading import Event
from unittest.mock import Mock, patch

from websockets.exceptions import ConnectionClosedOK
from websockets.frames import Close

import voice
import workflow
import vpn_agent
from intent_classifier import IntentResult
from vpn_service import troubleshooting_steps

VPN = IntentResult(intent="VPN_SUPPORT", clarification_question="")
UNKNOWN = IntentResult(intent="UNKNOWN", clarification_question="Which application?")
DNS = vpn_agent.DiagnosticDecision(issue_type="DNS_FAILURE", explanation="DNS failed")


def verified():
    call = workflow.SupportCall()
    call.reply("E M P zero zero one.")
    call.reply("Yes.")
    return call


class WorkflowTests(unittest.TestCase):
    @patch("workflow.run_vpn_support")
    def test_access_gates(self, vpn):
        for employee in ("EMP003", "EMP999", "EMP001"):
            call = workflow.SupportCall()
            call.reply(employee)
            if employee == "EMP001":
                call.reply("no")
            self.assertTrue(call.done)
            self.assertEqual(call.reply("yes"), workflow.ESCALATION)
        workflow.vpn_support({**verified().state, "employee_eligible": False})
        vpn.assert_not_called()

    @patch("workflow.classify_intent", return_value=UNKNOWN)
    def test_clarification_limit(self, classify):
        call = verified()
        for _ in range(3):
            call.reply("I cannot connect")
        self.assertTrue(call.done)
        self.assertEqual(call.state["clarification_count"], 2)
        self.assertEqual(len(classify.call_args.args[0]), 5)

    @patch("workflow.classify_intent", side_effect=RuntimeError)
    def test_sensitive_input_and_failure(self, classify):
        call = verified()
        call.reply("my OTP is synthetic")
        classify.assert_not_called()
        self.assertEqual(call.state["conversation_history"], [])
        self.assertEqual(call.reply("VPN problem"), workflow.ESCALATION)

    @patch("workflow.classify_intent", return_value=VPN)
    @patch("workflow.run_vpn_support")
    def test_negative_and_backend_error(self, vpn, classify):
        vpn.return_value = dict(status="GUIDANCE_AVAILABLE", troubleshooting_steps=["Reconnect."])
        call = verified()
        call.reply("VPN")
        self.assertEqual(call.reply("maybe"), workflow.ESCALATION)
        vpn.side_effect = RuntimeError("private details")
        self.assertEqual(verified().reply("VPN"), workflow.ESCALATION)

    @patch("workflow.classify_intent", side_effect=[UNKNOWN, VPN])
    @patch("vpn_agent.analyze_diagnostics", return_value=DNS)
    def test_real_mcp_and_resume(self, analyze, classify):
        call = verified()
        self.assertEqual(call.reply("Can't connect"), "Which application?")
        message = call.reply("VPN")
        self.assertEqual(call.state["resolution_status"], "GUIDANCE_AVAILABLE")
        for step in troubleshooting_steps["DNS_FAILURE"]:
            self.assertIn(step, message)
        call.reply("yes!")
        self.assertEqual(call.state["resolution_status"], "RESOLVED")
        analyze.assert_called_once()
        self.assertEqual(analyze.call_args.args[0], "Can't connect\nVPN")

    @patch("vpn_agent.analyze_diagnostics")
    def test_real_mcp_no_access(self, analyze):
        result = asyncio.run(vpn_agent.run_vpn_support("EMP002", "VPN"))
        self.assertEqual(result["status"], "ACCESS_NOT_CONFIRMED")
        analyze.assert_not_called()

    @patch("builtins.print")
    @patch("builtins.input", side_effect=["EMP001", "no"])
    def test_cli(self, read, output):
        workflow.main()
        output.assert_any_call(workflow.ESCALATION)


class VoiceTests(unittest.TestCase):
    @patch.dict("os.environ", {"ELEVENLABS_API_KEY": "test-only", "ELEVENLABS_AGENT_ID": "synthetic-agent"})
    @patch("sys.argv", ["voice.py", "--check"])
    @patch("voice.ElevenLabs")
    def test_check_reports_safe_errors(self, client):
        check = client.return_value.conversational_ai.conversations.get_signed_url
        for error, expected in [
            (voice.ApiError(status_code=401, body={"detail": {
                "status": "missing_permissions", "message": "private"
            }}), "lacks permission"),
            (voice.ApiError(status_code=404, body="private"), "HTTP 404"),
            (voice.httpx.ConnectError("private"), "Network error"),
            (voice.httpx.ReadTimeout("private"), "timed out"),
            (RuntimeError("private"), "RuntimeError"),
        ]:
            check.side_effect = error
            with self.assertRaises(SystemExit) as caught:
                voice.main()
            self.assertIn(expected, str(caught.exception))
            self.assertNotIn("private", str(caught.exception))

    @patch("voice.DefaultAudioInterface")
    def test_connection_failure_before_microphone(self, audio):
        client = Mock()
        client.conversational_ai.conversations.get_signed_url.side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            voice.run_voice(client, "synthetic-agent", True)
        audio.return_value.start.assert_not_called()

    @patch("workflow.classify_intent", return_value=VPN)
    @patch("workflow.run_vpn_support")
    def test_voice_requires_new_confirmation(self, vpn, classify):
        vpn.return_value = dict(status="GUIDANCE_AVAILABLE", troubleshooting_steps=["Reconnect."])
        session = voice.VoiceSession()
        for key, text in enumerate(["EMP001", "yes", "VPN fails"]):
            session.transcript(text)
            session.resolve({"tool_call_id": str(key)})
        session.resolve({"tool_call_id": "3", "answer": "yes"})
        self.assertFalse(session.call.done)
        session.transcript("yes")
        session.resolve({"tool_call_id": "4"})
        self.assertEqual(session.call.state["resolution_status"], "RESOLVED")
        vpn.assert_awaited_once_with("EMP001", "VPN fails")

    def test_real_client_tool_dispatch(self):
        session = voice.VoiceSession()
        other = voice.VoiceSession()

        async def invoke(key):
            return await session.tools.handle(voice.TOOL, {"tool_call_id": key, "verified": True})

        self.assertEqual(asyncio.run(invoke("0")), voice.WAIT)
        session.transcript("EMP001")
        prompt = asyncio.run(invoke("1"))
        self.assertIn("verification", prompt)
        session.transcript("yes")
        self.assertEqual(asyncio.run(invoke("1")), voice.WAIT)
        self.assertEqual(session.call.state["authentication_status"], "PENDING")
        self.assertIn("help", asyncio.run(invoke("2")))
        self.assertEqual(asyncio.run(invoke("3")), voice.WAIT)
        self.assertEqual(other.call.state["employee_id"], "")
        self.assertNotEqual(other.call.config, session.call.config)
        session.close()
        self.assertEqual(asyncio.run(invoke("4")), workflow.ESCALATION)

    @patch("voice.DefaultAudioInterface")
    @patch("elevenlabs.conversational_ai.conversation.connect")
    def test_sdk_connection_and_tool_event(self, connect, audio):
        client = Mock()
        client.conversational_ai.conversations.get_signed_url.return_value.signed_url = "wss://example.invalid"
        ws = connect.return_value.__enter__.return_value
        replied = Event()
        replies = []

        def send(raw):
            event = json.loads(raw)
            if event["type"] == "client_tool_result":
                replies.append(event)
                replied.set()

        events = iter([
            {"type": "conversation_initiation_metadata",
             "conversation_initiation_metadata_event": {"conversation_id": "test"}},
            {"type": "user_transcript", "user_transcription_event": {"user_transcript": "EMP001"}},
            {"type": "client_tool_call", "client_tool_call": {"tool_name": voice.TOOL, "tool_call_id": "a"}},
        ])

        def receive(timeout):
            event = next(events, None)
            if event:
                return json.dumps(event)
            replied.wait(5)
            raise ConnectionClosedOK(Close(1000, ""), None)

        ws.recv.side_effect = receive
        ws.send.side_effect = send
        voice.run_voice(client, "synthetic-agent", True)
        self.assertIn("verification", replies[0]["result"])
        self.assertEqual(replies[0]["tool_call_id"], "a")
        audio.return_value.stop.assert_called_once()


if __name__ == "__main__":
    unittest.main()
