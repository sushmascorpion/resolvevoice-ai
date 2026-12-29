"""Presentation data and browser/SDK handoff tests, without any external services."""
import json
import unittest
from threading import Thread
from unittest.mock import patch

import web_ui
from test_web_ui import wait


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.desk = web_ui.Workspace()

    def test_raw_evidence_keeps_types_and_redacts_nested_values(self):
        s = web_ui.Session("text")
        with patch.dict("os.environ", OPENAI_API_KEY="synthetic-value"):
            s.observe("tool", ("check_software_entitlement", False))
            s.observe("tool", ("is_account_locked", True))
            s.observe("tool", ("get_vpn_client_status", {"dns_status": "FAILED", "extra": ["synthetic-value"]}))
            s.observe("tool", ("check_license_availability", None))
            data = dict(s.snapshot()["evidence"])
            self.assertIs(data["check_software_entitlement"], False)
            self.assertIs(data["is_account_locked"], True)
            self.assertIsNone(data["check_license_availability"])
            self.assertEqual(data["get_vpn_client_status"]["dns_status"], "FAILED")
            self.assertNotIn("synthetic-value", json.dumps(data))

    @patch("workflow.run_vpn_support")
    @patch("workflow.classify_intent")
    def test_actual_stages_and_summary_persist_until_replacement(self, classify, support):
        from intent_classifier import IntentResult
        classify.return_value = IntentResult(intent="VPN_SUPPORT", clarification_question="")
        support.return_value = dict(status="GUIDANCE_AVAILABLE", issue_type="DNS_FAILURE",
                                    troubleshooting_steps=["Reconnect."])
        s = self.desk.current = web_ui.Session("text")
        self.assertEqual(s.snapshot()["active"][0], "collect_employee")
        for answer in ["EMP001", "yes", "VPN issue"]:
            s.reply(answer)
        self.assertEqual(s.snapshot()["active"][0], "confirm_resolution")
        s.reply("yes")
        original = self.desk.snapshot()["session"]
        self.assertEqual(original["diagnosis"], "DNS_FAILURE")
        self.assertEqual(original["agent"], "VPN_SUPPORT")
        self.assertIsNone(original["active"])
        self.assertIn("confirm_resolution", dict(original["nodes"]))
        self.assertEqual(original["steps"], ["Reconnect."])
        self.assertEqual(original["outcome"], "RESOLVED")
        with patch.dict("os.environ", OPENAI_API_KEY=""):
            self.desk.command(dict(action="start", mode="text"))
        self.assertEqual(self.desk.snapshot()["session"], original)

    @patch("voice.DefaultAudioInterface")
    def test_repeated_ringback_waits_before_microphone(self, device):
        for index in range(3):
            device.reset_mock()
            s = self.desk.current = web_ui.Session("voice", ringback=True)
            audio = web_ui.voice.GuardedAudio(s.audio)
            t = Thread(target=audio.start, args=(lambda chunk: None,))
            t.start()
            wait(self.desk, lambda data: data["session"]["silence"])
            self.desk.command(dict(action="silent", started=-1))
            device.return_value.start.assert_not_called()
            if index == 1:
                self.desk.command(dict(action="end"))
            else:
                self.desk.command(dict(action="silent", started=s.data["started"]))
            t.join(2)
            self.assertFalse(t.is_alive())
            if index == 1:
                device.return_value.start.assert_not_called()
            else:
                device.return_value.start.assert_called_once()
                audio.stop()
            s.audio.close()
            s.finish()

    @patch("voice.DefaultAudioInterface")
    def test_no_audio_on_missing_acknowledgement(self, device):
        s = web_ui.Session("voice", ringback=True)
        with patch.object(s.tone_stopped, "wait", return_value=False):
            with self.assertRaises(TimeoutError):
                web_ui.voice.GuardedAudio(s.audio).start(lambda chunk: None)
        device.return_value.start.assert_not_called()
        s.audio.close()
