<p align="center">
  <img src="https://i.ibb.co/dJ0gpJf1/photo-2025-06-16-12-07-05-7516517596376596504.jpg" alt="VJ Save Restricted Bot Logo" width="160">
</p>
<h1 align="center">VJ Save Restricted Bot</h1>
<p align="center">
  Send a Telegram post link and the bot saves it for you.<br>
  Python 3.12 · Kurigram · MongoDB
</p>

<p align="center">
  <a href="https://youtu.be/BFEvSX5vIMg">Video tutorial</a> ·
  <a href="https://t.me/VJ_Bots">Updates</a>
</p>

---

## Features

- Save one post, a range of posts, or a whole batch with `/batch`
- Public chats, private chats (after login), forum topics and bot chats
- Send saved posts to your own channel, group or topic
- Filters, caption rules, file renaming, buttons, thumbnails and more in ⚙️ settings
- Live progress with cancel button
- Admin `/broadcast`
- Runs on a VPS, Docker, Render, Koyeb, Heroku or any host that runs Python

## Quick start

1. Get `API_ID` and `API_HASH` from [my.telegram.org](https://my.telegram.org).
2. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token.
3. Create a free [MongoDB Atlas](https://mongodb.com) database and copy its connection string.
4. Set the variables below, then deploy with one of the methods in [Deploy](#deploy).

## Configuration

Set values as environment variables, in a `.env` file (copy `.env.sample`), or directly in `config.py`. Environment variables win. Never push real tokens to a public repo.

| Variable | Required | Meaning |
|---|---|---|
| `API_ID`, `API_HASH` | yes | From [my.telegram.org](https://my.telegram.org) |
| `BOT_TOKEN` | yes | From [@BotFather](https://t.me/BotFather) |
| `DB_URI` | yes | MongoDB connection string |
| `ADMINS` | no | Your Telegram ID, for `/broadcast` |
| `START_PIC` | no | Image URL shown on `/start` |
| `WAITING_TIME` | no | Seconds between posts (default `3`). Raise it to lower flood and ban risk |
| `MAX_BATCH` | no | Most posts in one batch (default `1000`) |
| `PORT` | no | Set by web hosts. The bot then answers health checks on it |

## Deploy

> Run only one copy of the bot per token.

### VPS without Docker

```bash
git clone -b TechVJ https://github.com/VJBots/VJ-Save-Restricted-Content savebot && cd savebot
python3 -m venv venv && venv/bin/pip install -r requirements.txt
cp .env.sample .env && nano .env
venv/bin/python bot.py
```

To keep it running, use `tmux`, `screen` or a systemd service.

### Docker / Docker Compose (VPS)

```bash
git clone -b TechVJ https://github.com/VJBots/VJ-Save-Restricted-Content savebot && cd savebot
cp .env.sample .env && nano .env
docker compose up -d --build
docker compose logs -f
```

### Render

1. Fork `https://github.com/VJBots/VJ-Save-Restricted-Content` (branch `TechVJ`).
2. In Render choose **New → Blueprint**, select your fork and the `TechVJ` branch. `render.yaml` sets everything up.
3. Fill in `API_ID`, `API_HASH`, `BOT_TOKEN`, `DB_URI` and `ADMINS`.

Free web services sleep without traffic. Ping the service URL every few minutes with a free uptime monitor to keep the bot awake.

### Koyeb

1. **Create Service → GitHub**, pick your fork and the `TechVJ` branch.
2. Builder: **Dockerfile**. Service type: **Web Service**, port `8000`.
3. Add the environment variables, add `PORT=8000`, and set the health check to HTTP `/` on port `8000`.

A **Worker** service also works and needs no `PORT`.

### Heroku

1. Create an app and connect your fork on the `TechVJ` branch, or push with the Heroku CLI.
2. Add the variables under **Settings → Config Vars** (`app.json` lists them).
3. Deploy, then under **Resources** turn off `web` if shown and turn on the `worker` dyno.

### Other hosts (Railway, Fly.io, Northflank, ...)

Use the `TechVJ` branch with the `Dockerfile`, or run `python3 bot.py` with the Python buildpack. Add the environment variables and start the process as a worker.

## Commands

| Command | Use |
|---|---|
| `/start`, `/help` | Start and guide. Settings open from the ⚙️ button on `/start` |
| `/batch` | Save many posts step by step |
| `/info` | Your details |
| `/cancel` | Stop the current task |
| `/broadcast` | Reply to a message to send it to all users (admin) |

## Links

| Type | Example |
|---|---|
| Public | `https://t.me/name/101` |
| Private (login needed) | `https://t.me/c/123456/101` |
| Topic | `https://t.me/c/123456/5/101` |
| Bot chat | `https://t.me/b/botusername/4321` |
| Range | `https://t.me/name/101-120` |

## Project layout

```
bot.py              starts the bot and the health server
config.py           reads the variables
TechVJ/db.py        MongoDB access
TechVJ/plugins.py   all bot logic and handlers
```

## Troubleshooting

- **"Fill these in config.py or the environment"**: a required variable is missing.
- **Bot does not answer**: check that only one copy runs with this token.
- **FloodWait errors**: raise `WAITING_TIME`.
- **Private chat not found**: log in from ⚙️ settings and join the chat with that account.

## Credits

**Made by [Tech VJ](https://github.com/VJBots).**
