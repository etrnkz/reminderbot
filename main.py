import asyncio
from functools import lru_cache
import logging
import os
from datetime import date, datetime

from hydrogram import Client, enums, filters
from hydrogram.errors import FloodWait
from hydrogram.handlers import MessageHandler
from hydrogram.types import Message

from config import ADMIN_IDS, API_HASH, API_ID, BOT_TOKEN, TARGET_DATE, parse_target_date
from database import (
    add_group,
    add_user,
    get_all_reminders,
    get_all_users,
    get_reminder,
    get_target_group,
    init_db,
    remove_reminder,
    set_reminder,
    set_target_group,
    update_last_post_date,
    update_reminder_days,
)
from voice import cleanup_cache, generate_voice

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

CAPTION_LIMIT = 1024
TTS_TIMEOUT = 30
DM_CONCURRENCY = 4
BOT_COMMANDS = ["start", "post", "stop", "status", "stats", "setgroup", "broadcast", "cancel", "test"]

broadcast_waiting: dict[int, int] = {}
app: Client | None = None


@lru_cache(maxsize=32)
def generate_post_times(times_per_day: int) -> tuple[str, ...]:
    count = max(1, min(24, int(times_per_day)))
    if count == 1:
        return ("12:00",)
    return tuple(f"{(i * 24) // count:02d}:00" for i in range(count))


def _truncate_caption(text: str, limit: int = CAPTION_LIMIT) -> str:
    if len(text) <= limit:
        return text
    if limit <= 3:
        return text[:limit]
    return text[: limit - 3] + "..."


def _build_caption(header: str, mentions: list[str], custom_message: str = "", limit: int = CAPTION_LIMIT) -> str:
    body = header
    if custom_message:
        body += f"\n\n{custom_message}"
    if not mentions:
        return _truncate_caption(body, limit)
    parts = [body, ""]
    base = "\n".join(parts)
    if len(base) >= limit:
        return _truncate_caption(body, limit)
    added = []
    current_len = len(base)
    for mention in mentions:
        extra = len(mention) + (1 if added else 0)
        if current_len + extra > limit:
            break
        added.append(mention)
        current_len += extra
    if not added:
        return _truncate_caption(body, limit)
    return base + " ".join(added)


def _cleanup_file(path: str | None) -> None:
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


async def safe_send(chat_id, voice=None, caption=None, max_retries: int = 3):
    if not app or not voice:
        return None
    cap = _truncate_caption(caption) if caption else None
    for attempt in range(max_retries):
        try:
            return await app.send_voice(chat_id, voice, caption=cap)
        except FloodWait as e:
            logger.warning(f"Flood wait {e.value}s for {chat_id} (attempt {attempt + 1}/{max_retries})")
            if attempt + 1 >= max_retries:
                break
            await asyncio.sleep(e.value)
        except Exception as e:
            logger.error(f"Send failed for {chat_id}: {e}")
            break
    return None


async def is_group(chat_id) -> bool:
    if not app:
        return False
    try:
        chat = await app.get_chat(chat_id)
        return chat.type in (enums.ChatType.GROUP, enums.ChatType.SUPERGROUP)
    except Exception:
        return False


def _is_admin(user) -> bool:
    return bool(user and user.id in ADMIN_IDS)


async def start_cmd(client: Client, message: Message):
    user = message.from_user
    if not user:
        return
    add_user(user.id, user.first_name or "", user.username or "")
    target_label = parse_target_date(TARGET_DATE).strftime("%b %d, %Y")
    text = (
        f"Hey {user.first_name or 'there'}!\n\n"
        f"I'm a study reminder bot (target: {target_label}).\n\n"
        f"Commands:\n"
        f"• /post <start_month> <end_day> <times_per_day> [message]\n"
        f"• /stop — Stop reminders in the group (admin)\n"
        f"• /status or /stats — Check reminder status\n"
        f"• /setgroup — Save this group for /post from DMs (admin)\n"
        f"• /broadcast — Send a message to all users (admin)\n"
        f"• /cancel — Cancel pending broadcast (admin)\n"
        f"• /test — Send a test reminder now (admin)"
    )
    await message.reply_text(text)


async def post_cmd(client: Client, message: Message):
    user = message.from_user
    chat = message.chat
    if not _is_admin(user):
        return await message.reply_text("Only admins can configure reminders.")

    if chat.type == enums.ChatType.PRIVATE:
        target_group_id = get_target_group(user.id)
        if not target_group_id:
            return await message.reply_text("No group set. Use /setgroup in the target group first.")
        try:
            chat = await client.get_chat(target_group_id)
        except Exception:
            return await message.reply_text("Could not access the saved group. Run /setgroup again.")
    else:
        add_group(chat.id, chat.title or "")

    args = message.command or []
    try:
        start_month = int(args[1])
        end_day = int(args[2])
        times_per_day = int(args[3])
    except (IndexError, ValueError):
        return await message.reply_text(
            "Usage: /post <start_month> <end_day> <times_per_day> [message]"
        )

    custom_message = " ".join(args[4:]) if len(args) > 4 else ""

    if not (1 <= start_month <= 12):
        return await message.reply_text("Start month must be 1-12.")
    if not (1 <= end_day <= 31):
        return await message.reply_text("End day must be 1-31.")
    if not (1 <= times_per_day <= 24):
        return await message.reply_text("Times per day must be 1-24.")

    target = parse_target_date(TARGET_DATE)
    try:
        start_date = date(target.year, start_month, 1)
        end_date = date(target.year, target.month, end_day)
    except ValueError:
        return await message.reply_text("Invalid date.")

    if end_date <= start_date:
        return await message.reply_text("End date must be after start date.")

    today = date.today()
    if today >= end_date:
        return await message.reply_text("End date has already passed!")

    remaining = (end_date - today).days if today > start_date else (end_date - start_date).days
    post_times = generate_post_times(times_per_day)
    set_reminder(chat.id, remaining, times_per_day, custom_message)

    group_name = f"@{chat.username}" if chat.username else chat.title or str(chat.id)
    reply = (
        f"Reminders set for {group_name}!\n"
        f"• {start_date} -> {end_date} ({remaining} days)\n"
        f"• {', '.join(post_times)} ({times_per_day}x daily)\n"
    )
    if custom_message:
        reply += f"• Message: {custom_message}\n"
    await message.reply_text(reply)


async def stop_cmd(client: Client, message: Message):
    if not _is_admin(message.from_user):
        return await message.reply_text("Only admins can stop reminders.")
    if message.chat.type == enums.ChatType.PRIVATE:
        return await message.reply_text("Run /stop inside the group.")
    remove_reminder(message.chat.id)
    await message.reply_text("Reminders stopped for this group.")


async def status_cmd(client: Client, message: Message):
    reminder = get_reminder(message.chat.id)
    if not reminder:
        return await message.reply_text("No active reminders in this group.")

    times = generate_post_times(reminder["post_times"])
    lines = [
        "Reminders active:",
        f"• Days left: {reminder['days']}",
        f"• Times: {', '.join(times)} ({len(times)}x daily)",
    ]
    if reminder["custom_message"]:
        lines.append(f"• Message: {reminder['custom_message']}")
    await message.reply_text("\n".join(lines))


async def setgroup_cmd(client: Client, message: Message):
    if not _is_admin(message.from_user):
        return
    set_target_group(message.from_user.id, message.chat.id)
    await message.reply_text("This group is now your default for /post from DMs.")


async def broadcast_cmd(client: Client, message: Message):
    if not _is_admin(message.from_user):
        return await message.reply_text("Not authorized.")
    broadcast_waiting[message.from_user.id] = message.chat.id
    await message.reply_text("Send the message to broadcast in this chat (or /cancel):")


async def cancel_cmd(client: Client, message: Message):
    if message.from_user and broadcast_waiting.pop(message.from_user.id, None) is not None:
        return await message.reply_text("Broadcast cancelled.")
    await message.reply_text("Nothing to cancel.")


async def handle_broadcast_message(client: Client, message: Message):
    user = message.from_user
    if not user or broadcast_waiting.get(user.id) != message.chat.id:
        return

    broadcast_waiting.pop(user.id, None)
    status = await message.reply_text("Broadcasting...")

    sent = 0
    failed = 0
    for u in get_all_users():
        try:
            await message.copy(u["user_id"])
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await status.edit_text(f"Broadcast done. Sent: {sent}, Failed: {failed}")


async def test_cmd(client: Client, message: Message):
    user = message.from_user
    if not _is_admin(user):
        return await message.reply_text("Not authorized.")

    status = await message.reply_text("Sending test reminder...")
    target = parse_target_date(TARGET_DATE)
    days_left = max(0, (target - date.today()).days)
    voice_file = None
    try:
        voice_file = await asyncio.wait_for(generate_voice(), timeout=30)
        text = (
            f"TEST REMINDER\n{days_left} day(s) until {target.strftime('%b %d')}!\n\n"
            f"{user.mention}\n\nTime to hit the books!"
        )
        sent = await safe_send(message.chat.id, voice=voice_file, caption=text)
        if not sent:
            await status.edit_text("Test failed: could not send voice reminder.")
            return
        if await is_group(message.chat.id):
            try:
                await sent.pin(disable_notification=True)
            except Exception:
                pass
        await status.edit_text("Test done!")
    except Exception as e:
        logger.error(f"Test reminder failed: {e}")
        await status.edit_text(f"Test failed: {e}")
    finally:
        _cleanup_file(voice_file)


async def post_reminder(chat_id, remaining_days, custom_message="") -> bool:
    members = []
    try:
        async for member in app.get_chat_members(chat_id):
            u = member.user
            if u and not u.is_bot and not u.is_deleted:
                members.append(u)
    except Exception as e:
        logger.error(f"Members fetch failed for {chat_id}: {e}")
        return False

    if not members:
        logger.warning(f"No members in {chat_id}")
        return False

    target_label = parse_target_date(TARGET_DATE).strftime("%b %d")
    header = f"STUDY REMINDER!\nOnly {remaining_days} day(s) until {target_label}!\nTime to hit the books!"
    mentions = [u.mention for u in members]
    text = _build_caption(header, mentions, custom_message)

    voice_file = None
    group_sent = False
    try:
        voice_file = await asyncio.wait_for(generate_voice(), timeout=TTS_TIMEOUT)
        sent = await safe_send(chat_id, voice=voice_file, caption=text)
        if sent:
            group_sent = True
            if await is_group(chat_id):
                try:
                    await sent.pin(disable_notification=True)
                except Exception:
                    pass
    except Exception as e:
        logger.error(f"Group voice reminder failed for {chat_id}: {e}")
    finally:
        _cleanup_file(voice_file)

    started = {u["user_id"] for u in get_all_users()}
    targets = [u for u in members if u.id in started]
    if targets:
        sem = asyncio.Semaphore(DM_CONCURRENCY)

        async def _send_personal(user_obj):
            async with sem:
                pv = None
                try:
                    pv = await asyncio.wait_for(
                        generate_voice(name=user_obj.first_name), timeout=TTS_TIMEOUT
                    )
                    await safe_send(
                        user_obj.id,
                        voice=pv,
                        caption=f"{user_obj.first_name}, time to study!",
                    )
                except Exception as e:
                    logger.warning(f"Personal voice failed for {user_obj.id}: {e}")
                finally:
                    _cleanup_file(pv)

        await asyncio.gather(*(_send_personal(u) for u in targets), return_exceptions=True)

    return group_sent


async def _dispatch_reminder(r, today_str: str):
    chat_id = r["chat_id"]
    sent = await post_reminder(chat_id, r["days"], r["custom_message"] or "")
    if sent and r["last_post_date"] != today_str:
        new_days = r["days"] - 1
        if new_days <= 0:
            remove_reminder(chat_id)
        else:
            update_reminder_days(chat_id, new_days)
        update_last_post_date(chat_id, today_str)


async def scheduler_loop():
    target = parse_target_date(TARGET_DATE)
    last_posted_minute: dict[int, tuple[str, str]] = {}

    while True:
        try:
            now = datetime.now()
            today = now.date()

            if today > target:
                logger.info("Target date passed. Scheduler stopping.")
                break

            current = now.strftime("%H:%M")
            today_str = today.isoformat()
            cal_rem = max(0, (target - today).days)
            due = []

            for r in get_all_reminders():
                chat_id = r["chat_id"]
                times = generate_post_times(r["post_times"])
                if current not in times or last_posted_minute.get(chat_id) == (today_str, current):
                    continue
                if r["days"] <= 0 or cal_rem <= 0:
                    continue
                last_posted_minute[chat_id] = (today_str, current)
                logger.info(f"Posting at {current} for chat {chat_id}")
                due.append(_dispatch_reminder(r, today_str))

            if due:
                await asyncio.gather(*due, return_exceptions=True)
        except Exception as e:
            logger.error(f"Scheduler error: {e}")

        await asyncio.sleep(15)


def create_app() -> Client:
    client = Client(
        "reminder_bot",
        api_id=API_ID,
        api_hash=API_HASH,
        bot_token=BOT_TOKEN,
    )
    handlers = (
        (start_cmd, filters.command("start")),
        (post_cmd, filters.command("post")),
        (stop_cmd, filters.command("stop")),
        (status_cmd, filters.command(["status", "stats"])),
        (setgroup_cmd, filters.command("setgroup") & filters.group),
        (broadcast_cmd, filters.command("broadcast")),
        (cancel_cmd, filters.command("cancel")),
        (test_cmd, filters.command("test")),
        (handle_broadcast_message, ~filters.command(BOT_COMMANDS)),
    )
    for fn, flt in handlers:
        client.add_handler(MessageHandler(fn, flt))
    return client


async def main():
    global app
    if not API_ID or not API_HASH or not BOT_TOKEN:
        raise SystemExit("Missing API_ID, API_HASH, or BOT_TOKEN in .env")
    cleanup_cache()
    init_db()
    app = create_app()
    logger.info(f"Admins: {ADMIN_IDS} | Target: {TARGET_DATE}")

    await app.start()
    me = await app.get_me()
    logger.info(f"Bot started: @{me.username}")

    task = asyncio.create_task(scheduler_loop())
    try:
        await asyncio.Event().wait()
    finally:
        task.cancel()
        await app.stop()


if __name__ == "__main__":
    asyncio.run(main())
