"""Phase 2 tests. All AI calls are replaced, including in real stdio tests."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from mcp_client import tool_session
import account_agent
import account_service
import software_agent
import software_service
import voice
import vpn_agent
import workflow
from intent_classifier import IntentResult
from test_support import VPN, verified

ACCOUNT = IntentResult(intent="ACCOUNT_SUPPORT", clarification_question="")
SOFTWARE = IntentResult(intent="SOFTWARE_ACCESS", clarification_question="")


class RoutingTests(unittest.TestCase):
    @patch("workflow.classify_intent", return_value=ACCOUNT)
    def test_account_lock_real_stdio_and_confirmation(self, classify):
        call = verified()
        self.assertIn("account is locked", call.reply("My account is locked"))
        self.assertFalse(call.done)
        self.assertEqual(call.state["intent"], "ACCOUNT_SUPPORT")
        call.reply("yes")
        self.assertEqual(call.state["resolution_status"], "RESOLVED")
        classify.assert_called_once()

    @patch("workflow.classify_intent", return_value=ACCOUNT)
    def test_expiration_real_stdio_voice_without_secrets(self, classify):
        session = voice.VoiceSession()
        self.addCleanup(session.close)

        def say(key, text):
            session.transcript(text)
            return session.resolve({"tool_call_id": key})

        say("1", "EMP002")
        say("2", "yes")
        say("3", "my password expired followed by a value")
        classify.assert_not_called()
        self.assertIn("password has expired", say("4", "My password expired."))
        self.assertNotIn("password", str(classify.call_args).lower())
        self.assertEqual(say("5", "no"), workflow.ESCALATION)
        self.assertTrue(session.call.done)

    @patch("builtins.print")
    @patch("builtins.input", side_effect=["EMP001", "yes", "Install Visio", "yes"])
    @patch("workflow.classify_intent", return_value=SOFTWARE)
    def test_cli_real_software_approval(self, classify, read, output):
        workflow.main()
        self.assertIn("Manager approval", read.call_args.args[0])
        output.assert_any_call("Final call status:", "RESOLVED")

    @patch("workflow.classify_intent", return_value=SOFTWARE)
    def test_unknown_product_real_stdio_referral(self, classify):
        call = verified()
        self.assertIn("approved application", call.reply("Install MysteryWare"))
        self.assertTrue(call.done)
        call.reply("yes")
        self.assertEqual(call.state["resolution_status"], "ESCALATION_REQUIRED")

    @patch("workflow.run_account_support")
    @patch("workflow.run_software_support")
    def test_verification_rechecked_for_both_agents(self, software, account):
        for node in (workflow.account_support, workflow.software_support):
            for changes in ({"employee_id": "EMP003"}, {"employee_eligible": False},
                            {"authentication_status": "FAILED"}):
                result = node({**verified().state, **changes})
                self.assertEqual(result["resolution_status"], "ESCALATION_REQUIRED")
        software.assert_not_awaited()
        account.assert_not_awaited()

    @patch("workflow.classify_intent", side_effect=[ACCOUNT, SOFTWARE])
    @patch("workflow.run_account_support")
    @patch("workflow.run_software_support")
    def test_interleaved_sessions(self, software, account, classify):
        account.return_value = dict(status="GUIDANCE_AVAILABLE", troubleshooting_steps=["Account step"])
        software.return_value = dict(status="GUIDANCE_AVAILABLE", troubleshooting_steps=["Software step"])
        a, b = verified(), verified()
        a.reply("account")
        b.reply("Zoom")
        a.reply("yes")
        self.assertFalse(b.done)
        self.assertEqual(b.state["troubleshooting_steps"], ["Software step"])
        self.assertNotIn("Zoom", str(a.state))
        self.assertNotEqual(a.config, b.config)

    @patch("workflow.classify_intent", return_value=ACCOUNT)
    @patch("account_agent.execute_tool", side_effect=RuntimeError("private failure"))
    def test_mcp_failure(self, execute, classify):
        call = verified()
        self.assertEqual(call.reply("Account login"), workflow.ESCALATION)
        execute.assert_awaited_once()

    @patch("workflow.classify_intent", return_value=SOFTWARE)
    @patch("workflow.run_software_support")
    def test_malformed_guidance(self, agent, classify):
        for bad in (None, {}, [], ["ok", None], "not a list", [" "]):
            agent.return_value = dict(status="GUIDANCE_AVAILABLE", troubleshooting_steps=bad)
            self.assertEqual(verified().reply("Zoom"), workflow.ESCALATION)

    @patch("workflow.classify_intent")
    def test_invalid_classifier_output(self, classify):
        for invalid in (None, {"intent": "ACCOUNT_SUPPORT"}, "VPN_SUPPORT"):
            classify.return_value = invalid
            self.assertEqual(verified().reply("Account help"), workflow.ESCALATION)

    @patch("workflow.classify_intent", return_value=VPN)
    @patch("vpn_agent.analyze_diagnostics", return_value=vpn_agent.DiagnosticDecision(
        issue_type="VPN_DISCONNECTED", explanation="Unsupported by evidence"))
    def test_vpn_contradiction_real_stdio(self, analyze, classify):
        self.assertEqual(verified().reply("VPN issue"), workflow.ESCALATION)


def local_tools(service):
    async def dispatch(session, name, args):
        return getattr(service, name)(**args)
    return AsyncMock(side_effect=dispatch)


class DecisionTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_mcp_inventory(self):
        async with tool_session() as session:
            tools = (await session.list_tools()).tools
        expected = {
            "check_vpn_outage", "check_vpn_access", "get_vpn_client_status",
            "get_troubleshooting_steps", "check_account_outage", "get_account_status",
            "is_account_locked", "is_password_expired", "get_account_guidance",
            "list_approved_software", "check_software_entitlement",
            "check_software_availability", "check_license_availability",
            "requires_software_approval", "get_software_guidance",
        }
        self.assertEqual({tool.name for tool in tools}, expected)
        for tool in tools:
            self.assertTrue(tool.description, tool.name)
            self.assertTrue(tool.input_schema, tool.name)
            self.assertTrue(tool.output_schema, tool.name)

    async def test_account_scenarios(self):
        with patch.object(account_agent, "execute_tool", local_tools(account_service)):
            cases = [
                ("EMP001", "locked", "LOCKED"),
                ("EMP002", "expired", "EXPIRED"),
                ("EMP004", "login failed", "LOGIN_FAILURE"),
                ("EMP004", "locked", None),
                ("EMP001", "password expired", None),
                ("EMP999", "login", None),
            ]
            for employee, text, expected in cases:
                with self.subTest(employee=employee, text=text):
                    self.assertEqual(await account_agent.diagnose_account(None, employee, text), expected)

    @patch("account_agent.execute_tool", return_value="OUTAGE")
    async def test_outage_before_employee_lookup(self, execute):
        self.assertEqual(await account_agent.diagnose_account(None, "EMP001", "login"), "OUTAGE")
        execute.assert_awaited_once_with(None, "check_account_outage", {})

    async def test_missing_and_conflicting_flags(self):
        for flags in [(None, False), (True, True), ("false", True)]:
            with patch("account_agent.execute_tool", side_effect=["OPERATIONAL", "ACTIVE", *flags]):
                self.assertIsNone(await account_agent.diagnose_account(None, "EMP001", "login"))

    async def test_software_scenarios(self):
        with patch.object(software_agent, "execute_tool", local_tools(software_service)):
            cases = [
                ("Open Slack", "ENTITLED"),
                ("Slack installation failed", "INSTALL_FAILED"),
                ("Install Zoom", "REQUEST"),
                ("VISIO", "APPROVAL"),
                ("Photoshop", "NO_LICENSE"),
                ("Tableau", "UNAVAILABLE"),
                ("ZoomPlus", "NOT_LISTED"),
                ("Zoom and Slack", None),
            ]
            for text, expected in cases:
                with self.subTest(text=text):
                    self.assertEqual(await software_agent.diagnose_software(None, "EMP001", text), expected)
            self.assertEqual(software_service.ENTITLEMENTS["EMP001"], {"Slack"})

    async def test_software_unknown_evidence(self):
        for data in [[], [None], [["Zoom"], True, None], [["Zoom"], True, False, "yes"],
                     [["Zoom"], True, False, True, None]]:
            with patch("software_agent.execute_tool", side_effect=data or [None]):
                self.assertIsNone(await software_agent.diagnose_software(None, "EMP001", "Zoom"))

    @patch("vpn_agent.execute_tool", side_effect=["OPERATIONAL", "false"])
    async def test_vpn_rejects_truthy_non_boolean(self, execute):
        result = await vpn_agent.collect_vpn_evidence(None, "EMP001")
        self.assertEqual(result["status"], "ACCESS_NOT_CONFIRMED")
        self.assertEqual(execute.await_count, 2)
