"""Messages to the CIM Lasustech Telegram bot's groups: program reminders, schedule reminders and overdue notices.

Pastors set it up in Settings → Telegram: the bot's token (from @BotFather) and up to three group chats.
CIM_TELEGRAM_TOKEN in cim.env, if set, is used instead of the token saved in Settings.

    programs  everyone's group: new programs, reminders, "live now"
    leaders   the leaders' group: schedule tasks
    media     the media team's group: shoots and content ideas

A chat left empty just isn't sent to. Sending never breaks a page: failures are logged and skipped.
"""
import json
import logging
import os
import urllib.error
import urllib.request

import db

CHATS = ("programs", "leaders", "media")
log = logging.getLogger(__name__)


def token(con):
    return os.environ.get("CIM_TELEGRAM_TOKEN", "").strip() or (db.get_setting(con, "telegram", {}) or {}).get("token", "")


def chats(con):
    saved = (db.get_setting(con, "telegram", {}) or {}).get("chats", {})
    return {k: str(saved.get(k, "")).strip() for k in CHATS}


def call(tok, method, data=None, timeout=8):
    """One Bot API call. Returns the result, or raises RuntimeError with Telegram's own explanation."""
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/{method}", method="POST",
                                 data=json.dumps(data or {}).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            out = json.loads(e.read().decode())
        except ValueError:
            raise RuntimeError(f"Telegram said {e.code}.") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RuntimeError("Couldn't reach Telegram. Check the internet connection and try again.") from e
    if not out.get("ok"):
        raise RuntimeError(out.get("description") or "Telegram refused the message.")
    return out.get("result")


def send(con, chat, text):
    """Post text to one of the groups (programs, leaders or media). Quietly does nothing if it isn't set up."""
    tok, chat_id = token(con), chats(con).get(chat)
    if not tok or not chat_id:
        return False
    try:
        call(tok, "sendMessage", {"chat_id": chat_id, "text": text, "disable_web_page_preview": True})
        return True
    except RuntimeError:
        log.exception("telegram send to %s failed", chat)
        return False


def recent_chats(tok):
    """The groups the bot has recently seen a message in, so pastors can pick one instead of hunting for its ID."""
    found = {}
    for u in call(tok, "getUpdates", {"limit": 100, "allowed_updates": ["message", "my_chat_member", "channel_post"]}) or []:
        for key in ("message", "channel_post", "my_chat_member"):
            c = (u.get(key) or {}).get("chat")
            if c:
                found[str(c["id"])] = c.get("title") or " ".join(filter(None, [c.get("first_name"), c.get("last_name")])) or str(c["id"])
    return [{"id": k, "title": v} for k, v in found.items()]
