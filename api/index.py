"""One serverless handler for Vercel and the local Python server."""
import base64
import hashlib
import hmac
import json
import mimetypes
import os
import sys
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from assistant.core import process


def secret():
    value = os.getenv("SESSION_SECRET") or os.getenv("OPENAI_API_KEY")
    if not value:
        # Local-only fallback; deployed app must have a stable secret.
        value = "local-demo-only-use-a-server-secret"
    return value.encode()


def sign_state(state):
    payload = base64.urlsafe_b64encode(json.dumps({**state, "exp": int(time.time()) + 86400}).encode()).decode()
    signature = hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + signature


def read_state(cookie):
    try:
        c = SimpleCookie(cookie)
        payload, signature = c["praktika_session"].value.rsplit(".", 1)
        if not hmac.compare_digest(signature, hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()):
            return {"count": 0}
        state = json.loads(base64.urlsafe_b64decode(payload))
        return state if state.get("exp", 0) > time.time() else {"count": 0}
    except (ValueError, KeyError, TypeError):
        return {"count": 0}


class handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Do not log questions, cookies or API credentials.

    def json_response(self, data, state=None, code=200):
        content = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if state is not None:
            secure = "; Secure" if os.getenv("VERCEL") else ""
            self.send_header("Set-Cookie", "praktika_session=" + sign_state(state) + "; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400" + secure)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/api", "/api/", "/api/index", "/api/index.py"):
            state = read_state(self.headers.get("Cookie", ""))
            self.json_response({"status": "ok", "gpt_configured": bool(os.getenv("OPENAI_API_KEY")), "stub_calls": state.get("count", 0),
                                "pending": bool(state.get("pending")), "model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini")})
            return
        # Local static serving: only explicit public files, never project root.
        target = (ROOT / "public" / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
        if not target.is_relative_to((ROOT / "public").resolve()) or not target.is_file():
            self.send_error(404)
            return
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(str(target))[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if urlparse(self.path).path not in ("/api", "/api/", "/api/index", "/api/index.py"):
            self.json_response({"error": "Не найдено"}, code=404)
            return
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            self.json_response({"error": "Недопустимый источник запроса"}, code=403)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 12000:
                raise ValueError("Недопустимый размер запроса")
            if "application/json" not in self.headers.get("Content-Type", ""):
                raise ValueError("Ожидается JSON")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Ожидается объект JSON")
            data, state = process(body, read_state(self.headers.get("Cookie", "")))
            self.json_response(data, state)
        except (ValueError, UnicodeDecodeError) as error:
            self.json_response({"error": str(error)}, code=400)
        except Exception:
            self.json_response({"error": "Не удалось обработать запрос. Попробуйте снова."}, code=500)
