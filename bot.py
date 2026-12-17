# Credit: @VJ_Bots
import asyncio
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:  # faster event loop; must be set before pyrogram is imported
    import uvloop
    asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
    asyncio.set_event_loop(asyncio.new_event_loop())
except ImportError:
    pass

from pyrogram import Client, types
from config import API_ID, API_HASH, BOT_TOKEN
from TechVJ.db import db


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


def start_health_server():
    """Web hosts (Render, Koyeb) set PORT and expect an HTTP reply on it."""
    port = os.environ.get("PORT")
    if port:
        server = ThreadingHTTPServer(("0.0.0.0", int(port)), Health)
        threading.Thread(target=server.serve_forever, daemon=True).start()


class Bot(Client):

    def __init__(self):
        super().__init__(
            "techvj login",
            api_id=API_ID,
            api_hash=API_HASH,
            bot_token=BOT_TOKEN,
            plugins=dict(root="TechVJ"),
            workers=50,
            max_concurrent_transmissions=8,  # default is 1: one transfer at a time
            sleep_threshold=5
        )

    async def start(self):
        await super().start()
        await db.setup()
        await self.set_bot_commands([
            types.BotCommand("start", "Start the bot"),
            types.BotCommand("batch", "Save many posts"),
            types.BotCommand("info", "My details"),
            types.BotCommand("help", "How to use"),
            types.BotCommand("cancel", "Cancel login or batch"),
        ])
        try:  # show the command list behind the menu button
            await self.set_chat_menu_button(menu_button=types.MenuButtonCommands())
        except Exception as e:
            print(f"Menu button not set: {e}")
        print('Bot Started Powered By @VJ_Bots')

if __name__ == "__main__":
    start_health_server()
    Bot().run()
