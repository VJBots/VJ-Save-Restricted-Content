# Credit: @VJ_Bots
# All bot logic in one file. Pyrogram loads it as a plugin.

import asyncio
import inspect
import os
import re
import shutil
import time
from collections import Counter
from html import escape

from pyrogram import Client, filters, raw, types
from pyrogram.enums import ButtonStyle, ParseMode
from pyrogram.errors import (
    ChannelInvalid,
    FloodWait,
    InputUserDeactivated,
    InviteHashExpired,
    InviteRequestSent,
    PasswordHashInvalid,
    PeerIdInvalid,
    PhoneCodeExpired,
    PhoneCodeInvalid,
    PhoneNumberInvalid,
    SessionPasswordNeeded,
    Unauthorized,
    UserAlreadyParticipant,
    UserIsBlocked
)
from pyrogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    MessageOriginChannel,
    ReplyParameters,
    User
)

from config import ADMINS, API_HASH, API_ID, MAX_BATCH, START_PIC, WAITING_TIME
from TechVJ.db import db


# ======================================================================
# compat
# ======================================================================

# Calls Kurigram methods with only the arguments the installed release accepts.


async def call(method, *args, **kwargs):
    params = inspect.signature(method).parameters
    any_kwargs = any(p.kind == p.VAR_KEYWORD for p in params.values())
    topic = kwargs.pop("message_thread_id", None)
    if topic:
        if "message_thread_id" in params or any_kwargs:
            kwargs["message_thread_id"] = topic
        elif "topic_id" in params:
            kwargs["topic_id"] = topic
        else:  # replying to the topic's first message posts inside the topic
            kwargs["reply_parameters"] = ReplyParameters(message_id=topic)
    if "thumb" in kwargs and "thumb" not in params and "thumbnail" in params:
        kwargs["thumbnail"] = kwargs.pop("thumb")
    if not any_kwargs:
        kwargs = {k: v for k, v in kwargs.items() if k in params}
    return await method(*args, **{k: v for k, v in kwargs.items() if v is not None})


# ======================================================================
# errors
# ======================================================================

# Telegram errors in simple words.

FRIENDLY = {
    "ChatAdminRequired": "Admin is missing. Make me an admin with permission to post.",
    "ChatWriteForbidden": "I can't write in that chat. Check the admin rights.",
    "UserBannedInChannel": "The sender is banned or limited in that chat.",
    "ChannelPrivate": "That chat is private and I have no access. Join it or add me again.",
    "ChannelInvalid": "Chat not found. Join it with your account first.",
    "PeerIdInvalid": "Chat not found. Join it first, or add the channel again.",
    "UserNotParticipant": "You are not a member of that chat.",
    "TopicDeleted": "That topic was deleted. Set your channel again.",
    "TopicClosed": "That topic is closed. Open it or pick another.",
    "UsernameNotOccupied": "No chat has this username.",
    "UsernameInvalid": "That username is not valid.",
    "MessageIdInvalid": "That post does not exist.",
    "MediaCaptionTooLong": "The caption is too long. Make it shorter.",
    "ButtonUrlInvalid": "One of your button links is not valid.",
    "ChatSendMediaForbidden": "Sending media is not allowed in that chat.",
    "ChatSendPollForbidden": "Polls are not allowed in that chat.",
    "PollAnswersInvalid": "This poll could not be copied.",
}
# The rest of a batch would fail too
FATAL = {"ChatAdminRequired", "ChatWriteForbidden", "UserBannedInChannel", "TopicDeleted", "TopicClosed",
         "UsernameNotOccupied", "UsernameInvalid", "ButtonUrlInvalid"}


def friendly(error):
    return FRIENDLY.get(type(error).__name__) or f"{type(error).__name__}: {str(error)[:200]}"


# ======================================================================
# links
# ======================================================================

# Telegram post link parsing (no Telegram calls).


LINK_RE = re.compile(
    r"(?:https?://)?(?:t|telegram)\.me/(?P<kind>c/|b/)?(?P<chat>\w+)(?:/(?P<topic>\d+)(?=/\d))?"
    r"/(?P<start>\d+)(?:\?[^\s\-]*)?(?:\s*-\s*(?P<end>\d+))?"
)
INVITE_RE = re.compile(r"(?:t|telegram)\.me/(?:\+|joinchat/)[\w\-]+")


def parse_link(text):
    """Return a job dict {kind, chat, first, last, topic} or None."""
    match = LINK_RE.search(text or "")
    if not match:
        return None
    kind = (match["kind"] or "").rstrip("/")
    chat = match["chat"]
    if kind == "c":
        if not chat.isdigit():
            return None
        chat = int(f"-100{chat}")
    first = int(match["start"])
    last = max(first, int(match["end"] or first))
    topic = int(match["topic"]) if match["topic"] else None
    return {"kind": {"c": "private", "b": "bot"}.get(kind, "public"),
            "chat": chat, "first": first, "last": last, "topic": topic}


# ======================================================================
# strings
# ======================================================================

# Credit: @VJ_Bots
HELP_TXT = """<b>1. One post</b>
Send its link: <code>https://t.me/xxxx/101</code>
Or forward a channel post to me.

<b>2. Many posts</b>
Send /batch and follow the two steps,
or send <code>https://t.me/xxxx/101-120</code>

<b>3. Private chats</b>
Login first. Send the invite link if you have not joined.

<b>4. Forum topics</b>
Topic links work: <code>https://t.me/c/xxxx/5/101</code>

<b>5. Your channel</b>
/start → ⚙️ settings → my channel. Make me admin there.

<b>6. Bot chats</b>
<code>https://t.me/b/botusername/4321</code>

<b>7. Big files</b>
Over 2 GB needs Telegram Premium on your account."""


# ======================================================================
# ui
# ======================================================================

# Credit: @VJ_Bots
# Design helpers: small caps, cards, buttons.


HTML = ParseMode.HTML
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
STYLES = {"primary": ButtonStyle.PRIMARY, "success": ButtonStyle.SUCCESS, "danger": ButtonStyle.DANGER}
BLUE, GREEN, RED = "primary", "success", "danger"
_SMALL = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ")


def sc(text):
    """Small caps. Never use it on names or text that a user typed."""
    return text.lower().translate(_SMALL)


def button(label, data=None, style=BLUE, url=None):
    kwargs = {"url": url} if url else {"callback_data": data}
    if style in STYLES:
        kwargs["style"] = STYLES[style]
    return InlineKeyboardButton(sc(label), **kwargs)


def kb(*rows):
    return InlineKeyboardMarkup([list(row) for row in rows if row])


def user_keyboard(rows):
    """Keyboard made by the user: their text stays exactly as typed."""
    if not rows:
        return None
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(b["t"], url=b["u"], **({"style": STYLES[b["s"]]} if b["s"] in STYLES else {}))
        for b in row] for row in rows])


def card(icon, title, body="", tip=""):
    text = f"{icon} <b>{sc(title)}</b>\n━━━━━━━━━━━━━━"
    if body:
        text += f"\n<blockquote>{body}</blockquote>"
    if tip:
        text += f"\n💡 <i>{tip}</i>"
    return text


def row(label, value):
    """One detail line. The value is shown as it is."""
    return f"▸ <b>{sc(label)}:</b> {escape(str(value))}"


def reply_to(message_id):
    return ReplyParameters(message_id=message_id) if message_id else None


async def say(bot, chat_id, icon, title, body="", tip="", markup=None, reply_id=None):
    return await bot.send_message(
        chat_id, card(icon, title, body, tip), parse_mode=HTML, reply_markup=markup,
        reply_parameters=reply_to(reply_id), link_preview_options=NO_PREVIEW
    )


async def edit(message, icon, title, body="", tip="", markup=None):
    try:
        await message.edit_text(
            card(icon, title, body, tip), parse_mode=HTML,
            reply_markup=markup, link_preview_options=NO_PREVIEW
        )
    except Exception as e:
        if type(e).__name__ != "MessageNotModified":
            raise


def human_size(size):
    size = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
        size /= 1024


def human_time(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m {seconds}s"


def bar(done, total):
    filled = int(12 * done / total) if total else 0
    return "▰" * filled + "▱" * (12 - filled) + f" {100 * done / total if total else 0:.0f}%"


# ======================================================================
# prefs
# ======================================================================

# User settings: defaults, filters, caption and file name rules (no Telegram calls).


TYPES = {
    "text": "📄 Text", "photo": "🖼 Photo", "video": "🎬 Video", "document": "📁 Document",
    "audio": "🎵 Audio", "voice": "🎙 Voice", "video_note": "⭕ Video note", "animation": "🎞 GIF",
    "sticker": "🌟 Sticker", "contact": "👤 Contact", "location": "📍 Location", "venue": "🏛 Venue",
    "poll": "📊 Poll", "dice": "🎲 Dice",
}

OPTIONS = {
    "album": ("🗂 Keep albums", "Send grouped photos and videos together."),
    "protect": ("🔒 Protect content", "Stop others from forwarding what I send."),
    "silent": ("🔕 Silent send", "Send without a notification sound."),
    "preview": ("🔗 Link preview", "Show previews for links in text."),
    "as_file": ("📎 Send as file", "Send photos and videos as files."),
}

DELAYS = (0, 5, 10, 20, 30, 60)


def default_prefs():
    return {
        "dest": None, "filters": {}, "caption_mode": "original", "caption": "", "buttons": [],
        "thumb": None, "rename": "", "replace": [], "include": [], "exclude": [],
        "block_ext": [], "max_mb": 0, "delay": 0,
        "album": True, "protect": False, "silent": False, "preview": True, "as_file": False,
    }


def merge_prefs(saved):
    result = default_prefs()
    result.update(saved or {})
    return result


def allowed(s, kind):
    return s["filters"].get(kind, True)


def skip_reason(s, kind, text="", filename="", size=0):
    """Why a post should be skipped, or None."""
    if not allowed(s, kind):
        return f"{kind} filter is off"
    haystack = f"{text} {filename}".lower()
    if s["include"] and not any(word.lower() in haystack for word in s["include"]):
        return "keyword not found"
    if any(word.lower() in haystack for word in s["exclude"]):
        return "blocked keyword"
    if filename and os.path.splitext(filename)[1].lower().lstrip(".") in s["block_ext"]:
        return "blocked file type"
    if s["max_mb"] and size > s["max_mb"] * 1024 * 1024:
        return "file too big"
    return None


def replace_words(s, html):
    """Replace words in visible text only, leaving HTML tags alone."""
    if not s["replace"]:
        return html
    parts = re.split(r"(<[^>]+>)", html)
    for i in range(0, len(parts), 2):
        for old, new in s["replace"]:
            parts[i] = parts[i].replace(escape(old, quote=False), escape(new, quote=False))
    return "".join(parts)


def build_caption(s, original_html, filename="", size="", msg_id=0):
    if s["caption_mode"] == "remove":
        return ""
    original = replace_words(s, original_html or "")
    if s["caption_mode"] != "custom":
        return original
    values = {"{caption}": original, "{filename}": escape(filename),
              "{size}": size, "{id}": str(msg_id)}
    return re.sub(r"\{(caption|filename|size|id)\}", lambda m: values[m[0]], s["caption"]).strip()


def new_name(s, filename, msg_id):
    if not s["rename"] or not filename:
        return filename
    stem, ext = os.path.splitext(filename)
    name = s["rename"].replace("{name}", stem).replace("{id}", str(msg_id))
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip(" .") or stem
    return name[:150] + ext


# ======================================================================
# flow
# ======================================================================

# Step by step input state, one active flow per user.

FLOWS = {}  # user_id -> {"step": str, "data": dict}


def flow_start(user_id, step, **data):
    FLOWS[user_id] = {"step": step, "data": data}


def flow_get(user_id):
    return FLOWS.get(user_id)


def flow_clear(user_id):
    return FLOWS.pop(user_id, None) is not None


# ======================================================================
# destination
# ======================================================================

# Adding and checking the user's channel, group or forum topic.


class DestError(Exception):
    pass


async def check_chat(bot, chat_id, user_id):
    """Return the chat if both the bot and the user can manage it."""
    try:
        chat = await bot.get_chat(chat_id)
        kind = chat.type.name
        if kind not in ("CHANNEL", "SUPERGROUP", "GROUP", "FORUM"):
            raise DestError("Only a channel or group can be added.")
        mine = await bot.get_chat_member(chat.id, "me")
        if mine.status.name not in ("ADMINISTRATOR", "OWNER"):
            raise DestError("Admin is missing. Make me an admin there, then try again.")
        rights = getattr(mine, "privileges", None)
        if kind == "CHANNEL" and rights and not rights.can_post_messages:
            raise DestError("Turn on the <b>Post Messages</b> admin right for me.")
        user = await bot.get_chat_member(chat.id, user_id)
        if user.status.name not in ("ADMINISTRATOR", "OWNER"):
            raise DestError("You must be an admin of that chat.")
    except DestError:
        raise
    except Exception:
        raise DestError("I can't open that chat. Add me as admin first, then send the ID or forward a post.")
    return chat


def parse_target(message):
    """Return (chat_id_or_username, topic) from a forward, ID, username or link."""
    origin = getattr(message, "forward_origin", None)
    chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
    if chat:
        return chat.id, None
    text = (message.text or "").strip()
    link = re.search(r"(?:t|telegram)\.me/(c/)?(\w+)(?:/(\d+))?", text)
    if link:
        private, name, topic = link.groups()
        if private and not name.isdigit():
            return None, None
        return (int(f"-100{name}") if private else name), int(topic) if topic else None
    parts = text.split()
    if parts and re.fullmatch(r"-100\d+|@\w{4,}", parts[0]):
        chat_id = int(parts[0]) if parts[0].startswith("-") else parts[0]
        topic = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
        return chat_id, topic
    return None, None


async def save_chat(bot, user_id, chat_id, topic):
    chat = await check_chat(bot, chat_id, user_id)
    if not getattr(chat, "is_forum", False) and chat.type.name != "FORUM":
        topic = None
    dest = {"id": chat.id, "title": chat.title, "topic": topic}
    await db.set_field(user_id, "settings.dest", dest)
    body = row("name", chat.title) + "\n" + row("id", chat.id)
    if topic:
        body += "\n" + row("topic id", topic)
    return body


# ======================================================================
# login
# ======================================================================

# Credit: @VJ_Bots
# In-chat login (phone -> OTP -> 2FA).
# Users are never asked for an API ID/HASH: the bot's own pair is used.


def cancel_kb():
    return kb([button("✖️ cancel", "cfg:abort", RED)])


LOGIN_TIMEOUT = 600  # seconds allowed for each step

# user_id -> {"step", "client", "phone", "hash", "time", "lock"}
LOGINS = {}


def user_client(name, session=None):
    return Client(
        name, api_id=API_ID, api_hash=API_HASH,
        session_string=session, in_memory=True, no_updates=True
    )


async def safe_disconnect(client):
    if client is None:
        return
    try:
        await client.disconnect()
    except Exception:
        pass


async def end_login(user_id):
    state = LOGINS.pop(user_id, None)
    if state:
        await safe_disconnect(state["client"])
    return state is not None


async def expire_login(user_id, state):
    while LOGINS.get(user_id) is state:
        left = state["time"] + LOGIN_TIMEOUT - time.monotonic()
        if left <= 0 and not state["lock"].locked():
            await end_login(user_id)
            return
        await asyncio.sleep(max(left, 5))


async def begin_login(bot, user_id):
    if await db.get_session(user_id):
        return await say(bot, user_id, "✅", "already logged in")
    await end_login(user_id)
    state = {"step": "phone", "client": None, "phone": None, "hash": None,
             "time": time.monotonic(), "lock": asyncio.Lock()}
    LOGINS[user_id] = state
    asyncio.create_task(expire_login(user_id, state))
    await say(bot, user_id, "📱", "step 1 of 3 · phone number",
                 "Send your number with country code.\nExample: <code>+919876543210</code>",
                 markup=cancel_kb())


async def finish_login(bot, user_id, state):
    session = await state["client"].export_session_string()
    # Cancelled while we were signing in: don't save anything
    if LOGINS.get(user_id) is not state:
        return
    me = await state["client"].get_me()
    await db.set_session(user_id, session)
    await db.set_field(user_id, "premium", bool(me.is_premium))
    await end_login(user_id)
    premium = "Yes, files up to 4 GB work" if me.is_premium else "No, files up to 2 GB"
    await say(bot, user_id, "✅", "login successful",
                 row("premium", premium), tip="Now send me a post link.")


async def login_step(bot, user_id, state, text):
    async def say(msg):
        await say(bot, user_id, "🔐", "login", msg, markup=cancel_kb())

    async def fail(msg):
        await end_login(user_id)
        await say(bot, user_id, "⚠️", "login failed", msg, tip="Open /start → ⚙️ settings to try again.")

    try:
        if state["step"] == "phone":
            phone = "+" + "".join(c for c in text if c.isdigit())
            client = user_client(f"login_{user_id}")
            state["client"] = client
            await client.connect()
            code = await client.send_code(phone)
            state.update(step="code", phone=phone, hash=code.phone_code_hash)
            await say("OTP sent to your Telegram account.\n\n"
                      "Send it with spaces: if the OTP is <code>12345</code>, send <code>1 2 3 4 5</code>.")

        elif state["step"] == "code":
            code = "".join(c for c in text if c.isdigit())
            try:
                result = await state["client"].sign_in(state["phone"], state["hash"], code)
            except PhoneCodeInvalid:
                return await say("Wrong OTP. Send it again.")
            except SessionPasswordNeeded:
                state["step"] = "password"
                return await say("Two-step verification is on. Send your password.")
            if not isinstance(result, User):
                return await fail("No Telegram account exists for this number.")
            await finish_login(bot, user_id, state)

        else:
            try:
                await state["client"].check_password(password=text)
            except PasswordHashInvalid:
                return await say("Wrong password. Send it again.")
            await finish_login(bot, user_id, state)

    except PhoneNumberInvalid:
        await fail("Invalid phone number.")
    except PhoneCodeExpired:
        await fail("OTP expired.")
    except FloodWait as e:
        await fail(f"Telegram asks to wait {e.value} seconds.")
    except Exception as e:
        await fail(f"Login error: {escape(str(e))}")


async def logout(user_id):
    session = await db.get_session(user_id)
    if not session:
        return
    client = user_client(f"logout_{user_id}", session)
    try:
        await client.connect()
        # Also ends the session on Telegram's side
        await client.invoke(raw.functions.auth.LogOut())
    except Exception:
        pass
    finally:
        await safe_disconnect(client)
        await db.set_session(user_id, None)


# ======================================================================
# sender
# ======================================================================

# Sends one post (or one album) to the destination, for every message type.


LIMIT_2GB = 2000 * 1024 * 1024
FILE_TYPES = ("photo", "video", "document", "audio", "voice", "video_note", "animation", "sticker")
KINDS = FILE_TYPES + ("contact", "venue", "location", "poll", "dice")
ALBUM = {"photo": "InputMediaPhoto", "video": "InputMediaVideo",
         "document": "InputMediaDocument", "audio": "InputMediaAudio"}


class Skip(Exception):
    """Post left out on purpose or impossible to send."""


class NeedLogin(Exception):
    pass


def kind_of(msg):
    # venue is checked before location, animation before document
    for kind in ("animation",) + KINDS:
        if getattr(msg, kind, None):
            return kind
    return "text" if msg.text else None


def file_name(msg, kind):
    name = getattr(getattr(msg, kind, None), "file_name", None)
    if name:
        return os.path.basename(name)
    ext = {"photo": ".jpg", "video": ".mp4", "animation": ".mp4", "video_note": ".mp4",
           "voice": ".ogg", "audio": ".mp3", "sticker": ".webp", "document": ".bin"}.get(kind)
    return f"{kind}_{msg.id}{ext}" if ext else ""


def html_of(value):
    return value.html if value else ""


async def learn_chat(client, chat):
    """A fresh session must see a chat in its dialogs once; stop as soon as it does."""
    async for dialog in client.get_dialogs():
        if dialog.chat.id == chat:
            break


async def fetch(client, chat, msg_id):
    try:
        return await client.get_messages(chat, msg_id)
    except (PeerIdInvalid, ChannelInvalid, KeyError, ValueError):
        await learn_chat(client, chat)
        return await client.get_messages(chat, msg_id)


def check(job, msg, kind):
    media = getattr(msg, kind, None) if kind != "text" else None
    reason = skip_reason(
        job.s, kind, str(msg.text or msg.caption or ""),
        file_name(msg, kind) if kind in FILE_TYPES else "", getattr(media, "file_size", 0) or 0)
    if reason:
        raise Skip(reason)


def common(job):
    return {"message_thread_id": job.topic, "protect_content": job.s["protect"],
            "disable_notification": job.s["silent"]}


def caption_for(job, msg, kind):
    size = getattr(getattr(msg, kind, None), "file_size", 0)
    return build_caption(job.s, html_of(msg.caption), new_name(job.s, file_name(msg, kind), msg.id),
                               human_size(size), msg.id)


async def send_plain(job, msg, kind):
    """Posts without a file."""
    bot, chat = job.bot, job.chat_to
    kwargs = dict(common(job), reply_markup=user_keyboard(job.s["buttons"]))
    if kind == "text":
        preview = getattr(msg, "link_preview_options", None) if job.s["preview"] else NO_PREVIEW
        await call(bot.send_message, chat, replace_words(job.s, msg.text.html),
                   parse_mode=HTML, link_preview_options=preview, **kwargs)
    elif kind == "contact":
        c = msg.contact
        await call(bot.send_contact, chat, c.phone_number, c.first_name, last_name=c.last_name, **kwargs)
    elif kind == "location":
        await call(bot.send_location, chat, msg.location.latitude, msg.location.longitude, **kwargs)
    elif kind == "venue":
        v = msg.venue
        await call(bot.send_venue, chat, v.location.latitude, v.location.longitude, v.title, v.address, **kwargs)
    elif kind == "dice":
        await call(bot.send_dice, chat, emoji=msg.dice.emoji, **kwargs)
    elif kind == "poll":
        p = msg.poll
        correct = getattr(p, "correct_option_id", None)
        correct_ids = getattr(p, "correct_option_ids", None)
        if "QUIZ" in str(p.type).upper() and correct is None and not correct_ids:
            raise Skip("quiz answer is hidden, can't copy it")
        await call(bot.send_poll, chat, p.question, [types.InputPollOption(text=o.text) for o in p.options],
                   is_anonymous=p.is_anonymous, type=p.type, correct_option_id=correct,
                   correct_option_ids=correct_ids,
                   allows_multiple_answers=getattr(p, "allows_multiple_answers", None), **kwargs)


async def progress(current, total, client, job, label):
    if job.cancelled():
        client.stop_transmission()
    now = time.monotonic()
    if now - job.last_edit >= 8 and total:
        job.last_edit = now
        job.refresh(f"{label}\n{bar(current, total)}\n{human_size(current)} of {human_size(total)}")


async def download(job, acc, msg, kind, folder):
    size = getattr(getattr(msg, kind), "file_size", 0) or 0
    os.makedirs(folder, exist_ok=True)
    if shutil.disk_usage(folder).free < size * 1.05:
        raise Skip("not enough disk space on the server")
    path = os.path.join(folder, new_name(job.s, file_name(msg, kind), msg.id))
    path = await acc.download_media(msg, file_name=path, progress=progress, progress_args=(acc, job, "📥 downloading"))
    if not path:
        raise Skip("download stopped")
    return path


async def thumbnail(job, acc, media, folder):
    target = os.path.join(folder, "thumb.jpg")
    try:
        if job.s["thumb"]:  # this file_id belongs to the bot, so the bot downloads it
            return await job.bot.download_media(job.s["thumb"], file_name=target)
        if getattr(media, "thumbs", None):
            return await acc.download_media(media.thumbs[0].file_id, file_name=target)
    except Exception:
        return None


async def send_file(job, acc, msg, kind, folder):
    media = getattr(msg, kind)
    size = getattr(media, "file_size", 0) or 0
    large = size > LIMIT_2GB
    if large and not job.premium:
        raise Skip("file is over 2 GB, your account needs Telegram Premium")
    path = await download(job, acc, msg, kind, folder)
    if job.cancelled():
        raise Skip("cancelled")

    send_kind = "document" if job.s["as_file"] and kind in ("photo", "video", "animation") else kind
    if large and send_kind not in ("video", "audio", "animation"):
        send_kind = "document"
    client = acc if large else job.bot
    chat = job.chat_to
    if large and chat == job.user_id:
        chat = job.bot.me.username  # lands in this same chat
    markup = None if large else user_keyboard(job.s["buttons"])
    args = dict(common(job), reply_markup=markup, progress=progress, progress_args=(client, job, "📤 uploading"))
    if send_kind not in ("sticker", "video_note"):
        args.update(caption=caption_for(job, msg, kind), parse_mode=HTML)
    wanted = {"video": ("duration", "width", "height"), "animation": ("duration", "width", "height"),
              "audio": ("duration", "performer", "title"), "voice": ("duration",),
              "video_note": ("duration", "length")}.get(send_kind, ())
    args.update({n: getattr(media, n, None) for n in wanted})
    if send_kind == "video":
        args["supports_streaming"] = True
    if send_kind in ("document", "video", "animation", "audio", "video_note"):
        args["thumb"] = await thumbnail(job, acc, media, folder)

    if large:
        try:
            await client.resolve_peer(chat)
        except Exception:
            await learn_chat(client, chat)
    sent = await call(getattr(client, f"send_{send_kind}"), chat, path, **args)

    buttons = user_keyboard(job.s["buttons"])
    if large and buttons and sent:
        try:
            if job.chat_to == job.user_id:
                await say(job.bot, job.user_id, "🔘", "buttons for your large file", markup=buttons)
            else:
                await job.bot.edit_message_reply_markup(job.chat_to, sent.id, reply_markup=buttons)
        except Exception:
            job.note("buttons could not be added to a large file")


async def send_album(job, acc, items, folder):
    paths = await asyncio.gather(  # download the whole album at once
        *(download(job, acc, m, kind_of(m), os.path.join(folder, str(i))) for i, m in enumerate(items)),
        return_exceptions=True)
    error = next((p for p in paths if isinstance(p, BaseException)), None)
    if error:
        raise error
    media = []
    for msg, path in zip(items, paths):
        kind = kind_of(msg)
        cls = "document" if job.s["as_file"] and kind != "audio" else kind
        media.append(getattr(types, ALBUM[cls])(path, caption=caption_for(job, msg, kind), parse_mode=HTML))
    await call(job.bot.send_media_group, job.chat_to, media, **common(job))


async def copy_with_bot(job, msg_id):
    """Public posts: copy without downloading. Returns False if the account is needed."""
    try:
        msg = await job.bot.get_messages(job.source["chat"], msg_id)
        if msg.empty:
            return False
    except Exception as e:
        if type(e).__name__ == "FloodWait":
            raise
        return False
    if not in_topic(job, msg):
        raise Skip("other topic")
    kind = kind_of(msg)
    if not kind:
        return False
    check(job, msg, kind)
    if kind not in FILE_TYPES:
        await send_plain(job, msg, kind)
        return True
    if job.s["rename"] or job.s["thumb"] or job.s["as_file"] or (msg.media_group_id and job.s["album"] and job.session):
        return False
    try:
        await call(job.bot.copy_message, job.chat_to, msg.chat.id, msg.id,
                   caption=None if kind in ("sticker", "video_note") else caption_for(job, msg, kind),
                   parse_mode=HTML, reply_markup=user_keyboard(job.s["buttons"]), **common(job))
        return True
    except Exception as e:
        if type(e).__name__ != "ChatForwardsRestricted":
            raise
        return False


def in_topic(job, msg):
    topic = job.source.get("topic")
    thread = getattr(msg, "message_thread_id", None)
    return not topic or thread is None or thread == topic or msg.id == topic


async def process(job, msg_id):
    """Send one post. Returns how many messages were sent."""
    if job.source["kind"] == "public" and await copy_with_bot(job, msg_id):
        return 1
    acc = await job.account()
    msg = await fetch(acc, job.source["chat"], msg_id)
    if msg.empty:
        raise Skip("deleted or not found")
    if not in_topic(job, msg):
        raise Skip("other topic")
    kind = kind_of(msg)
    if not kind:
        raise Skip("unsupported type (story, game, giveaway or service post)")
    folder = os.path.abspath(f"downloads/{job.user_id}_{msg_id}_{int(time.time())}")
    try:
        if msg.media_group_id and job.s["album"] and kind in ALBUM:
            group = await acc.get_media_group(job.source["chat"], msg_id)
            job.seen.update(m.id for m in group)
            items = []
            for item in group:
                try:
                    check(job, item, kind_of(item))
                    items.append(item)
                except Skip as e:
                    job.note(str(e))
            small = all((getattr(getattr(m, kind_of(m)), "file_size", 0) or 0) <= LIMIT_2GB for m in items)
            if len(items) > 1 and small:
                await send_album(job, acc, items, folder)
                return len(items)
            for item in items:
                await send_file(job, acc, item, kind_of(item), os.path.join(folder, str(item.id)))
            if not items:
                raise Skip("album filtered out")
            return len(items)
        check(job, msg, kind)
        if kind in FILE_TYPES:
            await send_file(job, acc, msg, kind, folder)
        else:
            await send_plain(job, msg, kind)
        return 1
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# ======================================================================
# broadcast
# ======================================================================

# Credit: @VJ_Bots


BATCH = 20  # messages per second, under Telegram's bot limit


async def send(user_id, message):
    """Return "sent", "removed" or "failed"."""
    for _ in range(3):
        try:
            await message.copy(user_id)
            return "sent"
        except FloodWait as e:
            await asyncio.sleep(e.value + 1)
        except (InputUserDeactivated, UserIsBlocked, PeerIdInvalid):
            await db.delete_user(user_id)
            return "removed"
        except Exception:
            break
    return "failed"


@Client.on_message(filters.command("broadcast") & filters.private & filters.user(ADMINS))
async def broadcast(bot, message):
    if not message.reply_to_message:
        return await message.reply_text("📣 Reply to a message with /broadcast")
    status = await message.reply_text("📣 Broadcasting...")
    ids = [u["id"] async for u in db.col.find({"id": {"$exists": True}}, {"id": 1})]
    count = {"sent": 0, "removed": 0, "failed": 0}

    def report(title):
        done = sum(count.values())
        return f"{title}\n\nDone: {done} / {len(ids)}\n" + "\n".join(f"{k}: {v}" for k, v in count.items())

    for i in range(0, len(ids), BATCH):
        for result in await asyncio.gather(*(send(u, message.reply_to_message) for u in ids[i:i + BATCH])):
            count[result] += 1
        if i and i % 200 == 0:
            await status.edit_text(report("📣 Broadcast running"))
        await asyncio.sleep(1)
    await status.edit_text(report("✅ Broadcast finished"))


# ======================================================================
# start
# ======================================================================

# Credit: @VJ_Bots


def home_kb():
    return kb(
        [button("⚙️ settings", "cfg:settings", GREEN), button("📦 batch", "cfg:batch", GREEN)],
        [button("📖 help", "cfg:help"), button("📊 my details", "cfg:info")],
        [button("❣️ developer", style=RED, url="https://t.me/kingvj01")],
        [button("🔍 support", url="https://t.me/vj_bot_disscussion"),
         button("🤖 updates", url="https://t.me/vj_bots")])


def back():
    return kb([button("⬅️ back", "cfg:home"), button("✖️ close", "cfg:close", RED)])


def home_text(user):
    return card("👋", "save content bot",
                   f"Hello {user.mention}!\nSend me a post link and I will save it for you.\n\n"
                   "1️⃣ Login in ⚙️ settings\n2️⃣ Add your channel (optional)\n3️⃣ Send a link or use /batch")


async def home(bot, user, message=None):
    preview = (LinkPreviewOptions(url=START_PIC, prefer_large_media=True, show_above_text=True)
               if START_PIC else NO_PREVIEW)
    kwargs = {"parse_mode": HTML, "reply_markup": home_kb(), "link_preview_options": preview}
    if message:
        await message.edit_text(home_text(user), **kwargs)
    else:
        await bot.send_message(user.id, home_text(user), **kwargs)


def help_screen():
    return "📖", "help", HELP_TXT, "Use /cancel to stop anything.", back()


async def info_screen(user):
    data = await db.get_user(user.id)
    s = merge_prefs(data.get("settings"))
    off = [k for k in TYPES if not allowed(s, k)]
    logged = bool(data.get("session"))
    premium = ("yes (up to 4 GB)" if data.get("premium") else "no (up to 2 GB)") if logged else "login first"
    body = "\n".join([
        row("name", user.first_name), row("user id", user.id),
        row("login", "✅ yes" if logged else "❌ no"), row("premium", premium),
        row("channel", s["dest"]["title"] if s["dest"] else "not set"),
        row("skipped types", ", ".join(off) or "none"), row("caption", s["caption_mode"]),
        row("buttons", sum(len(r) for r in s["buttons"])), row("posts saved", data.get("saved", 0)),
        row("task", "running" if user.id in ACTIVE else "idle")])
    return "📊", "my details", body, "", back()


@Client.on_message(filters.command("start") & filters.private)
async def send_start(bot, message):
    await db.add_user(message.from_user.id, message.from_user.first_name)
    await home(bot, message.from_user)


@Client.on_message(filters.command("help") & filters.private)
async def send_help(bot, message):
    icon, title, body, tip, markup = help_screen()
    await say(bot, message.chat.id, icon, title, body, tip, markup)


@Client.on_message(filters.command("info") & filters.private)
async def send_info(bot, message):
    icon, title, body, tip, markup = await info_screen(message.from_user)
    await say(bot, message.chat.id, icon, title, body, tip, markup)


@Client.on_message(filters.command("cancel") & filters.private)
async def send_cancel(bot, message):
    user_id = message.from_user.id
    stopped = cancel_task(user_id)
    pending = flow_clear(user_id)
    pending = await end_login(user_id) or pending
    await say(bot, user_id, "✖️", "cancelled" if stopped or pending else "nothing to cancel")


# ======================================================================
# settings
# ======================================================================

# Settings menu: every screen explains itself in simple words.


# step -> (title, question)
ASK = {
    "chat": ("add channel", "1. Make me an <b>admin</b> in your channel or group.\n2. Then forward a post from it, or send its ID / @username.\n\nFor a forum topic, send the topic link."),
    "caption": ("custom caption", "Send your caption. You can use:\n<code>{caption}</code> old caption\n<code>{filename}</code> file name\n<code>{size}</code> file size\n<code>{id}</code> post number"),
    "btn_text": ("step 1 of 4 · button text", "What should the button say?"),
    "btn_url": ("step 2 of 4 · button link", "Send the link the button opens.\nExample: <code>https://t.me/yourchannel</code>"),
    "thumb": ("thumbnail", "Send a photo. I will use it on videos and files."),
    "rename": ("rename files", "Send a name pattern.\n<code>{name}</code> old name, <code>{id}</code> post number\nExample: <code>{name} @mychannel</code>"),
    "replace": ("word replace", "One rule per line:\n<code>old word => new word</code>\nLeave the right side empty to delete a word."),
    "include": ("must have words", "Only posts with one of these words are saved.\nSeparate words with commas."),
    "exclude": ("blocked words", "Posts with any of these words are skipped.\nSeparate words with commas."),
    "block_ext": ("blocked file types", "Example: <code>zip, apk, exe</code>"),
    "max_mb": ("size limit", "Send the biggest file size in MB. Send <code>0</code> for no limit."),
}

CLEAR = {"caption": ("caption_mode", "original"), "thumb": ("thumb", None), "rename": ("rename", ""),
         "replace": ("replace", []), "include": ("include", []), "exclude": ("exclude", []),
         "block_ext": ("block_ext", []), "max_mb": ("max_mb", 0), "chat": ("dest", None)}


async def get_settings(user_id):
    return merge_prefs((await db.get_user(user_id)).get("settings"))


async def put(user_id, key, value):
    await db.set_field(user_id, f"settings.{key}", value)


def nav(back="cfg:settings"):
    return [button("⬅️ back", back), button("✖️ close", "cfg:close", RED)]


async def ask(bot, user_id, step, **data):
    await end_login(user_id)
    flow_start(user_id, step, **data)
    title, question = ASK[step]
    await say(bot, user_id, "✍️", title, question,
                 markup=kb([button("✖️ cancel", "cfg:abort", RED)]))


def onoff(value):
    return "✅" if value else "❌"


async def screen(user_id, page="settings"):
    """Return (icon, title, body, tip, markup) for a menu page."""
    s = await get_settings(user_id)
    edit_clear = lambda key, label: [button(label, f"cfg:ask:{key}", GREEN),
                                     button("🗑 remove", f"cfg:clear:{key}", RED)]

    if page == "filters":
        buttons = [button(f"{onoff(allowed(s, k))} {label}", f"cfg:type:{k}",
                             GREEN if allowed(s, k) else RED) for k, label in TYPES.items()]
        rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
        rows.append([button("all on", "cfg:all:1", GREEN), button("all off", "cfg:all:0", RED)])
        rows.append([button("🔍 words, size and file type", "cfg:page:words")])
        return ("🎯", "message filters", "Green types are saved. Red types are skipped.", "Tap to switch.",
                kb(*rows, nav()))

    if page == "words":
        body = "\n".join([
            row("must have", ", ".join(s["include"]) or "not set"),
            row("blocked words", ", ".join(s["exclude"]) or "not set"),
            row("blocked types", ", ".join(s["block_ext"]) or "not set"),
            row("size limit", f"{s['max_mb']} MB" if s["max_mb"] else "no limit")])
        return ("🔍", "smart filters", body, "Skip posts by words, file type or size.", kb(
            edit_clear("include", "must have"), edit_clear("exclude", "blocked words"),
            edit_clear("block_ext", "file types"), edit_clear("max_mb", "size limit"), nav("cfg:page:filters")))

    if page == "chat":
        d = s["dest"]
        body = ("Saved posts are sent to:\n" + row("name", d["title"]) + "\n" + row("id", d["id"])
                + ("\n" + row("topic id", d["topic"]) if d["topic"] else "")) if d else "No channel added yet."
        return ("📢", "my channel", body, "For a forum topic, send the topic link.",
                kb(edit_clear("chat", "➕ add or change"), nav()))

    if page == "caption":
        mode = s["caption_mode"]
        body = row("mode", mode)
        if mode == "custom":
            body += "\n\n" + s["caption"]
        return ("📝", "caption", body, "Keep the old caption, remove it, or write your own.", kb(
            [button("keep original", "cfg:cap:original"), button("remove", "cfg:cap:remove", RED)],
            [button("✍️ write my own", "cfg:ask:caption", GREEN)], nav()))

    if page == "buttons":
        rows = list(user_keyboard(s["buttons"]).inline_keyboard) if s["buttons"] else []
        controls = [[button("➕ add button", "cfg:ask:btn_text", GREEN)]]
        if rows:
            controls.append([button("undo last", "cfg:bdel", RED), button("remove all", "cfg:bclear", RED)])
        return ("🔘", "post buttons", "These buttons are added under every post I send.",
                "Your buttons are previewed below." if rows else "No buttons yet.",
                InlineKeyboardMarkup(rows + controls + [nav()]))

    if page in ("thumb", "rename", "replace"):
        value = {"thumb": "set" if s["thumb"] else "not set",
                 "rename": s["rename"] or "not set",
                 "replace": "\n".join(f"{a} => {b}" for a, b in s["replace"]) or "not set"}[page]
        icon, title = {"thumb": ("🖼", "thumbnail"), "rename": ("✏️", "rename"), "replace": ("🔁", "word replace")}[page]
        return icon, title, row("current", value), "", kb(edit_clear(page, "set"), nav())

    if page == "options":
        lines, rows = [], []
        for key, (label, text) in OPTIONS.items():
            lines.append(f"<b>{label}</b>: {text}")
            rows.append([button(f"{onoff(s[key])} {label}", f"cfg:opt:{key}", GREEN if s[key] else RED)])
        rows.append([button(f"⏱ delay: {s['delay']}s", "cfg:delay")])
        lines.append("<b>⏱ Delay</b>: wait between posts. The bot's minimum always applies.")
        return "⚙️", "send options", "\n".join(lines), "", kb(*rows, nav())

    if page == "account":
        logged = bool(await db.get_session(user_id))
        body = row("status", "✅ logged in" if logged else "❌ not logged in")
        action = (button("🚪 logout", "cfg:logout", RED) if logged
                  else button("🔐 login", "cfg:login", GREEN))
        return "👤", "account", body, "Login is needed for private and restricted posts.", kb([action], nav())

    pair = lambda a, b: [button(a[0], f"cfg:page:{a[1]}"), button(b[0], f"cfg:page:{b[1]}")]
    return ("⚙️", "settings", "Pick what you want to change.", "", kb(
        pair(("📢 my channel", "chat"), ("🎯 filters", "filters")),
        pair(("📝 caption", "caption"), ("🔘 buttons", "buttons")),
        pair(("🖼 thumbnail", "thumb"), ("✏️ rename", "rename")),
        pair(("🔁 word replace", "replace"), ("⚙️ options", "options")),
        [button("👤 account", "cfg:page:account", GREEN)],
        [button("♻️ reset all", "cfg:reset", RED)], nav("cfg:home")))


async def show(message, user_id, page="settings"):
    icon, title, body, tip, markup = await screen(user_id, page)
    await edit(message, icon, title, body, tip, markup)


@Client.on_callback_query(filters.regex(r"^cfg:"))
async def menu(bot, query):

    parts = query.data.split(":")
    action, arg = parts[1], parts[2] if len(parts) > 2 else None
    user_id, message = query.from_user.id, query.message

    if action == "stop":
        stopped = cancel_task(user_id)
        return await query.answer("Cancelling..." if stopped else "No task running.")
    await query.answer()

    if action == "settings":
        flow_clear(user_id)
        await show(message, user_id)
    elif action == "page":
        flow_clear(user_id)
        await show(message, user_id, arg)
    elif action == "home":
        await home(bot, query.from_user, message)
    elif action == "help":
        await edit(message, *help_screen())
    elif action == "info":
        await edit(message, *await info_screen(query.from_user))
    elif action == "close":
        await message.delete()
    elif action == "abort":
        flow_clear(user_id)
        await end_login(user_id)
        await edit(message, "✖️", "cancelled", markup=kb(nav()))
    elif action == "ask":
        await ask(bot, user_id, arg)
    elif action == "clear":
        key, value = CLEAR[arg]
        await put(user_id, key, value)
        page = "words" if arg in ("include", "exclude", "block_ext", "max_mb") else arg
        await show(message, user_id, page)
    elif action == "type" and arg in TYPES:
        s = await get_settings(user_id)
        await put(user_id, f"filters.{arg}", not allowed(s, arg))
        await show(message, user_id, "filters")
    elif action == "all":
        await put(user_id, "filters", {k: arg == "1" for k in TYPES})
        await show(message, user_id, "filters")
    elif action == "opt" and arg in OPTIONS:
        s = await get_settings(user_id)
        await put(user_id, arg, not s[arg])
        await show(message, user_id, "options")
    elif action == "delay":
        s = await get_settings(user_id)
        higher = [d for d in DELAYS if d > s["delay"]]
        await put(user_id, "delay", higher[0] if higher else 0)
        await show(message, user_id, "options")
    elif action == "cap":
        await put(user_id, "caption_mode", arg)
        await show(message, user_id, "caption")
    elif action == "bstyle":
        state = flow_get(user_id)
        if not state or state["step"] != "btn_style":
            return
        state["data"]["s"] = arg
        state["step"] = "btn_row"
        if (await get_settings(user_id))["buttons"]:
            return await edit(message, "↔️", "step 4 of 4 · position", "Where should it go?", markup=kb(
                [button("⬇️ new row", "cfg:brow:new"), button("➡️ same row", "cfg:brow:same")]))
        await add_button(message, user_id, "new")
    elif action == "brow":
        await add_button(message, user_id, arg)
    elif action in ("bdel", "bclear"):
        rows = (await get_settings(user_id))["buttons"]
        if action == "bdel" and rows:
            rows[-1].pop()
            rows = [r for r in rows if r]
        else:
            rows = []
        await put(user_id, "buttons", rows)
        await show(message, user_id, "buttons")
    elif action == "reset":
        await edit(message, "♻️", "reset all settings?", "Your login stays. Everything else goes back to default.",
                      markup=kb([button("yes, reset", "cfg:reset_yes", RED),
                                    button("no", "cfg:settings", GREEN)]))
    elif action == "reset_yes":
        await db.set_field(user_id, "settings", {})
        await show(message, user_id)
    elif action == "login":
        flow_clear(user_id)
        await message.delete()
        await begin_login(bot, user_id)
    elif action == "logout":
        await edit(message, "🚪", "logout?", "You will need an OTP to login again.", markup=kb(
            [button("yes, logout", "cfg:logout_yes", RED), button("stay", "cfg:page:account", GREEN)]))
    elif action == "logout_yes":
        await logout(user_id)
        await show(message, user_id, "account")
    elif action == "batch":
        await begin_batch(bot, user_id)
    elif action == "bstart":
        await start_pending_batch(bot, user_id, message)


async def add_button(message, user_id, position):
    state = flow_get(user_id)
    if not state or state["step"] != "btn_row":
        return
    data = state["data"]
    flow_clear(user_id)
    rows = (await get_settings(user_id))["buttons"]
    item = {"t": data["t"], "u": data["u"], "s": data["s"]}
    if sum(len(r) for r in rows) >= 20:
        pass  # keep the keyboard a sensible size
    elif position == "same" and rows and len(rows[-1]) < 4:
        rows[-1].append(item)
    else:
        rows.append([item])
    await put(user_id, "buttons", rows)
    await show(message, user_id, "buttons")


# ======================================================================
# tasks
# ======================================================================

# Links, batch command and the running task with its live dashboard.


ACTIVE = {}  # user_id -> Job


def cancel_task(user_id):
    job = ACTIVE.get(user_id)
    if not job:
        return False
    job.stop = True
    return True


def stop_kb():
    return kb([button("✖️ cancel task", "cfg:stop", RED)])


class Job:
    def __init__(self, bot, user_id, source):
        self.bot, self.user_id, self.source = bot, user_id, source
        self.stop = False
        self.acc = self.status = self.session = self.update = None
        self.premium = False
        self.seen, self.notes = set(), Counter()
        self.sent = self.skipped = self.failed = self.done = 0
        self.total = source["last"] - source["first"] + 1
        self.last_edit = 0
        self.started = time.monotonic()

    def refresh(self, current):
        """Update the dashboard without holding up the transfer."""
        self.update = asyncio.create_task(self.show(current))

    def cancelled(self):
        return self.stop

    def note(self, text):
        self.notes[text] += 1

    def stats(self):
        elapsed = time.monotonic() - self.started
        eta = elapsed / self.done * (self.total - self.done) if self.done else 0
        return "\n".join([
            row("progress", f"{self.done} of {self.total}"), bar(self.done, self.total),
            row("sent", self.sent), row("skipped", self.skipped), row("failed", self.failed),
            row("time", human_time(elapsed)), row("time left", human_time(eta) if eta else "…")])

    async def show(self, current=""):
        try:
            await edit(self.status, "⚡", "working", self.stats() + (f"\n\n{current}" if current else ""),
                          markup=stop_kb())
        except Exception:
            pass

    async def account(self):
        if self.acc is None:
            if not self.session:
                raise NeedLogin
            client = user_client(f"save_{self.user_id}", self.session)
            await client.connect()
            try:
                client.me = await client.get_me()
            except Exception:
                await safe_disconnect(client)
                raise
            self.acc, self.premium = client, bool(client.me.is_premium)
            await db.set_field(self.user_id, "premium", self.premium)
        return self.acc


async def run(bot, user_id, source):
    if user_id in ACTIVE:
        return await say(bot, user_id, "⏳", "one task is running", "Wait for it, or send /cancel.")
    job = ACTIVE[user_id] = Job(bot, user_id, source)  # claimed before any await
    try:
        await execute(job)
    except Exception as e:
        await say(bot, user_id, "⚠️", "task stopped", escape(friendly(e)))
    finally:
        ACTIVE.pop(user_id, None)
        await safe_disconnect(job.acc)


async def execute(job):
    bot, user_id = job.bot, job.user_id
    user = await db.get_user(user_id)
    job.s = merge_prefs(user.get("settings"))
    job.session = user.get("session")

    dest = job.s["dest"]
    job.topic = dest["topic"] if dest else None
    if dest:
        try:
            await check_chat(bot, dest["id"], user_id)
        except DestError as e:
            return await say(bot, user_id, "⚠️", "channel problem", str(e), tip="Fix it in ⚙️ settings → my channel (open /start).")
        job.chat_to = dest["id"]
    else:
        job.chat_to = user_id

    job.status = await say(bot, user_id, "⚡", "starting", job.stats(), markup=stop_kb())
    first, last = job.source["first"], job.source["last"]
    reason = "finished"

    for msg_id in range(first, last + 1):
        if job.stop:
            reason = "cancelled"
            break
        if msg_id in job.seen:  # already sent as part of an album
            job.done += 1
            continue
        sent_before = job.sent
        for attempt in range(3):
            try:
                job.sent += await process(job, msg_id)
            except FloodWait as e:
                if attempt < 2:
                    await job.show(f"Telegram asked to wait {e.value}s")
                    await asyncio.sleep(e.value + 1)
                    continue
                job.failed += 1
                job.note("Telegram flood limit")
            except Skip as e:
                job.skipped += 1
                job.note(str(e))
            except NeedLogin:
                reason = "login needed. Open /start → ⚙️ settings → account"
                job.stop = True
            except Unauthorized:
                await db.set_session(user_id, None)
                reason = "session expired. Login again from /start → ⚙️ settings"
                job.stop = True
            except Exception as e:
                job.failed += 1
                job.note(friendly(e))
                if type(e).__name__ in FATAL:
                    reason = friendly(e)
                    job.stop = True
            break
        if job.stop:
            if reason == "finished":
                reason = "cancelled"
            break
        job.done += 1
        if msg_id < last:
            if time.monotonic() - job.last_edit >= 5:
                job.last_edit = time.monotonic()
                job.refresh("")
            wait = max(WAITING_TIME, job.s["delay"]) if job.sent > sent_before else 0
            for _ in range(wait):
                if job.stop:
                    break
                await asyncio.sleep(1)

    if job.update:  # a late progress edit must not overwrite the report
        await job.update
    if job.sent:
        await db.add_saved(user_id, job.sent)
    body = job.stats() + "\n" + row("result", reason)
    if job.notes:
        body += "\n\n" + "\n".join(f"• {escape(t)} ({n})" for t, n in job.notes.most_common(5))
    await edit(job.status, "🏁" if reason == "finished" else "⚠️", "task report", body)


# ---------- batch command ----------

async def begin_batch(bot, user_id):
    flow_start(user_id, "batch_first")
    await say(bot, user_id, "📦", "batch · step 1 of 2", "Send the <b>first</b> post link.",
                 markup=kb([button("✖️ cancel", "cfg:abort", RED)]))


@Client.on_message(filters.command("batch") & filters.private)
async def batch_command(bot, message):
    await begin_batch(bot, message.from_user.id)


async def batch_input(bot, user_id, text, state):
    async def wrong(why):
        await say(bot, user_id, "⚠️", "try again", why,
                     markup=kb([button("✖️ cancel", "cfg:abort", RED)]))

    if state["step"] == "batch_first":
        source = parse_link(text)
        if not source:
            return await wrong("That is not a post link.")
        flow_start(user_id, "batch_last", source=source)
        return await say(bot, user_id, "📦", "batch · step 2 of 2",
                            "Send the <b>last</b> post link, or <b>how many</b> posts.",
                            markup=kb([button("✖️ cancel", "cfg:abort", RED)]))

    source = dict(state["data"].get("source") or {})
    if not source:
        return
    if text.isdigit():
        count = int(text)
    else:
        end = parse_link(text)
        if not end or end["chat"] != source["chat"] or end["topic"] != source["topic"]:
            return await wrong("Send a link from the same chat and topic, or a number.")
        count = end["first"] - source["first"] + 1
    if not 1 <= count <= MAX_BATCH:
        return await wrong(f"A batch can have 1 to {MAX_BATCH} posts, and the last must come after the first.")
    source["last"] = source["first"] + count - 1
    flow_start(user_id, "batch_ready", source=source)
    s = merge_prefs((await db.get_user(user_id)).get("settings"))
    off = [k for k in TYPES if not allowed(s, k)]
    body = "\n".join([
        row("from post", source["first"]), row("to post", source["last"]), row("total", count),
        row("send to", s["dest"]["title"] if s["dest"] else "default"),
        row("skipped types", ", ".join(off) or "none")])
    await say(bot, user_id, "📋", "batch details", body, tip="Check and press start.", markup=kb(
        [button("▶️ start", "cfg:bstart", GREEN), button("✖️ cancel", "cfg:abort", RED)]))


async def start_pending_batch(bot, user_id, message):
    state = flow_get(user_id)
    if not state or state["step"] != "batch_ready":
        return await edit(message, "⚠️", "batch expired", "Send /batch again.")
    flow_clear(user_id)
    await message.delete()
    await run(bot, user_id, state["data"]["source"])


# ---------- links sent directly ----------

async def join(bot, user_id, link):
    session = await db.get_session(user_id)
    if not session:
        return await say(bot, user_id, "🔐", "login needed", "Open /start → ⚙️ settings → account.")
    acc = user_client(f"join_{user_id}", session)
    try:
        await acc.connect()
        acc.me = await acc.get_me()
        await acc.join_chat(link)
        text = "Chat joined. Now send a post link."
    except UserAlreadyParticipant:
        text = "You already joined this chat."
    except InviteHashExpired:
        text = "This invite link is wrong or expired."
    except InviteRequestSent:
        text = "Join request sent. Wait for approval."
    except Unauthorized:
        await db.set_session(user_id, None)
        text = "Session expired. Login again from /start → ⚙️ settings."
    except Exception as e:
        text = escape(friendly(e))
    finally:
        await safe_disconnect(acc)
    await say(bot, user_id, "🔗", "join chat", text)


@Client.on_message(filters.private & filters.incoming & ~filters.service)
async def save(bot, message):
    text = message.text or ""
    origin = getattr(message, "forward_origin", None)
    if text.startswith("/"):
        return
    user_id = message.from_user.id
    source = None
    if isinstance(origin, MessageOriginChannel):
        chat = origin.chat
        source = {"kind": "public" if chat.username else "private", "chat": chat.username or chat.id,
                  "first": origin.message_id, "last": origin.message_id, "topic": None}
    else:
        invite = INVITE_RE.search(text)
        if invite:
            return await join(bot, user_id, "https://" + invite.group(0))
        source = parse_link(text)
    if not source:
        return
    if source["last"] - source["first"] + 1 > MAX_BATCH:
        return await say(bot, user_id, "⚠️", "too many posts", f"The limit is {MAX_BATCH}.")
    await run(bot, user_id, source)


# ======================================================================
# inputs
# ======================================================================

# Receives the answers to step by step questions (runs before all other handlers).


@Client.on_message(filters.private & filters.incoming & ~filters.service, group=-1)
async def answers(bot, message):
    user_id = message.from_user.id
    text = (message.text or "").strip()
    login, state = LOGINS.get(user_id), flow_get(user_id)
    if not login and not state:
        return
    if state and state["step"] == "batch_ready":  # waiting for a button, not for text
        flow_clear(user_id)
        return
    if text.startswith("/"):
        if text != "/cancel":
            flow_clear(user_id)
            return
        flow_clear(user_id)
        await end_login(user_id)
        await say(bot, user_id, "✖️", "cancelled")
        message.stop_propagation()

    if login:
        if not text:
            return
        try:
            await message.delete()  # don't keep phone, OTP or password in chat
        except Exception:
            pass
        async with login["lock"]:
            if LOGINS.get(user_id) is login:
                login["time"] = time.monotonic()
                await login_step(bot, user_id, login, text)
    else:
        await handle(bot, message, user_id, text, state)
    message.stop_propagation()


async def handle(bot, message, user_id, text, state):
    step = state["step"]

    async def wrong(why):
        await say(bot, user_id, "⚠️", "try again", why,
                     markup=kb([button("✖️ cancel", "cfg:abort", RED)]))

    async def done(body="Saved.", page="settings"):
        flow_clear(user_id)
        await say(bot, user_id, "✅", "done", body,
                     markup=kb(nav(f"cfg:page:{page}" if page != "settings" else "cfg:settings")))

    if step in ("batch_first", "batch_last"):
        return await batch_input(bot, user_id, text, state)
    if step == "chat":
        chat_id, topic = parse_target(message)
        if chat_id is None:
            return await wrong("Forward a post, or send an ID, @username or link.")
        try:
            return await done(await save_chat(bot, user_id, chat_id, topic), "chat")
        except DestError as e:
            return await wrong(str(e))
    if step == "thumb":
        if not message.photo:
            return await wrong("Please send a photo.")
        await put(user_id, "thumb", message.photo.file_id)
        return await done("Thumbnail saved.", "thumb")
    if not text:
        return await wrong("Please send text.")

    if step == "caption":
        await put(user_id, "caption", message.text.html)
        await put(user_id, "caption_mode", "custom")
        return await done("Caption saved.", "caption")
    if step == "btn_text":
        if len(text) > 60:
            return await wrong("Keep it under 60 characters.")
        flow_start(user_id, "btn_url", t=text)
        return await say(bot, user_id, "🔗", "step 2 of 4 · button link", "Send the link the button opens.",
                            markup=kb([button("✖️ cancel", "cfg:abort", RED)]))
    if step == "btn_url":
        if not text.startswith(("https://", "http://", "tg://")) or " " in text:
            return await wrong("The link must start with <code>https://</code>")
        state["data"]["u"] = text
        state["step"] = "btn_style"
        return await say(bot, user_id, "🎨", "step 3 of 4 · colour", "Pick the button colour.", markup=kb(
            [button("blue", "cfg:bstyle:primary", BLUE), button("green", "cfg:bstyle:success", GREEN)],
            [button("red", "cfg:bstyle:danger", RED), button("plain", "cfg:bstyle:none", None)]))
    if step == "btn_style":
        return await wrong("Tap one of the colour buttons above.")
    if step == "btn_row":
        return await wrong("Tap new row or same row above.")

    if step == "rename":
        await put(user_id, "rename", text[:100])
        return await done("Name pattern saved.", "rename")
    if step == "replace":
        rules = [[a.strip(), b.strip()] for a, sep, b in (line.partition("=>") for line in text.splitlines())
                 if sep and a.strip()]
        if not rules:
            return await wrong("Use <code>old => new</code>")
        await put(user_id, "replace", rules[:30])
        return await done(f"{len(rules[:30])} rule(s) saved.", "replace")
    if step in ("include", "exclude", "block_ext"):
        words = [w.strip() for w in text.split(",") if w.strip()]
        if step == "block_ext":
            words = [w.lower().lstrip(".") for w in words]
        await put(user_id, step, words[:50])
        return await done(escape(", ".join(words[:50])), "words")
    if step == "max_mb":
        if not text.isdigit():
            return await wrong("Send a number only.")
        await put(user_id, "max_mb", int(text))
        return await done("Size limit saved.", "words")
