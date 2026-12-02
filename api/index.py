"""Vercel (serverless) entrypoint: status dashboard + Telegram webhook.

Vercel cannot run long-polling bots, ffmpeg or multi-minute downloads, so this
build works in webhook mode and replies instantly:
  * direct link -> a Download button pointing at the original file
  * .m3u8 link  -> explains that conversion needs the Render/Docker build
Standard library only, so there is nothing to install.
"""
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as C  # noqa: E402
import messages as M  # noqa: E402
from webui import render  # noqa: E402

URL_RE = re.compile(r"https?://\S+")
API = f"https://api.telegram.org/bot{C.BOT_TOKEN}"
# Telegram sends this back on every webhook call; derived so no extra env var is needed.
SECRET = hashlib.sha256(C.BOT_TOKEN.encode()).hexdigest()[:32]


def tg(method: str, **payload) -> dict:
    req = urllib.request.Request(
        f"{API}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except Exception:  # noqa: BLE001
            return {"ok": False, "description": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "description": type(e).__name__}


def public_url() -> str:
    if C.BASE_URL:
        return C.BASE_URL
    host = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") or os.environ.get("VERCEL_URL") or ""
    return f"https://{host}" if host else ""


# ----------------------------- Telegram update handling ---------------------
def reply(chat_id: int, text: str, button: tuple[str, str] | None = None) -> None:
    payload = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    if button:
        payload["reply_markup"] = {"inline_keyboard": [[{"text": button[0], "url": button[1]}]]}
    tg("sendMessage", **payload)


def handle_update(update: dict) -> None:
    msg = update.get("message") or {}
    text = (msg.get("text") or "").strip()
    chat_id = (msg.get("chat") or {}).get("id")
    user_id = (msg.get("from") or {}).get("id")
    if not text or chat_id is None:
        return
    if C.ALLOWED_USERS and user_id not in C.ALLOWED_USERS:
        return

    cmd = text.split()[0].split("@")[0].lower()
    if cmd in ("/start", "/help"):
        return reply(chat_id, M.VERCEL_START)
    if cmd == "/status":
        dash = M.STATUS_DASHBOARD_LINE.format(url=public_url()) if public_url() else ""
        return reply(chat_id, M.VERCEL_STATUS.format(dashboard=dash))

    urls = URL_RE.findall(text)
    if not urls:
        return reply(chat_id, M.NO_LINK)
    custom = text.replace(urls[0], "").strip() if len(urls) == 1 else ""
    for url in urls[:3]:
        if ".m3u8" in url.lower():
            reply(chat_id, M.VERCEL_HLS.format(url=url))
        else:
            name = f"\n📄 {custom}" if custom else ""
            reply(chat_id, M.VERCEL_LINK.format(name=name), (M.DONE_BUTTON, url))


# ----------------------------- Pages / API ----------------------------------
def dashboard_html() -> str:
    refresh = C.REFRESH_SECONDS
    now = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    if not C.BOT_TOKEN:
        return render("status_serverless.html", status_class="bad", status_text="BOT_TOKEN not set",
                      bot_name="-", webhook="Not set", pending="-", last_error="Add BOT_TOKEN in Vercel env vars",
                      refresh=refresh, now=now)
    me = tg("getMe")
    hook = tg("getWebhookInfo").get("result", {})
    ok = bool(me.get("ok"))
    hook_url = hook.get("url", "")
    return render(
        "status_serverless.html",
        status_class="ok" if ok and hook_url else "bad",
        status_text="Running" if ok and hook_url else ("Webhook not set" if ok else "Bot unreachable"),
        bot_name=f"@{me['result']['username']}" if ok else "not connected",
        webhook="Active" if hook_url else "Not set - open /api/setup",
        pending=hook.get("pending_update_count", 0),
        last_error=hook.get("last_error_message", "none"),
        refresh=refresh,
        now=now,
    )


class handler(BaseHTTPRequestHandler):  # Vercel looks for this name
    def _send(self, code: int, body: str, ctype: str = "application/json") -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _route(self) -> str:
        parsed = urlparse(self.path)
        route = (parse_qs(parsed.query).get("route") or [""])[0]
        if route:
            return route
        last = parsed.path.rstrip("/").rsplit("/", 1)[-1]
        return last if last in ("health", "status", "setup", "webhook") else "dashboard"

    def log_message(self, *args):  # keep Vercel logs quiet
        pass

    def do_GET(self):
        route = self._route()
        if route == "health":
            return self._send(200, json.dumps({"ok": True, "mode": "vercel-webhook"}))
        if route == "status":
            me = tg("getMe") if C.BOT_TOKEN else {}
            return self._send(200, json.dumps({"running": bool(me.get("ok")), "mode": "vercel-webhook"}))
        if route == "setup":
            if not C.BOT_TOKEN or not public_url():
                return self._send(400, json.dumps({"ok": False, "error": "BOT_TOKEN or public URL missing"}))
            res = tg("setWebhook", url=f"{public_url()}/api/webhook", secret_token=SECRET,
                     allowed_updates=["message"])
            return self._send(200, json.dumps({"ok": res.get("ok"), "description": res.get("description"),
                                               "webhook": f"{public_url()}/api/webhook"}))
        return self._send(200, dashboard_html(), "text/html")

    def do_POST(self):
        if self._route() != "webhook":
            return self._send(404, json.dumps({"ok": False}))
        given = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(given, SECRET):
            return self._send(403, json.dumps({"ok": False}))
        try:
            length = min(int(self.headers.get("Content-Length", 0)), 1_000_000)
            handle_update(json.loads(self.rfile.read(length) or b"{}"))
        except Exception as e:  # noqa: BLE001 - always 200 so Telegram doesn't retry forever
            print("webhook error:", type(e).__name__, e)
        return self._send(200, json.dumps({"ok": True}))
