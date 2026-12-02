# Telegram HLS / Direct Link Downloader Bot

Send the bot a direct file link or an HLS (`.m3u8`) link and get a **Download button**. Two deploy targets are included:

| | Render (Docker) – **full bot** | Vercel (serverless) – **lite** |
|---|---|---|
| Downloads files to the server | ✅ | ❌ (button points to the source link) |
| HLS → MP4 conversion (ffmpeg) | ✅ | ❌ |
| Files up to 4 GB / unlimited | ✅ (needs disk) | ❌ |
| Runs non-stop | ✅ (paid plan) | webhook, always reachable |
| Status dashboard, 5 min auto refresh | ✅ | ✅ |

## Project layout

```
bot.py                      Full bot + web server (Render / Docker)
api/index.py                Vercel entrypoint: dashboard + Telegram webhook
vercel.json                 Vercel routes and function settings
config.py                   All settings (env vars / .env)
messages.py                 Telegram message templates
webui.py, utils.py          Template renderer and helpers
templates/status.html       Dashboard for the full bot
templates/status_serverless.html   Dashboard for the Vercel build
requirements-bot.txt        Python dependencies for the full bot
Dockerfile, render.yaml     Render deploy files
.vercelignore               Keeps bot-only files out of Vercel
.env.example                Example local configuration
```

## Deploy on Render (full bot)

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token.
2. Push this folder to a GitHub repository.
3. On Render choose **New → Blueprint**, select the repo (it reads `render.yaml`).
4. Enter `BOT_TOKEN` when prompted and deploy.
5. Open your Render URL for the dashboard; `/health` is the health check, `/api/status` returns JSON.

## Deploy on Vercel (lite, webhook mode)

1. Import the same GitHub repo in Vercel (framework preset: **Other**). No build command needed; there are no dependencies to install.
2. Add environment variable `BOT_TOKEN` (optionally `ALLOWED_USERS`), then deploy.
3. Open `https://<your-project>.vercel.app/api/setup` **once** to register the Telegram webhook.
4. Open the main URL: the dashboard should show **Running**.

Vercel cannot run long jobs, so here the bot replies instantly with a Download button that points to the original link. For `.m3u8` links it tells the user to use the Render build.
If you use a custom domain, set `BASE_URL` to it before opening `/api/setup`.

## Usage

```
https://example.com/file.zip my_custom_name
https://example.com/video/master.m3u8      (Render build converts to MP4)
```

Commands: `/start`, `/help`, `/status`

## Configuration

| Variable | Default | Description |
|---|---|---|
| `BOT_TOKEN` | – | Telegram bot token (**required**) |
| `BASE_URL` | `RENDER_EXTERNAL_URL` | Public URL (Download buttons on Render; webhook URL on Vercel) |
| `ALLOWED_USERS` | empty (everyone) | Comma-separated Telegram user IDs |
| `MAX_FILE_MB` | 4096 | Max file size in MB; `0` = unlimited (Render) |
| `FILE_TTL_MIN` | 60 | Minutes a download link stays valid (Render) |
| `JOB_TIMEOUT_MIN` | 180 | Per-job timeout (Render) |
| `MAX_CONCURRENT` | 2 | Simultaneous jobs (Render) |
| `SEND_TO_TELEGRAM` | true | Also upload to chat if ≤ 49 MB (Render) |
| `REFRESH_SECONDS` | 300 | Dashboard auto-refresh |
| `KEEPALIVE_SECONDS` | 600 | Self-ping interval (Render) |

Edit `messages.py` to change bot replies and the files in `templates/` to restyle the dashboards.

## Run locally (full bot)

```bash
pip install -r requirements-bot.txt   # ffmpeg must be installed
cp .env.example .env                  # put your BOT_TOKEN in it
python bot.py                         # dashboard: http://localhost:8080
```

## Notes

- Telegram's standard bot API only accepts uploads up to ~50 MB, so larger files are delivered through the Download button.
- Render's free tier sleeps after ~15 min without traffic and has small, temporary disk. For true 24/7 and multi-GB files use a paid instance with a disk, or add an external pinger (e.g. UptimeRobot) on `/health`.
- Don't run both builds with the same bot token at once: Telegram allows either polling (Render) or a webhook (Vercel), not both.
- Set `ALLOWED_USERS` so strangers can't use your bot.
- Only download content you have the right to download.
