"""Loopback-only support workspace. One isolated workspace per WebSocket."""
import asyncio
import argparse
import copy
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Lock, RLock, Thread
from time import monotonic, time

import uvicorn
from elevenlabs.client import ElevenLabs
from starlette.applications import Starlette
from starlette.responses import FileResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocketDisconnect

import voice
from config import load_config
from mcp_client import tool_session
from workflow import SENSITIVE, SupportCall

HOST = "127.0.0.1:8765"
WEB = Path(__file__).with_name("web")
MICROPHONE = Lock()
SECRETS = ("ELEVENLABS_API_KEY", "OPENAI_API_KEY")
LOG = logging.getLogger("resolve.web")


def voice_client():
    key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    agent = os.getenv("ELEVENLABS_AGENT_ID", "").strip()
    if not agent:
        raise ValueError("Set ELEVENLABS_AGENT_ID for voice support.")
    return ElevenLabs(api_key=key or None, timeout=12), agent, bool(key)


def check_access():
    """Optional startup probe in the server worker environment. Never opens a call."""
    try:
        client, agent, authenticated = voice_client()
        if not authenticated:
            LOG.warning("Signed URL probe skipped: no key configured")
            return
        result = client.conversational_ai.conversations.get_signed_url(agent_id=agent)
        if not result.signed_url:
            LOG.error("Agent access probe returned no signed URL")
            return
        LOG.info("Authenticated agent access confirmed in server process")
    except Exception as error:
        LOG.error("Agent access probe failed %s", voice.diagnostic(error))


def safe_text(text):
    for name in SECRETS:
        value = os.getenv(name, "").strip()
        if value:
            text = text.replace(value, "[hidden]")
    return re.sub(r"(?i)\b(?:sk[-_]|xi-api-key|bearer\s+)\S+", "[hidden]", text)[:2000]


def display_value(value):
    """Preserve diagnostic types and redact strings, including nested fields."""
    if isinstance(value, dict):
        return {safe_text(str(k)): display_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [display_value(v) for v in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return safe_text(str(value))


class Session:
    def __init__(self, mode, ringback=False):
        self.lock = RLock()
        self.mode = mode
        self.tone_stopped = Event()
        if not ringback:
            self.tone_stopped.set()
        self.started = monotonic()
        self.finished = None
        self.processing = False
        self.ending = self.archived = False
        self.audio = None
        self.data = dict(mode=mode, started=int(time()*1000), messages=[], steps=[],
                         nodes=[], evidence=[], agent="", intent="", eligible=None,
                         active=None, diagnosis="", silence=False,
                         verification="PENDING", outcome="UNRESOLVED", error="")
        if mode == "voice":
            self.audio = voice.VoiceSession(self.observe)
            self.call = self.audio.call
        else:
            self.call = SupportCall(self.observe)
            self.observe("assistant", self.call.message)

    def observe(self, event, value):
        if event == "before_audio":
            # Only the SDK worker waits. The WebSocket must stay free to acknowledge.
            if not self.tone_stopped.is_set():
                with self.lock:
                    self.data["silence"] = True
                if not self.tone_stopped.wait(3):
                    raise TimeoutError("Browser audio handoff timed out")
            return
        with self.lock:
            if self.finished is not None:
                return
            d = self.data
            if event in ("caller", "assistant"):
                text = safe_text(value)
                if event == "caller" and SENSITIVE.search(text):
                    text = "[Sensitive wording hidden]"
                d["messages"].append([event, text])
                del d["messages"][:-80]
            elif event == "diagnosis":
                d["diagnosis"] = safe_text(value)
            elif event == "active":
                if not d["active"] or d["active"][0] != value:
                    d["active"] = [value, int(monotonic()-self.started)]
            elif event == "node":
                d["active"] = None
                node, changes = value
                d["nodes"].append([node, int(monotonic()-self.started)])
                if node == "check_employee":
                    d["eligible"] = changes["employee_eligible"]
                if node == "identify_intent":
                    d["intent"] = changes["intent"]
            elif event == "specialist":
                d["agent"] = value
            elif event == "state":
                d.update(verification=value["authentication_status"],
                         outcome=value["resolution_status"],
                         steps=[safe_text(s) for s in value["troubleshooting_steps"]])
                if value["referral_message"]:
                    d["steps"] = [safe_text(value["referral_message"])]
            elif event in ("tool", "tool_error"):
                name, result = value
                d["evidence"].append([name, "Tool failed" if event == "tool_error"
                                      else display_value(result)])

    def finish(self, error=""):
        with self.lock:
            if self.finished is None:
                self.data["active"] = None
                self.finished = monotonic()
                self.data["error"] = error

    def stop(self):
        self.ending = True
        if self.audio:
            self.audio.stop.set()
            self.tone_stopped.set()
        else:
            self.finish()

    def run_audio(self):
        try:
            LOG.info("Voice worker started, microphone reserved")
            client, agent, authenticated = voice_client()
            voice.run_voice(client, agent, authenticated, session=self.audio)
            if not self.call.done and not self.ending:
                self.finish("Voice disconnected or reached its safety limit. Check the agent settings.")
        except Exception as error:
            stage = self.audio.stage
            detail = self.audio.failure or voice.diagnostic(error)
            LOG.error("Voice failed at %s: %s", stage, detail)
            if stage == "signed URL request":
                hint = voice.check_error(error)
            elif stage == "Windows audio startup":
                hint = "Check Windows microphone permissions and default input and output devices."
            else:
                hint = "Check the local server console."
            self.finish(f"Voice failed during {stage} ({detail}). {hint}")
        finally:
            self.audio.close()
            MICROPHONE.release()
            LOG.info("Voice worker stopped, microphone released")
            self.finish()

    def reply(self, text):
        try:
            self.observe("caller", text)
            self.observe("assistant", self.call.reply(text))
            if self.call.done:
                self.finish()
        except Exception:
            self.finish("The workflow stopped unexpectedly. Start a new session.")
        finally:
            with self.lock:
                self.processing = False

    def snapshot(self):
        with self.lock:
            state = copy.deepcopy(self.data)
            a = self.audio
            now = monotonic()
            state["seconds"] = int((self.finished if self.finished is not None else now)-self.started)
            state["muted"] = bool(a and a.muted.is_set())
            if self.finished is not None:
                phase = "error" if state["error"] else "ended"
            elif a and a.stop.is_set():
                phase = "ending"
            elif a and not a.audio_ready.is_set():
                phase = "connecting"
            elif self.processing or (a and a.busy):
                phase = "thinking"
            elif a and a.play_until > now:
                phase = "speaking"
            elif a and a.terminal_at is not None:
                phase = "finishing"
            elif a:
                phase = "muted" if state["muted"] else "listening"
            else:
                phase = "typing"
            state["phase"] = phase
            return state


class Workspace:
    def __init__(self):
        self.current = None
        self.history = []
        self.notice = ""

    def command(self, msg):
        action = msg.get("action")
        self.notice = ""
        s = self.current
        if action == "start":
            mode = msg.get("mode")
            if mode not in ("voice", "text") or (s and s.finished is None):
                return
            if not os.getenv("OPENAI_API_KEY", "").strip():
                self.notice = "Add OPENAI_API_KEY to .env and restart the local server."
                return
            if mode == "voice":
                if not os.getenv("ELEVENLABS_API_KEY", "").strip() and os.getenv("ELEVENLABS_PUBLIC_AGENT") != "1":
                    self.notice = "Add ELEVENLABS_API_KEY to .env or switch to text."
                    return
                if not os.getenv("ELEVENLABS_AGENT_ID", "").strip():
                    self.notice = "Add ELEVENLABS_AGENT_ID to .env or switch to text."
                    return
                if not MICROPHONE.acquire(blocking=False):
                    self.notice = "The microphone is in use by another session."
                    return
            try:
                self.archive()
                self.current = Session(mode, ringback=mode == "voice" and msg.get("ringback") is True)
                if mode == "voice":
                    Thread(target=self.current.run_audio, name="VoiceWorker", daemon=True).start()
            except Exception as error:
                LOG.error("Session initialization failed %s", voice.diagnostic(error))
                if mode == "voice":
                    MICROPHONE.release()
                self.current = s
                self.notice = "Could not initialize the support session."
        elif s and s.finished is None:
            if action == "end":
                s.stop()
            elif action == "silent" and s.audio and msg.get("started") == s.data["started"]:
                s.tone_stopped.set()
            elif action == "mute" and s.audio:
                if msg.get("muted") is True:
                    s.audio.muted.set()
                else:
                    s.audio.muted.clear()
            elif action == "reply" and not s.audio and not s.processing:
                text = msg.get("text")
                if isinstance(text, str) and 0 < len(text.strip()) <= 1000:
                    if safe_text(text) != text:
                        self.notice = "Remove credentials before sending."
                        return
                    s.processing = True
                    Thread(target=s.reply, args=(text,), daemon=True).start()

    def archive(self):
        s = self.current
        if s and s.finished is not None and not s.archived:
            snap = s.snapshot()
            keys = ("mode", "started", "agent", "outcome", "seconds", "phase")
            self.history.insert(0, {k: snap[k] for k in keys})
            del self.history[30:]
            s.archived = True

    def snapshot(self):
        self.archive()
        return dict(session=self.current.snapshot() if self.current else None,
                    history=self.history.copy(), notice=self.notice)


async def discover(app):
    try:
        async with asyncio.timeout(20), tool_session() as session:
            result = await session.list_tools()
            app.state.tools = {t.name: t.description for t in result.tools}
    except Exception:
        app.state.tools = {}


@asynccontextmanager
async def lifespan(app):
    load_config()
    logging.getLogger("elevenlabs.conversational_ai.conversation").disabled = True
    LOG.info("Server pid=%s configured: ElevenLabs=%s OpenAI=%s agent_override=%s",
             os.getpid(), *(bool(os.getenv(name, "").strip()) for name in
                            (*SECRETS, "ELEVENLABS_AGENT_ID")))
    if getattr(app.state, "check_access", False):
        await asyncio.to_thread(check_access)
    app.state.tools = None
    task = asyncio.create_task(discover(app))
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def workspace(ws):
    if ws.headers.get("host") != HOST or ws.headers.get("origin") != "http://" + HOST:
        await ws.close(code=1008)
        return
    await ws.accept()
    LOG.info("Browser WebSocket connected")
    desk = Workspace()
    previous = None
    try:
        while True:
            data = desk.snapshot()
            data["tools"] = ws.app.state.tools
            if data != previous:
                await ws.send_json(data)
                previous = data
            try:
                command = await asyncio.wait_for(ws.receive_json(), 0.2)
                if isinstance(command, dict):
                    desk.command(command)
                    previous = None
            except TimeoutError:
                pass
    except (WebSocketDisconnect, ValueError):
        pass
    finally:
        LOG.info("Browser WebSocket closed")
        if desk.current:
            desk.current.stop()


async def asset(request):
    name = request.url.path[1:] or "index.html"
    return FileResponse(WEB / name, headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": f"default-src 'self'; connect-src ws://{HOST}; frame-ancestors 'none'; base-uri 'none'",
        "Referrer-Policy": "no-referrer",
    })


app = Starlette(lifespan=lifespan, routes=[
    Route("/", asset), Route("/style.css", asset), Route("/app.js", asset),
    WebSocketRoute("/session", workspace),
])

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-access", action="store_true",
                        help="Verify signed URL access during startup without starting a call")
    app.state.check_access = parser.parse_args().check_access
    log = logging.getLogger("resolve")
    log.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(threadName)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.propagate = False
    print("ResolveVoiceAI  http://" + HOST)
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False, ws_max_size=8192)
