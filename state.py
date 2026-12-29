from typing import TypedDict

class CallState(TypedDict):
    contact_id: str
    employee_id: str
    authentication_status: str
    intent: str
    troubleshooting_steps: list[str]
    resolution_status: str
    referral_message: str
    retry_count: int
    ticket_id: str
    employee_eligible: bool
    conversation_history: list[dict[str, str]]
    clarification_question: str
    clarification_count: int


def initialize_state(contact_id: str) -> CallState:
    return {
        "contact_id": contact_id,
        "employee_id": "",
        "authentication_status": "PENDING",
        "intent": "",
        "troubleshooting_steps": [],
        "referral_message": "",
        "resolution_status": "UNRESOLVED",
        "retry_count": 0,
        "employee_eligible": False,
        "ticket_id": "",
        "conversation_history": [],
        "clarification_question": "",
        "clarification_count": 0,
    }
