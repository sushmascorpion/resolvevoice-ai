"""Read-only synthetic account records and approved support text."""

SERVICE_STATUS = "OPERATIONAL"
# (account status, locked, password expired)
ACCOUNTS = {
    "EMP001": ("ACTIVE", True, False),
    "EMP002": ("ACTIVE", False, True),
    "EMP004": ("ACTIVE", False, False),
}

GUIDANCE = {
    "LOCKED": [
        "The account is locked. Stop repeated sign-in attempts.",
        "Use the account recovery option in the company identity portal.",
        "If recovery is unavailable, contact the IT desk.",
    ],
    "EXPIRED": [
        "The password has expired. Open the company identity portal directly.",
        "Follow its password renewal instructions privately, then try signing in again.",
    ],
    "LOGIN_FAILURE": [
        "Check your keyboard layout and Caps Lock.",
        "Use the company sign-in page and check the selected work account.",
        "If sign-in still fails, stop retrying and contact IT.",
    ],
    "OUTAGE": ["The account service is unavailable. Check the company status page."],
}


def check_account_outage() -> str:
    """Return the synthetic identity service operating status."""
    return SERVICE_STATUS


def get_account_status(employee_id: str) -> str | None:
    """Read the employee account status, or null for a missing record."""
    record = ACCOUNTS.get(employee_id)
    return record[0] if record else None


def is_account_locked(employee_id: str) -> bool | None:
    """Read the lock flag without changing the account."""
    record = ACCOUNTS.get(employee_id)
    return record[1] if record else None


def is_password_expired(employee_id: str) -> bool | None:
    """Read only the expiration flag. No credentials are accessed."""
    record = ACCOUNTS.get(employee_id)
    return record[2] if record else None


def get_account_guidance(issue_type: str) -> list[str]:
    """Return approved instructions for a known account issue."""
    return GUIDANCE.get(issue_type, []).copy()
