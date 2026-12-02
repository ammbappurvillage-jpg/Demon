"""Central configuration. Every value can be overridden with an environment
variable (Render dashboard -> Environment) or a local `.env` file."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    """Tiny .env loader (no extra dependency). Real env vars always win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _id_set(name: str) -> set[int]:
    raw = os.environ.get(name, "")
    return {int(x) for x in raw.replace(" ", "").split(",") if x.lstrip("-").isdigit()}


# --- Telegram ---------------------------------------------------------------
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ALLOWED_USERS = _id_set("ALLOWED_USERS")      # empty = everyone can use the bot
ADMIN_USERS = _id_set("ADMIN_USERS")          # reserved for future admin commands

# --- Web server / dashboard -------------------------------------------------
PORT = _int("PORT", 8080)                      # Render injects PORT automatically
BASE_URL = (os.environ.get("BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")
REFRESH_SECONDS = _int("REFRESH_SECONDS", 300)  # dashboard auto refresh (5 min)
KEEPALIVE_SECONDS = _int("KEEPALIVE_SECONDS", 600)

# --- Downloads --------------------------------------------------------------
DOWNLOAD_DIR = Path(os.environ.get("DOWNLOAD_DIR", "/tmp/downloads"))
MAX_CONCURRENT = max(1, _int("MAX_CONCURRENT", 2))
FILE_TTL_MIN = _int("FILE_TTL_MIN", 60)        # how long a download link stays valid
MAX_FILE_MB = _int("MAX_FILE_MB", 4096)        # 4 GB default, 0 = unlimited
JOB_TIMEOUT_MIN = _int("JOB_TIMEOUT_MIN", 180)
SEND_TO_TELEGRAM = _bool("SEND_TO_TELEGRAM", True)

# Telegram's normal bot API only accepts uploads up to ~50 MB.
TG_UPLOAD_LIMIT = 49 * 1024 * 1024
MAX_BYTES = MAX_FILE_MB * 1024 * 1024 if MAX_FILE_MB > 0 else 0

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
