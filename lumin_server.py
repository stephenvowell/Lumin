"""Lumin server mode — Lumin on your phone.

Run on the Pi (or any machine that runs Lumin):

    python lumin_server.py

Then open the phone page at http://<this-machine>:8100/ — or, for the
microphone to work on a phone, https://<this-machine>.ts.net:8100/ with
Tailscale certs (see README, "Phone"). Add the page to the home screen
and it behaves like an app: hold the button, talk, hear Lumin answer.

One endpoint does the whole loop, reusing lumin.py — no new dependencies,
standard library HTTP server only:

    POST /api/talk   audio (or {"text": "..."})  ->  {"heard", "reply", "audio_b64"}

The loop is the desktop loop: Groq Whisper hears, the configured model
answers with the configured personality, Edge TTS speaks. v1 is plain
chat on purpose: no tools, so nothing on the server can act (no web
search, no Home Assistant) — the phone asks, Lumin answers.

Single-user by design: turns run one at a time under a lock, and the
conversation (plus memory) is shared, like talking to one Lumin.

Optional lock on the door: set LUMIN_SERVER_TOKEN in .env and the phone
must send it (the page has a Settings field for it, saved on the phone).
Without a token the server trusts the local network / tailnet.
"""

import argparse
import asyncio
import base64
import io
import json
import os
import re
import ssl
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import lumin
from lumin import (
    LuminConfig,
    build_chat_context,
    chunk_for_speech,
    clean_text_for_speech,
    groq_chat_create,
    resolve_temperature,
    resolve_voice_settings,
    trim_history,
)
from lumin_memory import UserMemory

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PHONE_PAGE_PATH = os.path.join(APP_DIR, "lumin_phone.html")

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
<circle cx="50" cy="50" r="48" fill="#0F3D3A"/>
<rect x="42" y="22" width="16" height="34" rx="8" fill="#FEF0C7"/>
<path d="M30 50a20 20 0 0 0 40 0" fill="none" stroke="#FEF0C7" stroke-width="6" stroke-linecap="round"/>
<line x1="50" y1="70" x2="50" y2="82" stroke="#FEF0C7" stroke-width="6" stroke-linecap="round"/>
<line x1="38" y1="82" x2="62" y2="82" stroke="#FB923C" stroke-width="6" stroke-linecap="round"/>
</svg>
"""

MANIFEST = {
    "name": "Lumin",
    "short_name": "Lumin",
    "display": "standalone",
    "start_url": "/",
    "background_color": "#0F3D3A",
    "theme_color": "#0F3D3A",
    "icons": [
        {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"},
    ],
}

FALLBACK_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Lumin</title></head>
<body><h1>Lumin</h1><p>Phone page file (lumin_phone.html) not found next to
lumin_server.py. The API still works: POST audio to /api/talk.</p></body></html>
"""


def transcribe_upload(data, filename, mime):
    """Send uploaded audio bytes to Groq Whisper, with retries."""
    for attempt in range(LuminConfig.API_MAX_RETRIES + 1):
        try:
            result = lumin.client.audio.transcriptions.create(
                model=LuminConfig.STT_MODEL,
                file=(filename, data, mime),
                language="en",
            )
            return (result.text or "").strip()
        except Exception as exc:
            if attempt >= LuminConfig.API_MAX_RETRIES:
                raise
            time.sleep(min(8.0, 0.5 * (2 ** attempt)))
    return ""


def chat_text(history):
    """One plain chat turn (no tools): the model answers, nothing acts."""
    response = groq_chat_create(
        model=LuminConfig.LLM_MODEL,
        messages=history,
        max_tokens=LuminConfig.MAX_TOKENS,
        temperature=resolve_temperature(),
        stream=False,
    )
    return (response.choices[0].message.content or "").strip()


def synthesize(text):
    """Speak text with Edge TTS, return MP3 bytes (or None)."""
    text = clean_text_for_speech(text)
    # Say the name as "Luman" (like "human"): Edge TTS reads "Lumin" wrong.
    text = re.sub(r"\bLumin\b", "Luman", text)
    if not text:
        return None
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        path = tmp.name
    try:
        asyncio.run(lumin._synthesize_to_file(text, path))
        with open(path, "rb") as handle:
            return handle.read()
    except Exception:
        # One long call failed: synthesize per chunk and join the frames.
        parts = []
        for chunk in chunk_for_speech(text):
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                chunk_path = tmp.name
            try:
                asyncio.run(lumin._synthesize_to_file(chunk, chunk_path))
                with open(chunk_path, "rb") as handle:
                    parts.append(handle.read())
            except Exception:
                continue
            finally:
                try:
                    os.remove(chunk_path)
                except OSError:
                    pass
        return b"".join(parts) if parts else None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def filename_for(mime):
    return {
        "audio/webm": "speech.webm",
        "audio/mp4": "speech.m4a",
        "audio/mpeg": "speech.mp3",
        "audio/ogg": "speech.ogg",
        "audio/wav": "speech.wav",
        "audio/x-wav": "speech.wav",
        "video/webm": "speech.webm",
    }.get(mime.split(";")[0].strip().lower(), "speech.webm")


def b64(data):
    return base64.b64encode(data).decode("ascii") if data else None


def _looks_like_tool_call(text):
    """True when the model's reply is a tool-call JSON instead of an answer."""
    if not text:
        return False
    stripped = text.strip()
    for fence in ("```json", "```"):
        if stripped.startswith(fence):
            stripped = stripped[len(fence):].strip()
            if stripped.endswith("```"):
                stripped = stripped[:-3].strip()
            break
    if not stripped.startswith("{"):
        return False
    try:
        data = json.loads(stripped)
    except Exception:
        return False
    return isinstance(data, dict) and "tool" in data


def strip_tool_instructions(prompt):
    """The phone server has no tools: drop the shared tool instructions.

    Otherwise the model emits tool calls for live facts and Groq rejects
    the turn ("Tool choice is none, but model called a tool").
    """
    drop = (
        "Use web_search for current events, news, weather, live facts, or anything that "
        "requires up-to-date internet information. Use fetch_webpage when you need more "
        "detail from a specific search result URL. If a search returns nothing, say so plainly."
    )
    prompt = prompt.replace(drop, "")
    return (
        prompt
        + " You have no tools and cannot search the internet. Never emit tool calls or JSON. "
        "Answer directly from what you know, and if you do not know a live fact, say so plainly."
    )


class LuminServer:
    """One shared conversation, one turn at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.memory = (
            UserMemory(LuminConfig.MEMORY_FILE, default_name=LuminConfig.USER_NAME)
            if LuminConfig.MEMORY_ENABLED
            else None
        )
        system_prompt, self.user_name = build_chat_context(self.memory)
        system_prompt = strip_tool_instructions(system_prompt)
        self.history = [{"role": "system", "content": system_prompt}]
        self.log_path = lumin.create_session_log_path()

    def handle_text(self, text):
        """Run one turn: think, remember, log, speak. Returns (reply, mp3)."""
        with self.lock:
            self.history.append({"role": "user", "content": text})
            self.history = trim_history(self.history)
            reply = chat_text(self.history)
            if _looks_like_tool_call(reply):
                # v1 has no tools: ask once for a plain spoken answer instead.
                self.history.append(
                    {
                        "role": "user",
                        "content": "Answer that directly in plain speech, without calling any tools.",
                    }
                )
                self.history = trim_history(self.history)
                reply = chat_text(self.history)
            self.history.append({"role": "assistant", "content": reply})
            if self.memory:
                self.memory.observe_exchange(text, reply)
            lumin.write_to_file(self.log_path, text, reply)
            audio = synthesize(reply) if reply else None
            return reply, audio


SERVER = None


class Handler(BaseHTTPRequestHandler):
    server_version = "LuminServer/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send_bytes(self, status, data, content_type):
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, status, obj):
        self._send_bytes(status, json.dumps(obj).encode("utf-8"), "application/json")

    def _check_auth(self):
        token = LuminConfig.SERVER_TOKEN
        if not token:
            return True
        supplied = self.headers.get("Authorization", "")
        if supplied.startswith("Bearer "):
            supplied = supplied[7:]
        if not supplied:
            supplied = self.headers.get("X-Lumin-Token", "")
        return supplied == token

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            try:
                with open(PHONE_PAGE_PATH, "rb") as handle:
                    page = handle.read()
            except OSError:
                page = FALLBACK_PAGE.encode("utf-8")
            self._send_bytes(200, page, "text/html; charset=utf-8")
        elif path == "/icon.svg":
            self._send_bytes(200, ICON_SVG.encode("utf-8"), "image/svg+xml")
        elif path == "/manifest.json":
            self._send_json(200, MANIFEST)
        elif path == "/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "personality": lumin.PERSONALITY_PRESETS[
                        lumin.PERSONALITY_KEY
                    ]["label"],
                    "model": LuminConfig.LLM_MODEL,
                    "voice": lumin.VOICE_SETTINGS.get("voice", ""),
                },
            )
        else:
            self._send_json(404, {"error": "not found"})

    def _transcribe_multipart(self, body, content_type):
        """Pull the `audio` file part out of a multipart upload.

        Hand-rolled: the `cgi` module (the old way to do this) was
        removed in Python 3.13. The boundary is a long random string,
        so splitting the body on it is safe for audio data in practice.
        """
        match = re.search(r"boundary=([^;]+)", content_type)
        if not match:
            return None
        boundary = match.group(1).strip().strip('"').encode("utf-8")
        for part in body.split(b"--" + boundary):
            if b"Content-Disposition:" not in part:
                continue
            head, sep, data = part.partition(b"\r\n\r\n")
            if not sep:
                continue
            name = re.search(rb'name="([^"]+)"', head)
            if not name or name.group(1) != b"audio":
                continue
            filename = re.search(rb'filename="([^"]+)"', head)
            mime = re.search(rb"Content-Type:\s*([^\r\n]+)", head)
            if data.endswith(b"\r\n"):
                data = data[:-2]
            return transcribe_upload(
                data,
                filename.group(1).decode("utf-8") if filename else "speech.webm",
                mime.group(1).decode("utf-8").strip() if mime else "audio/webm",
            )
        return None

    def do_POST(self):
        if urlparse(self.path).path != "/api/talk":
            self._send_json(404, {"error": "not found"})
            return
        if not self._check_auth():
            self._send_json(401, {"error": "unauthorized — check the server token"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self._send_json(400, {"error": "empty request"})
            return
        body = self.rfile.read(length)
        content_type = self.headers.get("Content-Type", "")
        try:
            if content_type.startswith("application/json"):
                payload = json.loads(body.decode("utf-8"))
                heard = (payload.get("text") or "").strip()
                if not heard:
                    self._send_json(400, {"error": "empty text"})
                    return
            elif content_type.startswith("multipart/"):
                heard = self._transcribe_multipart(body, content_type)
                if heard is None:
                    self._send_json(400, {"error": "no audio in upload"})
                    return
            elif content_type.startswith(("audio/", "video/")):
                mime = content_type.split(";")[0].strip()
                heard = transcribe_upload(body, filename_for(mime), mime)
            else:
                # Unknown type: try it as audio anyway (some recorders lie).
                heard = transcribe_upload(body, "speech.webm", "audio/webm")
        except Exception as exc:
            self._send_json(502, {"error": "could not hear that: %s" % exc})
            return

        if not heard:
            reply = "I didn't catch that — say it again?"
            audio = synthesize(reply)
            self._send_json(
                200,
                {
                    "heard": "",
                    "reply": reply,
                    "audio_b64": b64(audio),
                    "audio_mime": "audio/mpeg",
                },
            )
            return

        print(f"Phone: {heard}")
        try:
            reply, audio = SERVER.handle_text(heard)
        except Exception as exc:
            self._send_json(502, {"error": "Lumin could not answer: %s" % exc})
            return
        print(f"Lumin: {reply[:160]}")
        self._send_json(
            200,
            {
                "heard": heard,
                "reply": reply,
                "audio_b64": b64(audio),
                "audio_mime": "audio/mpeg",
            },
        )


def main():
    global SERVER

    parser = argparse.ArgumentParser(
        description="Lumin server mode — Lumin on your phone"
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bind address")
    parser.add_argument("--port", type=int, default=None, help="Port (default 8100)")
    parser.add_argument("--tls-cert", default=None, help="TLS certificate file")
    parser.add_argument("--tls-key", default=None, help="TLS private key file")
    args = parser.parse_args()

    port = args.port or LuminConfig.SERVER_PORT
    cert = args.tls_cert or LuminConfig.SERVER_TLS_CERT
    key = args.tls_key or LuminConfig.SERVER_TLS_KEY

    lumin.VOICE_SETTINGS = resolve_voice_settings()
    SERVER = LuminServer()

    server = ThreadingHTTPServer((args.host, port), Handler)
    if cert and key:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        scheme = "https"
    else:
        scheme = "http"

    label = lumin.PERSONALITY_PRESETS[lumin.PERSONALITY_KEY]["label"]
    print(f"Lumin server ready — {label} mode, model {LuminConfig.LLM_MODEL}.")
    print(f"Phone page: {scheme}://<this-machine>:{port}/")
    if scheme == "http":
        print(
            "Note: a phone microphone needs HTTPS — use Tailscale certs "
            "(see README, 'Phone')."
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
        if SERVER.memory:
            SERVER.memory.finalize_session(SERVER.history)


if __name__ == "__main__":
    main()
