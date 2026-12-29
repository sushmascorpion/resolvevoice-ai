"""Account triage based on read-only MCP evidence."""
import re

from mcp_client import execute_tool, tool_session


async def run_account_support(employee_id: str, caller_issue: str) -> dict:
    async with tool_session() as session:
        issue = await diagnose_account(session, employee_id, caller_issue)
        if issue is None:
            return {"status": "ESCALATION_REQUIRED"}
        steps = await execute_tool(session, "get_account_guidance", {"issue_type": issue})
        return {
            "status": "ESCALATION_REQUIRED" if issue == "OUTAGE" else "GUIDANCE_AVAILABLE",
            "issue_type": issue,
            "troubleshooting_steps": steps,
        }


async def diagnose_account(session, employee_id: str, caller_issue: str) -> str | None:
    service = await execute_tool(session, "check_account_outage", {})
    if service == "OUTAGE":
        return "OUTAGE"
    if service != "OPERATIONAL":
        return None

    args = {"employee_id": employee_id}
    if await execute_tool(session, "get_account_status", args) != "ACTIVE":
        return None
    locked = await execute_tool(session, "is_account_locked", args)
    expired = await execute_tool(session, "is_password_expired", args)
    if type(locked) is not bool or type(expired) is not bool or (locked and expired):
        return None
    if re.search(r"\b(locked|lockout|unlock)\b", caller_issue, re.I) and not locked:
        return None
    if re.search(r"\b(expired|expiration|expires)\b", caller_issue, re.I) and not expired:
        return None
    if locked:
        return "LOCKED"
    if expired:
        return "EXPIRED"
    return "LOGIN_FAILURE"
