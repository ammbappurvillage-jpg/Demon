"""Telegram message templates. Edit the text here without touching bot logic."""

START = (
    "👋 Send me a direct file link or an HLS (.m3u8) link.\n\n"
    "• Direct link → I download it and give you a download button\n"
    "• HLS link → I convert it to MP4\n\n"
    "Optional custom name: <link> my_video\n\n"
    "/status – bot status"
)

STATUS = (
    "🟢 Running\n"
    "⏱ Uptime: {uptime}\n"
    "✅ Done: {done}   ❌ Failed: {failed}   🔄 Active: {active}"
    "{dashboard}"
)
STATUS_DASHBOARD_LINE = "\n🌐 {url}"

NO_LINK = "Please send a valid http(s) link."
QUEUED = "⏳ Queued…"
START_HLS = "🔄 Starting HLS conversion…"
START_DIRECT = "⬇️ Starting download…"
DOWNLOADING = "⬇️ Downloading… {size}{pct}"
CONVERTING = "🔄 Converting HLS → MP4… {size} ({secs}s)"

DONE = "✅ Done!\n📄 {name}\n📦 {size}\n⏱ Link valid for {ttl} min"
DONE_BUTTON = "⬇️ Download"
FAILED = "❌ Failed: {reason}"

ERR_BAD_URL = "Invalid or blocked URL"
ERR_HTTP = "Server returned HTTP {code}"
ERR_TOO_LARGE = "File too large ({size} > {limit} MB limit)"
ERR_EXCEEDS = "File exceeds {limit} MB limit"
ERR_NO_FFMPEG = "ffmpeg is not installed on the server"
ERR_TIMEOUT = "Conversion timed out"
ERR_FFMPEG = "ffmpeg failed: {tail}"

# --- Vercel (serverless webhook) build ---------------------------------------
VERCEL_START = (
    "👋 Send me a direct file link and I'll give you a download button.\n\n"
    "Optional custom name: <link> my_video\n\n"
    "ℹ️ HLS (.m3u8) conversion needs the Render/Docker version of this bot.\n\n"
    "/status – bot status"
)
VERCEL_STATUS = "🟢 Running (serverless webhook){dashboard}"
VERCEL_LINK = "✅ Link ready{name}\n⬇️ Tap the button to download straight from the source."
VERCEL_HLS = (
    "⚠️ HLS (.m3u8) conversion needs ffmpeg, which Vercel doesn't provide.\n"
    "Use the Render/Docker version of this bot, or run:\n\n"
    'ffmpeg -i "{url}" -c copy output.mp4'
)
