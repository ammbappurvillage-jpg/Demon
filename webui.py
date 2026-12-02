"""HTML template rendering for the dashboard (stdlib only)."""
import re
import time
from html import escape

import config as C
from utils import fmt_uptime

TEMPLATE_DIR = C.BASE_DIR / "templates"
_cache: dict[str, str] = {}
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def render(name: str, **values) -> str:
    """Replace {{key}} placeholders in templates/<name> with escaped values."""
    if name not in _cache:
        _cache[name] = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    return _PLACEHOLDER.sub(lambda m: escape(str(values.get(m.group(1), ""))), _cache[name])


def render_status(state: dict, start_time: float, hosted_files: int) -> str:
    fmt = "%Y-%m-%d %H:%M:%S UTC"
    ok = state["connected"]
    return render(
        "status.html",
        status_class="ok" if ok else "bad",
        status_text="Running" if ok else "Connecting…",
        bot_name=f"@{state['bot_username']}" if ok else "not connected",
        uptime=fmt_uptime(time.time() - start_time),
        start_epoch=int(start_time),
        started=time.strftime(fmt, time.gmtime(start_time)),
        done=state["done"],
        failed=state["failed"],
        active=state["active"],
        files=hosted_files,
        max_file="Unlimited" if not C.MAX_FILE_MB else f"{C.MAX_FILE_MB} MB",
        ttl=C.FILE_TTL_MIN,
        refresh=C.REFRESH_SECONDS,
        now=time.strftime(fmt, time.gmtime()),
    )
