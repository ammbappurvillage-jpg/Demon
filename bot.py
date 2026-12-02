"""
Telegram HLS / Direct Link Downloader Bot

- Send a direct file link or an HLS (.m3u8) link -> bot downloads / converts to MP4
- Replies with a Download button (hosted link) and optionally uploads to the chat
- Web dashboard at "/" (running state, live uptime) auto-refreshes every 5 minutes
- /health endpoint + self-ping to help keep Render awake
"""
import asyncio
import ipaddress
import logging
import re
import secrets
import shutil
import socket
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import aiohttp
from aiohttp import web
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

import config as C
import messages as M
from utils import fmt_size, fmt_uptime, safe_name
from webui import render_status

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
log = logging.getLogger("bot")

URL_RE = re.compile(r"https?://\S+")
START_TIME = time.time()
STATE = {"bot_username": None, "connected": False, "done": 0, "failed": 0, "active": 0}
FILES: dict[str, dict] = {}  # token -> {path, name, expires}
SEM = asyncio.Semaphore(C.MAX_CONCURRENT)
TASKS: set[asyncio.Task] = set()


# ----------------------------- Helpers --------------------------------------
async def is_safe_url(url: str) -> bool:
    """Block localhost / private network targets (basic SSRF protection)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM
        )
    except socket.gaierror:
        return False
    return all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


async def safe_edit(msg, text: str, **kw):
    try:
        await msg.edit_text(text, **kw)
    except Exception:  # noqa: BLE001  (e.g. "message is not modified")
        pass


def register_file(path: Path, name: str) -> str:
    token = secrets.token_urlsafe(16)
    FILES[token] = {"path": path, "name": name, "expires": time.time() + C.FILE_TTL_MIN * 60}
    return token


# ----------------------------- Download logic -------------------------------
async def download_direct(url: str, custom_name: str | None, workdir: Path, msg) -> tuple[Path, str]:
    timeout = aiohttp.ClientTimeout(total=C.JOB_TIMEOUT_MIN * 60, connect=30)
    async with aiohttp.ClientSession(timeout=timeout, headers={"User-Agent": C.USER_AGENT}) as sess:
        async with sess.get(url, allow_redirects=True) as r:
            if r.status >= 400:
                raise RuntimeError(M.ERR_HTTP.format(code=r.status))
            total = int(r.headers.get("Content-Length", 0) or 0)
            if C.MAX_BYTES and total and total > C.MAX_BYTES:
                raise RuntimeError(M.ERR_TOO_LARGE.format(size=fmt_size(total), limit=C.MAX_FILE_MB))
            cd = r.headers.get("Content-Disposition", "")
            m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', cd)
            raw = custom_name or (unquote(m.group(1)) if m else unquote(Path(urlparse(str(r.url)).path).name))
            name = safe_name(raw, "file")
            path = workdir / name
            got, last = 0, 0.0
            with open(path, "wb") as f:
                async for chunk in r.content.iter_chunked(256 * 1024):
                    got += len(chunk)
                    if C.MAX_BYTES and got > C.MAX_BYTES:
                        raise RuntimeError(M.ERR_EXCEEDS.format(limit=C.MAX_FILE_MB))
                    f.write(chunk)
                    if time.time() - last > 5:
                        last = time.time()
                        pct = f" ({got * 100 // total}%)" if total else ""
                        await safe_edit(msg, M.DOWNLOADING.format(size=fmt_size(got), pct=pct))
    return path, name


async def convert_hls(url: str, custom_name: str | None, workdir: Path, msg) -> tuple[Path, str]:
    if not shutil.which("ffmpeg"):
        raise RuntimeError(M.ERR_NO_FFMPEG)
    name = safe_name(custom_name or f"video_{int(time.time())}", "video")
    if not name.lower().endswith(".mp4"):
        name += ".mp4"
    out = workdir / name
    errlog = workdir / "ffmpeg.log"
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-protocol_whitelist", "file,http,https,tcp,tls,crypto",
        "-user_agent", C.USER_AGENT, "-i", url,
        "-c", "copy", "-movflags", "+faststart",
        *(["-fs", str(C.MAX_BYTES)] if C.MAX_BYTES else []),
        str(out),
    ]
    with open(errlog, "wb") as ef:
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL, stderr=ef)
        start = time.time()
        while True:
            try:
                await asyncio.wait_for(proc.wait(), 5)
                break
            except asyncio.TimeoutError:
                if time.time() - start > C.JOB_TIMEOUT_MIN * 60:
                    proc.kill()
                    await proc.wait()
                    raise RuntimeError(M.ERR_TIMEOUT)
                size = out.stat().st_size if out.exists() else 0
                await safe_edit(msg, M.CONVERTING.format(size=fmt_size(size), secs=int(time.time() - start)))
    if proc.returncode != 0 or not out.exists() or out.stat().st_size == 0:
        tail = errlog.read_text(errors="ignore")[-300:].strip() or "unknown error"
        raise RuntimeError(M.ERR_FFMPEG.format(tail=tail))
    return out, name


async def run_job(update: Update, url: str, custom_name: str | None):
    msg = await update.message.reply_text(M.QUEUED)
    STATE["active"] += 1
    workdir = None
    try:
        if not await is_safe_url(url):
            raise RuntimeError(M.ERR_BAD_URL)
        async with SEM:
            workdir = C.DOWNLOAD_DIR / secrets.token_hex(6)
            workdir.mkdir(parents=True, exist_ok=True)
            is_hls = ".m3u8" in url.lower()
            await safe_edit(msg, M.START_HLS if is_hls else M.START_DIRECT)
            path, name = await (convert_hls if is_hls else download_direct)(url, custom_name, workdir, msg)

        size = path.stat().st_size
        dl_token = register_file(path, name)
        markup = None
        if C.BASE_URL:
            markup = InlineKeyboardMarkup(
                [[InlineKeyboardButton(M.DONE_BUTTON, url=f"{C.BASE_URL}/d/{dl_token}")]]
            )
        await safe_edit(
            msg, M.DONE.format(name=name, size=fmt_size(size), ttl=C.FILE_TTL_MIN), reply_markup=markup
        )
        if C.SEND_TO_TELEGRAM and size <= C.TG_UPLOAD_LIMIT:
            with open(path, "rb") as f:
                await update.message.reply_document(f, filename=name, read_timeout=300, write_timeout=300)
        STATE["done"] += 1
    except Exception as e:  # noqa: BLE001
        log.warning("Job failed for %s: %s", url, e)
        STATE["failed"] += 1
        await safe_edit(msg, M.FAILED.format(reason=str(e)[:500]))
        if workdir:
            shutil.rmtree(workdir, ignore_errors=True)
    finally:
        STATE["active"] -= 1


# ----------------------------- Telegram handlers ----------------------------
def allowed(update: Update) -> bool:
    return not C.ALLOWED_USERS or bool(update.effective_user and update.effective_user.id in C.ALLOWED_USERS)


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if allowed(update):
        await update.message.reply_text(M.START)


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    dash = M.STATUS_DASHBOARD_LINE.format(url=C.BASE_URL) if C.BASE_URL else ""
    await update.message.reply_text(
        M.STATUS.format(
            uptime=fmt_uptime(time.time() - START_TIME),
            done=STATE["done"], failed=STATE["failed"], active=STATE["active"], dashboard=dash,
        )
    )


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update) or not update.message or not update.message.text:
        return
    text = update.message.text
    urls = URL_RE.findall(text)
    if not urls:
        await update.message.reply_text(M.NO_LINK)
        return
    custom = None
    if len(urls) == 1:
        custom = text.replace(urls[0], "").strip() or None
    for u in urls[:3]:
        t = asyncio.create_task(run_job(update, u, custom))
        TASKS.add(t)
        t.add_done_callback(TASKS.discard)


# ----------------------------- Web server -----------------------------------
async def dashboard(request: web.Request):
    html = render_status(STATE, START_TIME, len(FILES))
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})


async def api_status(request: web.Request):
    return web.json_response({
        "running": STATE["connected"],
        "bot": STATE["bot_username"],
        "uptime_seconds": int(time.time() - START_TIME),
        "done": STATE["done"], "failed": STATE["failed"], "active": STATE["active"],
        "hosted_files": len(FILES),
    })


async def health(request: web.Request):
    return web.json_response({"ok": True, "uptime": int(time.time() - START_TIME), "connected": STATE["connected"]})


async def serve_file(request: web.Request):
    info = FILES.get(request.match_info["token"])
    if not info or info["expires"] < time.time() or not info["path"].exists():
        raise web.HTTPNotFound(text="Link expired or not found")
    return web.FileResponse(
        info["path"], headers={"Content-Disposition": f'attachment; filename="{info["name"]}"'}
    )


# ----------------------------- Background loops -----------------------------
async def cleanup_loop():
    while True:
        await asyncio.sleep(60)
        now = time.time()
        for token in [t for t, i in FILES.items() if i["expires"] < now]:
            info = FILES.pop(token)
            shutil.rmtree(info["path"].parent, ignore_errors=True)


async def keepalive_loop():
    """Ping our own public URL so Render's free tier is less likely to spin down."""
    if not C.BASE_URL:
        return
    async with aiohttp.ClientSession() as s:
        while True:
            await asyncio.sleep(C.KEEPALIVE_SECONDS)
            try:
                await s.get(f"{C.BASE_URL}/health", timeout=aiohttp.ClientTimeout(total=20))
            except Exception as e:  # noqa: BLE001
                log.warning("Keepalive ping failed: %s", e)


# ----------------------------- Main -----------------------------------------
async def main():
    if not C.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN environment variable is required")
    C.DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    web_app = web.Application()
    web_app.add_routes([
        web.get("/", dashboard),
        web.get("/health", health),
        web.get("/api/status", api_status),
        web.get("/d/{token}", serve_file),
    ])
    runner = web.AppRunner(web_app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", C.PORT).start()
    log.info("Dashboard listening on port %s", C.PORT)

    app = Application.builder().token(C.BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    bg = [asyncio.create_task(cleanup_loop()), asyncio.create_task(keepalive_loop())]
    await app.initialize()
    try:
        me = await app.bot.get_me()
        STATE.update(bot_username=me.username, connected=True)
        await app.start()
        await app.updater.start_polling(drop_pending_updates=True)
        log.info("Bot @%s connected", me.username)
        await asyncio.Event().wait()
    finally:
        STATE["connected"] = False
        for t in bg:
            t.cancel()
        if app.updater and app.updater.running:
            await app.updater.stop()
        if app.running:
            await app.stop()
        await app.shutdown()
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
