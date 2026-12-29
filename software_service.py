"""Synthetic software inventory. No provisioning or installation operations."""
from typing import NamedTuple


class Product(NamedTuple):
    available: bool
    license_available: bool
    approval_required: bool


CATALOG = {
    "Slack": Product(True, True, False),
    "Zoom": Product(True, True, False),
    "Visio": Product(True, True, True),
    "Photoshop": Product(True, False, True),
    "Tableau": Product(False, True, False),
}
ENTITLEMENTS = {"EMP001": {"Slack"}, "EMP002": {"Zoom"}, "EMP004": set()}

GUIDANCE = {
    "ENTITLED": ["Access is already assigned. Open the company software portal.",
                 "Select the application and use the managed installer if needed."],
    "INSTALL_FAILED": ["Check disk space and restart the device.",
                       "Retry once from the company software portal. If it fails, contact IT."],
    "REQUEST": ["Open the company software portal and submit an access request.",
                "Wait for assignment before installing from the portal."],
    "APPROVAL": ["Manager approval is required. Submit a request in the company software portal.",
                 "Wait for approval and assignment before installing."],
    "NO_LICENSE": ["No license is currently available. Do not install a separate copy."],
    "UNAVAILABLE": ["The application is currently unavailable in the company portal."],
    "NOT_LISTED": ["I could not match the request to an approved application. Do not install it independently."],
}


def list_approved_software() -> list[str]:
    """List approved application names, including temporarily unavailable products."""
    return list(CATALOG)


def check_software_entitlement(employee_id: str, product: str) -> bool | None:
    """Check assignment for a known employee and approved application."""
    if employee_id not in ENTITLEMENTS or product not in CATALOG:
        return None
    return product in ENTITLEMENTS[employee_id]


def check_software_availability(product: str) -> bool | None:
    """Check whether an approved application is currently available."""
    return CATALOG[product].available if product in CATALOG else None


def check_license_availability(product: str) -> bool | None:
    """Check whether a new license can be assigned."""
    return CATALOG[product].license_available if product in CATALOG else None


def requires_software_approval(product: str) -> bool | None:
    """Check whether a new assignment needs manager approval."""
    return CATALOG[product].approval_required if product in CATALOG else None


def get_software_guidance(issue_type: str) -> list[str]:
    """Return approved software request or installation instructions."""
    return GUIDANCE.get(issue_type, []).copy()
