from mcp_client import tool_observer
import asyncio
import re
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt
from account_agent import run_account_support
from software_agent import run_software_support
from vpn_agent import run_vpn_support
from langgraph.graph import StateGraph, START, END
from state import CallState, initialize_state
from employees import validate_employee_status
from config import load_config
from intent_classifier import IntentResult, classify_intent

EMPLOYEE_PROMPT = "Please say your synthetic employee ID, for example E M P zero zero one."
ESCALATION = "Unable to proceed. Please contact IT support."
SENSITIVE = re.compile(
    r"\b(passwords?|passcodes?|otps?|one[ -]time (?:code|password)|pins?|"
    r"verification code|security code|(?:\d[ -]?){4,8})\b", re.I
)


def collect_employee(state: CallState):
    if state["employee_id"]:
        return {}
    answer = interrupt(EMPLOYEE_PROMPT)
    digits = "zero one two three four five six seven eight nine".split()
    value = re.sub(r"[\s.,-]", "", answer.lower())
    for i, word in enumerate(digits):
        value = value.replace(word, str(i))
    return {"employee_id": value.upper() if re.fullmatch(r"emp[0-9]{3}", value) else ""}


def affirmative(answer: str) -> bool:
    return answer.strip().lower().rstrip(".!") == "yes"


def route_verification(state: CallState):
    if state["authentication_status"] == "SIMULATED_VERIFIED":
        return "verified"

    return "failed"

def vpn_support(state: CallState):
    return run_support(state, run_vpn_support)


def account_support(state: CallState):
    return run_support(state, run_account_support)


def software_support(state: CallState):
    return run_support(state, run_software_support)


async def bounded_support(agent, employee_id, issue):
    async with asyncio.timeout(25):
        return await agent(employee_id, issue)


def run_support(state: CallState, agent):

    if (
        not state["employee_eligible"]
        or state["authentication_status"] != "SIMULATED_VERIFIED"
        or not validate_employee_status(state["employee_id"])
    ):
        return {"resolution_status": "ESCALATION_REQUIRED"}

    observer = tool_observer.get()
    if observer:
        observer("specialist", state["intent"])

    caller_issue = "\n".join(
        message["content"]
        for message in state["conversation_history"]
        if message["role"] == "user"
    )

    failure = {"resolution_status": "ESCALATION_REQUIRED"}
    try:
        result = asyncio.run(bounded_support(agent, state["employee_id"], caller_issue))
    except Exception:
        return failure

    if not isinstance(result, dict):
        return failure
    steps = result.get("troubleshooting_steps")
    if not isinstance(steps, list) or not steps or not all(
        isinstance(step, str) and step.strip() for step in steps
    ):
        return failure
    if observer and isinstance(result.get("issue_type"), str):
        observer("diagnosis", result["issue_type"])
    if result.get("status") == "GUIDANCE_AVAILABLE":
        return {"troubleshooting_steps": steps, "resolution_status": "GUIDANCE_AVAILABLE"}
    if result.get("status") == "ESCALATION_REQUIRED":
        return {**failure, "referral_message": " ".join(steps)}
    return failure


def confirm_resolution(state: CallState):

    steps = " ".join(state["troubleshooting_steps"])
    answer = interrupt(
        f"Recommended troubleshooting steps. {steps} "
        "Did these steps resolve your issue? Please say yes or no."
    )

    history = state["conversation_history"] + [
        {
            "role": "assistant",
            "content": "Did these steps resolve your issue?"
        },
        {"role": "user", "content": answer}
    ]

    return {
        "conversation_history": history,
        "resolution_status": (
            "RESOLVED" if affirmative(answer)
            else "ESCALATION_REQUIRED"
        )
    }

def check_employee(state: CallState):
    employee_id = state["employee_id"]
    is_eligible = validate_employee_status(employee_id)

    return {"employee_eligible": is_eligible}

def proceed_to_verification(state: CallState):
    answer = interrupt("Simulate successful identity verification? Please say yes or no.")

    return {
        "authentication_status": (
            "SIMULATED_VERIFIED" if affirmative(answer) else "FAILED"
        )
    }

def fallback(state: CallState):

    return {"resolution_status": "ESCALATION_REQUIRED"}

def route_employee(state: CallState):
    if state["employee_eligible"]:
        return "eligible"
    else:
        return "ineligible"

def collect_issue(state: CallState):
    user_input = interrupt("How can I help you today?")

    history = state["conversation_history"] + [
        {"role": "user", "content": user_input}
    ]

    return {"conversation_history": history}

def identify_intent(state: CallState):
    try:
        result = classify_intent(state["conversation_history"])
        if not isinstance(result, IntentResult):
            raise ValueError("Invalid intent result")
        result = IntentResult.model_validate(result.model_dump(), strict=True)
    except Exception:
        return {"intent": "UNKNOWN", "clarification_question": ""}

    return {
        "intent": result.intent,
        "clarification_question": result.clarification_question
    }

def clarify_intent(state: CallState):
    question = state["clarification_question"]
    answer = interrupt(question)

    history = state["conversation_history"] + [
        {"role": "assistant", "content": question},
        {"role": "user", "content": answer}
    ]

    return {
        "conversation_history": history,
        "clarification_count": state["clarification_count"] + 1
    }

def route_intent(state: CallState):
    if state["intent"] in SUPPORT_NODES:
        return state["intent"]

    if (
        state["intent"] == "UNKNOWN"
        and state["clarification_count"] < 2
        and state["clarification_question"]
        and not SENSITIVE.search(state["clarification_question"])
    ):
        return "clarify"

    return "escalate"

def route_support_result(state: CallState):
    if state["resolution_status"] == "GUIDANCE_AVAILABLE":
        return "confirm"

    return "escalate"


def route_resolution(state: CallState):
    if state["resolution_status"] == "RESOLVED":
        return "resolved"

    return "escalate"

SUPPORT_NODES = {
    "VPN_SUPPORT": "vpn_support",
    "ACCOUNT_SUPPORT": "account_support",
    "SOFTWARE_ACCESS": "software_support",
}

builder = StateGraph(CallState)

builder.add_node("check_employee", check_employee)
builder.add_node("proceed_to_verification", proceed_to_verification)
builder.add_node("collect_issue", collect_issue)
builder.add_node("identify_intent", identify_intent)
builder.add_node("clarify_intent", clarify_intent)
builder.add_node("vpn_support", vpn_support)
builder.add_node("account_support", account_support)
builder.add_node("software_support", software_support)
builder.add_node("confirm_resolution", confirm_resolution)
builder.add_node("fallback", fallback)

builder.add_node("collect_employee", collect_employee)
builder.add_edge(START, "collect_employee")
builder.add_edge("collect_employee", "check_employee")

builder.add_conditional_edges(
    "check_employee",
    route_employee,
    {
        "eligible": "proceed_to_verification",
        "ineligible": "fallback"
    }
)

builder.add_conditional_edges(
    "proceed_to_verification",
    route_verification,
    {
        "verified": "collect_issue",
        "failed": "fallback"
    }
)

builder.add_edge("collect_issue", "identify_intent")

builder.add_conditional_edges(
    "identify_intent",
    route_intent,
    {
        **SUPPORT_NODES,
        "clarify": "clarify_intent",
        "escalate": "fallback"
    }
)

builder.add_edge("clarify_intent", "identify_intent")

for node in SUPPORT_NODES.values():
    builder.add_conditional_edges(
        node, route_support_result,
        {"confirm": "confirm_resolution", "escalate": "fallback"}
    )

builder.add_conditional_edges(
    "confirm_resolution",
    route_resolution,
    {
        "resolved": END,
        "escalate": "fallback"
    }
)

builder.add_edge("fallback", END)

class SupportCall:
    """One in-memory graph and checkpoint lifetime per caller."""

    def __init__(self, observe=None):
        self.observe = observe
        contact_id = uuid4().hex
        self.config = {"configurable": {"thread_id": contact_id}}
        self.graph = builder.compile(checkpointer=InMemorySaver())
        self._run(initialize_state(contact_id))

    def _run(self, request):
        if self.observe:
            token = tool_observer.set(self.observe)
            try:
                for kind, data in self.graph.stream(
                    request, self.config, stream_mode=["updates", "values", "tasks"]
                ):
                    if kind == "tasks":
                        if "input" in data and data["name"] in builder.nodes:
                            self.observe("active", data["name"])
                    elif kind == "values":
                        self.state = dict(data)
                    else:
                        for node, update in data.items():
                            if node != "__interrupt__":
                                self.observe("node", (node, update))
            finally:
                tool_observer.reset(token)
        else:
            self.state = self.graph.invoke(request, self.config)
        pending = self.state.pop("__interrupt__", ())
        self.done = not pending
        if pending:
            self.message = pending[0].value
        elif self.state["resolution_status"] == "RESOLVED":
            self.message = "Thanks for confirming that your issue is resolved."
        else:
            self.message = (self.state["referral_message"] + " " + ESCALATION).strip()
        if self.observe:
            self.observe("state", self.state)
        return self.message

    def reply(self, answer: str) -> str:
        if self.done:
            return self.message
        # Accept only a complete expiration report, never a password value.
        if re.fullmatch(
            r"(?:my |the )?(?:account )?password (?:(?:has |is )?expired|expiration)[.!?]?",
            answer.strip(), re.I
        ):
            answer = "My account sign-in credential has expired."
        if not answer.strip() or len(answer) > 1000 or SENSITIVE.search(answer):
            return "Please use only synthetic details and omit credentials. " + self.message
        return self._run(Command(resume=answer.strip()))


def main():
    load_config()
    call = SupportCall()
    while not call.done:
        call.reply(input(call.message + " "))
    print(call.message)
    print("Final call status:", call.state["resolution_status"])


if __name__ == "__main__":
    main()
