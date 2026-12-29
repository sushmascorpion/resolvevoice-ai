"""Configuration tests use only temporary files, synthetic values and mocked clients."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import config
import intent_classifier
import voice
import vpn_agent
import workflow


class ConfigTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.file = root / ".env"
        self.enterContext(patch.object(config, "ENV_FILE", self.file))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.file.write_text(
            "OPENAI_API_KEY=synthetic-openai\n"
            "ELEVENLABS_API_KEY=synthetic-voice\n"
            "ELEVENLABS_AGENT_ID=synthetic-agent\n", encoding="utf-8-sig"
        )

    def test_file_and_process_precedence(self):
        original = self.file.read_bytes()
        os.environ["OPENAI_API_KEY"] = "process-value"
        os.environ["ELEVENLABS_AGENT_ID"] = ""
        config.load_config()
        config.load_config()
        self.assertEqual(os.environ["OPENAI_API_KEY"], "process-value")
        self.assertEqual(os.environ["ELEVENLABS_API_KEY"], "synthetic-voice")
        self.assertEqual(os.environ["ELEVENLABS_AGENT_ID"], "")
        self.assertEqual(self.file.read_bytes(), original)

    def test_no_file_keeps_environment(self):
        self.file.unlink()
        os.environ["OPENAI_API_KEY"] = "process-value"
        config.load_config()
        self.assertEqual(os.environ["OPENAI_API_KEY"], "process-value")
        self.assertNotIn("ELEVENLABS_API_KEY", os.environ)
        self.assertFalse(self.file.exists())

    @patch("builtins.print")
    @patch("builtins.input", return_value="EMP003")
    @patch("intent_classifier.ChatOpenAI")
    @patch("vpn_agent.ChatOpenAI")
    def test_cli_loads_before_use_without_starting_models(self, vpn, classifier, read, output):
        workflow.main()
        self.assertEqual(os.environ["OPENAI_API_KEY"], "synthetic-openai")
        classifier.assert_not_called()
        vpn.assert_not_called()
        self.assertNotIn("synthetic-", str(output.call_args_list))

    def test_standalone_lazy_models(self):
        for module, factory in [(intent_classifier, intent_classifier.get_classifier),
                                (vpn_agent, vpn_agent.get_diagnostic_agent)]:
            os.environ.clear()
            factory.cache_clear()
            self.addCleanup(factory.cache_clear)
            with patch.object(module, "ChatOpenAI") as model:
                factory()
                factory()
                model.assert_called_once()
                self.assertEqual(os.environ["OPENAI_API_KEY"], "synthetic-openai")

    @patch("sys.argv", ["voice.py", "--inspect"])
    @patch("voice.inspect_agent")
    @patch("voice.ElevenLabs")
    @patch("voice.getpass.getpass")
    def test_voice_uses_file_without_prompt(self, prompt, client, inspect):
        voice.main()
        client.assert_called_once_with(api_key="synthetic-voice")
        inspect.assert_called_once_with(client.return_value, "synthetic-agent")
        prompt.assert_not_called()

    @patch("sys.argv", ["voice.py"])
    @patch("voice.ElevenLabs")
    @patch("voice.run_voice")
    def test_live_mode_still_requires_openai(self, run, client):
        os.environ["OPENAI_API_KEY"] = ""
        with patch("sys.stderr"), self.assertRaises(SystemExit):
            voice.main()
        client.assert_not_called()
        run.assert_not_called()
