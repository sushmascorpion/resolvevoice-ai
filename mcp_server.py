from mcp.server.mcpserver import MCPServer

import account_service
import software_service
import vpn_service

mcp = MCPServer("ResolveVoice-IT-Support")

@mcp.tool()
def check_vpn_outage() -> str:
    """Retrieve the current VPN service availability status."""
    return vpn_service.check_vpn_outage()

@mcp.tool()
def check_vpn_access(employee_id: str) -> bool:
    """Check whether the specified employee has VPN access."""
    return vpn_service.check_vpn_access(employee_id)

@mcp.tool()
def get_vpn_client_status(employee_id: str) -> dict | None:
    """Retrieve VPN client diagnostics for the specified employee."""
    return vpn_service.get_vpn_client_status(employee_id)


@mcp.tool()
def get_troubleshooting_steps(issue_type: str) -> list[str]:
    """Retrieve approved troubleshooting steps for the given issue type."""
    return vpn_service.get_troubleshooting_steps(issue_type)

# Register the typed, documented service functions directly.
for tool in (
    account_service.check_account_outage,
    account_service.get_account_status,
    account_service.is_account_locked,
    account_service.is_password_expired,
    account_service.get_account_guidance,
    software_service.list_approved_software,
    software_service.check_software_entitlement,
    software_service.check_software_availability,
    software_service.check_license_availability,
    software_service.requires_software_approval,
    software_service.get_software_guidance,
):
    mcp.tool()(tool)


if __name__ == "__main__":
    mcp.run(transport="stdio")