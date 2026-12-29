"""Exercise the real classifier and graph, replacing only external decisions."""
import unittest
from unittest.mock import patch

import workflow
from intent_classifier import IntentResult, classify_intent


REPORT = "My VPN is working fine, but I'm not able to access the internal applications"


def prediction(intent, question=""):
    return IntentResult(intent=intent, clarification_question=question)


class IntentTests(unittest.TestCase):
    def setUp(self):
        self.model = self.enterContext(patch("intent_classifier.get_classifier")).return_value

    def classify(self, phrase, predicted="SOFTWARE_ACCESS"):
        self.model.invoke.return_value = prediction(predicted)
        return classify_intent([{"role": "user", "content": phrase}])

    def test_correct_overbroad_software_prediction(self):
        for phrase in (
            REPORT,
            "my v p n works but i cant reach any of our internal apps",
            "VPN says connected but the intranet times out",
            "Connected to the VPN, I cannot open our company sites.",
            "vee pee en is up but internal applications won\u2019t load",
            "Internal web apps keep timing out over VPN",
            "I am unable to reach the internal portal through our V.P.N.",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.classify(phrase), prediction("VPN_SUPPORT"))

    def test_explicit_software_needs_are_preserved(self):
        for phrase in (
            "VPN works but I need Slack access",
            "I am using VPN and Visio installation failed",
            "My VPN is fine, but I can't access internal apps because my Zoom license expired",
            "I'm on VPN and cannot access the internal portal. It says permission denied",
            "I need approval for Photoshop while on VPN",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.classify(phrase), prediction("SOFTWARE_ACCESS"))

    def test_preserve_account_symptoms_and_ambiguous_conflicts(self):
        for phrase in (
            "My employee account is locked while using VPN",
            "On VPN I cannot open internal apps because my employee sign-in expired",
        ):
            self.assertEqual(self.classify(phrase, "ACCOUNT_SUPPORT"), prediction("ACCOUNT_SUPPORT"))
        mixed = "I am on VPN and cannot open internal apps. I also need a license."
        self.assertEqual(self.classify(mixed, "UNKNOWN").intent, "UNKNOWN")

    def test_insufficient_context_asks_question(self):
        for phrase in ("Can't access the internal apps", "I cannot reach the intranet. Is it VPN?",
                       "I can't access an app"):
            result = self.classify(phrase)
            self.assertEqual(result.intent, "UNKNOWN")
            self.assertIn("?", result.clarification_question)
        self.assertTrue(self.classify("Can't access an app", "UNKNOWN").clarification_question)

    def test_multi_turn_clarification_preserves_context(self):
        question = "Is this a VPN timeout or a permission error?"
        self.model.invoke.side_effect = [prediction("UNKNOWN", question), prediction("SOFTWARE_ACCESS")]
        history = [{"role":"user", "content":"I can't access an app"}]
        self.assertEqual(classify_intent(history).clarification_question, question)
        history.extend([{"role":"assistant", "content":question},
                        {"role":"user", "content":"It says Visio needs a license"}])
        self.assertEqual(classify_intent(history).intent, "SOFTWARE_ACCESS")
        self.assertEqual(self.model.invoke.call_args.args[0][-2], ("ai", question))

    @patch("workflow.run_software_support")
    @patch("workflow.run_vpn_support")
    def test_report_reaches_vpn_graph_node(self, vpn, software):
        self.model.invoke.return_value = prediction("SOFTWARE_ACCESS")
        vpn.return_value = dict(status="GUIDANCE_AVAILABLE", troubleshooting_steps=["Reconnect."])
        call = workflow.SupportCall()
        call.reply("EMP001")
        call.reply("yes")
        self.assertIn("Reconnect.", call.reply(REPORT))
        self.assertEqual(call.state["intent"], "VPN_SUPPORT")
        vpn.assert_awaited_once_with("EMP001", REPORT)
        software.assert_not_called()
        self.model.invoke.assert_called_once()
