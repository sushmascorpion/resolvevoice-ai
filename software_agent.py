"""Resolve one approved product and select guidance without granting access."""
import re

from mcp_client import execute_tool, tool_session


async def run_software_support(employee_id: str, caller_issue: str) -> dict:
    async with tool_session() as session:
        issue = await diagnose_software(session, employee_id, caller_issue)
        if issue is None:
            return {"status": "ESCALATION_REQUIRED"}
        steps = await execute_tool(session, "get_software_guidance", {"issue_type": issue})
        referral = issue in {"NO_LICENSE", "UNAVAILABLE", "NOT_LISTED"}
        return {
            "status": "ESCALATION_REQUIRED" if referral else "GUIDANCE_AVAILABLE",
            "issue_type": issue,
            "troubleshooting_steps": steps,
        }


async def diagnose_software(session, employee_id: str, caller_issue: str) -> str | None:
    catalog = await execute_tool(session, "list_approved_software", {})
    if not isinstance(catalog, list) or not catalog or not all(
        isinstance(name, str) and name.strip() for name in catalog
    ):
        return None
    matches = [name for name in catalog if re.search(
        rf"(?<!\w){re.escape(name)}(?!\w)", caller_issue, re.I
    )]
    if not matches:
        return "NOT_LISTED"
    if len(matches) != 1:
        return None

    args = {"product": matches[0]}
    available = await execute_tool(session, "check_software_availability", args)
    if available is not True:
        return "UNAVAILABLE" if available is False else None
    assigned = await execute_tool(session, "check_software_entitlement",
                                  {**args, "employee_id": employee_id})
    if assigned is True:
        failed = re.search(r"\b(fail\w*|error|can't|cannot|won't|unable|stuck|not working)\b",
                           caller_issue, re.I)
        return "INSTALL_FAILED" if failed and "install" in caller_issue.lower() else "ENTITLED"
    if assigned is not False:
        return None

    license_free = await execute_tool(session, "check_license_availability", args)
    if license_free is not True:
        return "NO_LICENSE" if license_free is False else None
    approval = await execute_tool(session, "requires_software_approval", args)
    if type(approval) is not bool:
        return None
    return "APPROVAL" if approval else "REQUEST"
