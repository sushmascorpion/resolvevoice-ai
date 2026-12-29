"""Offline voice lifecycle tests. No real microphone, agent or model calls."""
import signal
import unittest
from threading import Thread
from unittest.mock import Mock, patch

import voice


class VoiceLifecycleTests(unittest.TestCase):
    @patch.dict("os.environ", {"ELEVENLABS_API_KEY": "", "ELEVENLABS_AGENT_ID": "synthetic-agent"})
    @patch("sys.argv", ["voice.py", "--inspect"])
    @patch("sys.stdin.isatty", return_value=True)
    @patch("voice.getpass.getpass", return_value=" test-only ")
    @patch("voice.ElevenLabs")
    @patch("voice.inspect_agent")
    def test_inspect_prompts_only_when_missing(self, inspect, client, prompt, tty):
        voice.main()
        prompt.assert_called_once()
        client.assert_called_once_with(api_key="test-only")
        inspect.assert_called_once()
        self.assertEqual(voice.os.environ["ELEVENLABS_API_KEY"], "")

    def setUp(self):
        self.session = voice.VoiceSession()
        self.addCleanup(self.session.close)

    def tool(self, key):
        return self.session.resolve({"tool_call_id": str(key)})

    def test_tool_before_transcript_and_duplicate(self):
        results = []
        with self.session.ready:
            worker = Thread(target=lambda: results.append(self.tool(1)))
            worker.start()
            self.assertTrue(self.session.ready.wait_for(lambda: self.session.waiting, 2))
        self.session.transcript("EMP001")
        worker.join(2)
        self.assertIn("verification", results[0])
        self.session.transcript("yes")
        self.assertEqual(self.tool(1), voice.WAIT)
        self.assertIn("help", self.tool(2))

    @patch("voice.TRANSCRIPT_WAIT", 0)
    def test_missing_transcripts_never_replay_or_advance(self):
        self.session.transcript(" ")
        for i in range(3):
            self.assertEqual(self.tool(i), voice.WAIT)
        self.assertTrue(self.session.should_end())
        self.assertEqual(self.session.call.state["employee_id"], "")

    def test_replayed_ids_count_toward_limit(self):
        self.session.transcript("EMP001")
        for _ in range(voice.MAX_TOOLS + 1):
            self.tool(1)
        self.assertTrue(self.session.should_end())

    @patch("voice.monotonic")
    def test_duration_limit(self, now):
        now.return_value = self.session.started + voice.MAX_SECONDS
        self.assertTrue(self.session.should_end())

    @patch("voice.monotonic")
    def test_terminal_waits_for_audio_then_stops(self, now):
        now.return_value = self.session.started
        self.session.transcript("EMP003")
        self.assertEqual(self.tool(1), voice.ESCALATION)
        self.assertEqual(self.tool(2), voice.WAIT)
        self.session.play_until = now.return_value + 4
        now.return_value += 3
        self.assertFalse(self.session.should_end())
        now.return_value += 2
        self.assertTrue(self.session.should_end())

    @patch("voice.monotonic")
    def test_terminal_without_audio(self, now):
        now.return_value = self.session.started
        self.session.transcript("EMP001")
        self.tool(1)
        self.session.transcript("no")
        self.tool(2)
        now.return_value += 12
        self.assertTrue(self.session.should_end())

    @patch("voice.DefaultAudioInterface")
    @patch("voice.monotonic")
    def test_feedback_guard_and_interruption(self, now, device):
        now.return_value = 100
        audio = voice.GuardedAudio(self.session)
        send = Mock()
        audio.start(send)
        microphone = device.return_value.start.call_args.args[0]
        audio.output(bytes(32000))
        microphone(b"echo")
        send.assert_called_with(bytes(4))
        now.return_value += 1.5
        microphone(b"answer")
        send.assert_called_with(b"answer")
        audio.output(bytes(32000))
        audio.interrupt()
        device.return_value.interrupt.assert_called_once()
        audio.stop()
        device.return_value.stop.assert_called_once()

    @patch("voice.DefaultAudioInterface")
    @patch("voice.Conversation")
    def test_windows_interrupt_ends_before_join(self, sdk, device):
        previous = signal.getsignal(signal.SIGINT)
        conversation = sdk.return_value
        conversation.start_session.side_effect = lambda: signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
        with patch.object(voice, "MAX_SECONDS", 1):
            voice.run_voice(Mock(), "synthetic-agent", True, override_greeting=True)
        self.assertIs(signal.getsignal(signal.SIGINT), previous)
        self.assertEqual([m[0] for m in conversation.method_calls],
                         ["start_session", "end_session", "wait_for_session_end"])
        config = sdk.call_args.kwargs["config"].conversation_config_override
        self.assertIn("employee ID", config["agent"]["first_message"])

    def test_debug_does_not_log_payload(self):
        with self.assertLogs(voice.LOG, "INFO") as logs:
            self.session.agent_response("private response")
            self.session.transcript("private transcript")
            self.tool("private ID")
        self.assertNotIn("private", str(logs.output))

    @patch("builtins.print")
    def test_inspection_read_only(self, output):
        client = Mock()
        api = client.conversational_ai
        api.agents.get.return_value.conversation_config.model_dump.return_value = {
            "agent": {"first_message": "private", "prompt": {"prompt": "private"}},
            "conversation": {"client_events": ["user_transcript"]},
        }
        voice.inspect_agent(client, "synthetic-agent")
        output.assert_any_call("user_transcript", "enabled:", True)
        self.assertNotIn("private", str(output.call_args_list))
        api.conversations.get_signed_url.assert_not_called()
