vpn_access = {
    "EMP001": True,
    "EMP002": False
}

vpn_clients = {
    "EMP001": {
        "connection_status": "CONNECTED",
        "client_version": "5.2",
        "dns_status": "FAILED",
        "network_status": "STABLE"
    },
    "EMP002": {
        "connection_status": "DISCONNECTED",
        "client_version": "5.0",
        "dns_status": "UNKNOWN",
        "network_status": "UNSTABLE"
    }
}

troubleshooting_steps = {
    "DNS_FAILURE": [
        "Reconnect to the VPN.",
        "Test access to an internal application.",
        "Contact IT support if the issue persists."
    ],
    "NETWORK_UNSTABLE": [
        "Check the internet connection.",
        "Try a stable network connection.",
        "Reconnect to the VPN."
    ],
    "VPN_DISCONNECTED": [
        "Open the VPN client.",
        "Attempt to reconnect.",
        "Check for any displayed error messages."
    ]
}

vpn_service_status = "OPERATIONAL"

def check_vpn_outage() -> str:
    return vpn_service_status

def check_vpn_access(employee_id: str) -> bool:
    return vpn_access.get(employee_id, False)

def get_vpn_client_status(employee_id: str) -> dict | None:
    return vpn_clients.get(employee_id)

def get_troubleshooting_steps(issue_type: str) -> list[str]:
    return troubleshooting_steps.get(issue_type, [])