"""Local microphone and speaker adapter for a single ElevenLabs conversation."""
import argparse
import getpass
import logging
import os
import signal
import sys
import warnings
from threading import Condition, Event, current_thread, main_thread
from time import monotonic

import httpx
from elevenlabs.client import ElevenLabs
from elevenlabs.core.api_error import ApiError
from elevenlabs.conversational_ai.conversation import ClientTools, Conversation, ConversationInitiationData
from elevenlabs.conversational_ai.default_audio_interface import DefaultAudioInterface

from workflow import EMPLOYEE_PROMPT, ESCALATION, SupportCall
from config import load_config

TOOL = "resolve_turn"


LOG = logging.getLogger("resolve.voice")
WAIT = "Wait silently for new caller speech. Do not repeat or call the tool again."
GREETING = "Welcome to ResolveVoiceAI. This is a simulation. Never share passwords or codes. " + EMPLOYEE_PROMPT
MAX_SECONDS = 300
MAX_TOOLS = 16
TRANSCRIPT_WAIT = 0.75


def diagnostic(error):
    """Describe the exception chain without rendering provider messages or URLs."""
    parts = []
    while error is not None and len(parts) < 5:
        name = type(error).__name__
        for attr in ("status_code", "errno", "winerror"):
            number = getattr(error, attr, None)
            if type(number) is int:
                name += f" {attr}={number}"
        parts.append(name)
        error = error.__cause__ or error.__context__
    return " <- ".join(parts)


class VoiceSession:
    def __init__(self, observe=None):
        self.observe = observe or (lambda *_: None)
        self.muted = Event()
        self.audio_ready = Event()
        self.stage = "client initialization"
        self.failure = ""
        self.call = SupportCall(observe)
        self.tools = ClientTools()
        self.tools.register(TOOL, self.resolve)
        self.ready = Condition()
        self.pending = None
        self.busy = False
        self.waiting = False
        self.closed = False
        self.handled = set()
        self.calls = self.misses = 0
        self.terminal_at = None
        self.stop = Event()
        self.started = monotonic()
        self.play_until = 0.0

    def transcript(self, text: str):
        with self.ready:
            if self.closed or self.busy or self.terminal_at is not None or not text.strip():
                LOG.info("user_transcript ignored")
                return
            LOG.info("user_transcript pending replaced=%s", self.pending is not None)
            self.observe("caller", text)
            self.pending = text
            self.ready.notify_all()

    def agent_response(self, text):
        self.observe("assistant", text)
        LOG.info("agent_response employee_prompt=%s", "employee" in text.lower())

    def resolve(self, params: dict) -> str:
        key = params.get("tool_call_id")
        with self.ready:
            self.calls += 1
            LOG.info("client_tool_call count=%d pending=%s", self.calls, self.pending is not None)
            if self.closed:
                return ESCALATION
            if self.calls > MAX_TOOLS:
                LOG.info("stop tool_limit")
                self.stop.set()
            if self.stop.is_set() or self.terminal_at is not None:
                return WAIT
            if not isinstance(key, str) or not key or key in self.handled:
                LOG.info("tool ignored invalid_or_duplicate")
                return WAIT
            self.handled.add(key)
            if self.busy or self.waiting:
                LOG.info("tool ignored busy")
                return WAIT
            self.waiting = True
            self.ready.notify_all()
            # Wait only in the SDK tool worker. The receive thread delivers transcripts.
            self.ready.wait_for(lambda: self.pending is not None or self.closed or self.stop.is_set(),
                                timeout=TRANSCRIPT_WAIT)
            self.waiting = False
            if self.closed or self.stop.is_set():
                return WAIT
            if self.pending is None:
                self.misses += 1
                LOG.info("tool missing_transcript consecutive=%d", self.misses)
                if self.misses >= 3:
                    self.stop.set()
                return WAIT
            self.misses = 0
            self.busy = True
            answer, self.pending = self.pending, None
        try:
            message = self.call.reply(answer)
            terminal = self.call.done
        except Exception:
            LOG.info("workflow failure")
            message, terminal = ESCALATION, True
        with self.ready:
            self.busy = False
            if self.closed:
                return WAIT
            LOG.info("workflow resumed terminal=%s", terminal)
            if terminal:
                self.terminal_at = monotonic()
            return message

    def should_end(self):
        now = monotonic()
        if self.stop.is_set():
            return True
        if now - self.started >= MAX_SECONDS:
            LOG.info("stop duration_limit")
            return True
        with self.ready:
            if self.terminal_at is None:
                return False
            # Give the relay time to speak the last result, but never wait indefinitely.
            elapsed = now - self.terminal_at
            played = self.play_until > self.terminal_at and now >= self.play_until + 0.6
            return elapsed >= 12 or (elapsed >= 2 and played)

    def close(self):
        with self.ready:
            self.closed = True
            self.pending = None
            self.stop.set()
            self.ready.notify_all()


class GuardedAudio:
    """Half-duplex feedback guard for SDK 16 kHz mono PCM16 playback."""
    def __init__(self, session):
        self.device = DefaultAudioInterface()
        self.session = session

    def start(self, send):
        def microphone(chunk):
            if self.session.stop.is_set():
                return
            muted = (self.session.muted.is_set() or monotonic() < self.session.play_until + 0.3
                     or self.session.terminal_at is not None or self.session.busy)
            send(bytes(len(chunk)) if muted else chunk)

        self.session.stage = "browser audio handoff"
        self.session.observe("before_audio", None)
        if self.session.stop.is_set():
            return
        self.session.stage = "Windows audio startup"
        try:
            self.device.start(microphone)
        except Exception as error:
            self.session.failure = diagnostic(error)
            LOG.error("audio startup failed %s", self.session.failure)
            raise
        self.session.stage = "audio streaming"
        self.session.audio_ready.set()
        LOG.info("audio started")

    def output(self, audio):
        now = monotonic()
        if now >= self.session.play_until:
            LOG.info("audio playback")
        self.session.play_until = max(now, self.session.play_until) + len(audio) / 32000
        self.device.output(audio)

    def interrupt(self):
        LOG.info("audio interruption")
        self.device.interrupt()
        self.session.play_until = 0.0

    def stop(self):
        self.session.audio_ready.clear()
        self.device.stop()
        LOG.info("audio stopped")


def run_voice(client, agent_id, requires_auth, *, override_greeting=False, session=None):
    session = session or VoiceSession()
    disconnected = Event()
    failed = Event()

    def on_disconnect(details):
        code = getattr(details, "close_code", None)
        LOG.info("disconnect stage=%s error=%s close_code=%s", session.stage,
                 details.reason == "error", code if type(code) is int else None)
        if details.reason == "error":
            if not session.failure:
                session.failure = f"WebSocket close {code}" if type(code) is int else "SDK disconnect"
            failed.set()
        session.close()
        disconnected.set()

    def unknown_tool(_):
        LOG.info("stop unregistered_tool")
        session.stop.set()

    config = ConversationInitiationData(
        conversation_config_override={"agent": {"first_message": GREETING}}
    ) if override_greeting else None
    session.stage = "SDK initialization"
    conversation = Conversation(
        client, agent_id, requires_auth=requires_auth, config=config,
        audio_interface=GuardedAudio(session),
        client_tools=session.tools,
        callback_user_transcript=session.transcript,
        callback_agent_response=session.agent_response,
        callback_unhandled_client_tool_call=unknown_tool,
        callback_disconnect=on_disconnect,
    )
    interrupted = False

    def request_stop(signum, frame):
        nonlocal interrupted
        interrupted = True

    previous = {}
    if current_thread() is main_thread():
        for sig in (signal.SIGINT, getattr(signal, "SIGBREAK", None)):
            if sig is not None:
                previous[sig] = signal.signal(sig, request_stop)
    try:
        LOG.info("session starting greeting_override=%s", override_greeting)
        if session.stop.is_set():
            return
        session.stage = "signed URL request" if requires_auth else "WebSocket connection"
        conversation.start_session()
        if session.stage == "signed URL request" and not disconnected.is_set():
            session.stage = "WebSocket connection"
        LOG.info("SDK worker started authenticated=%s", requires_auth)
        # Short waits let Windows deliver SIGINT. Never join a running call.
        while not disconnected.wait(0.1):
            if interrupted or session.should_end():
                LOG.info("stop requested interrupt=%s", interrupted)
                break
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        session.close()
        conversation.end_session()
    conversation.wait_for_session_end()
    if failed.is_set():
        raise RuntimeError("Voice session failed")
    print("Voice session stopped.")


def inspect_agent(client, agent_id):
    # Only report fixed predicates. Never print remote prompts, IDs or tool arguments.
    agent = client.conversational_ai.agents.get(agent_id=agent_id)
    cfg = agent.conversation_config.model_dump(mode="json")
    settings = cfg.get("conversation") or {}
    events = settings.get("client_events") or []
    persona = cfg.get("agent") or {}
    prompt = persona.get("prompt") or {}
    tools = prompt.get("tools") or []
    tool = next((t for t in tools if t.get("name") == TOOL and t.get("type") == "client"), None)
    print("Default configuration, verify live traffic routing in the dashboard.")
    print("First message mentions employee:", "employee" in (persona.get("first_message") or "").lower())
    print("Prompt mentions resolve_turn:", TOOL in (prompt.get("prompt") or ""))
    print("resolve_turn waits for response:", tool.get("expects_response") is True if tool else "unverified")
    print("Referenced tool count:", len(prompt.get("tool_ids") or []))
    for event in ("user_transcript", "client_tool_call", "agent_response", "audio", "interruption"):
        print(event, "enabled:", event in events)
    limit = settings.get("max_duration_seconds")
    print("Maximum seconds:", limit if isinstance(limit, int) else "default")


def check_error(error):
    """Never print response bodies, headers, signed URLs or exception text."""
    if isinstance(error, ApiError):
        detail = error.body.get("detail") if isinstance(error.body, dict) else None
        code = detail.get("status") if isinstance(detail, dict) else None
        if code == "missing_permissions":
            hint = "The key lacks permission to request a conversation signed URL."
        elif code == "invalid_api_key":
            hint = "ElevenLabs rejected the API key. Check the active key in this terminal."
        else:
            hint = {
                401: "Check key validity and permissions for ElevenLabs Agents.",
                403: "Check key permissions and workspace access to this agent.",
                404: "Check the agent ID and whether this key can access its workspace.",
                422: "Check the agent ID and signed URL request settings.",
                429: "Request limit reached. Wait before retrying.",
            }.get(error.status_code, "The signed URL request failed.")
        return f"ElevenLabs HTTP {error.status_code}: {hint}"
    if isinstance(error, httpx.TimeoutException):
        return "ElevenLabs request timed out. Check network and proxy settings."
    if isinstance(error, httpx.RequestError):
        return f"Network error ({type(error).__name__}). Check DNS, proxy and TLS settings."
    return f"Signed URL check failed ({type(error).__name__}). Check the installed SDK."


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--debug", action="store_true", help="Log event types and state only")
    parser.add_argument("--override-greeting", action="store_true", help="Requires first message override permission")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--inspect", action="store_true", help="Read default agent configuration without audio")
    modes.add_argument("--check", action="store_true", help="Check authenticated agent access without audio")
    args = parser.parse_args()
    load_config()
    if args.debug:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        LOG.addHandler(handler)
        LOG.setLevel(logging.INFO)
        LOG.propagate = False
    agent_id = os.getenv("ELEVENLABS_AGENT_ID", "").strip()
    if not agent_id:
        parser.error("Set ELEVENLABS_AGENT_ID for voice support.")
    key = os.getenv("ELEVENLABS_API_KEY", "").strip() or None
    if not key and (args.inspect or args.check) and sys.stdin.isatty():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                key = getpass.getpass("ElevenLabs API key (hidden, this run only): ").strip()
        except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
            raise SystemExit("No key entered securely. Set ELEVENLABS_API_KEY and retry.") from None
    if not key and (args.inspect or args.check or os.getenv("ELEVENLABS_PUBLIC_AGENT") != "1"):
        parser.error("Set ELEVENLABS_API_KEY for authenticated access.")
    if not (args.inspect or args.check) and not os.getenv("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY before starting voice support.")
    # SDK exception text may contain a signed URL.
    logging.getLogger("elevenlabs.conversational_ai.conversation").disabled = True
    try:
        client = ElevenLabs(api_key=key)
        if args.inspect:
            inspect_agent(client, agent_id)
            return
        if args.check:
            result = client.conversational_ai.conversations.get_signed_url(agent_id=agent_id)
            if not result.signed_url:
                raise SystemExit("ElevenLabs returned no signed URL.")
            print("Authenticated agent access confirmed.")
            return
        print("Synthetic calls only. Never share credentials. Press Ctrl+C to stop.")
        run_voice(client, agent_id, bool(key), override_greeting=args.override_greeting)
    except KeyboardInterrupt:
        print("Voice session stopped.")
    except Exception as error:
        if args.inspect:
            status = error.status_code if isinstance(error, ApiError) else type(error).__name__
            raise SystemExit(f"Agent inspection failed ({status}). Check agent read access.") from None
        if args.check:
            raise SystemExit(check_error(error)) from None
        raise SystemExit("Voice connection failed. Check credentials, agent settings, network and audio devices.") from None


if __name__ == "__main__":
    main()
