import asyncio
import logging
import os
from datetime import datetime, date

from hydrogram import Client, filters, enums
from hydrogram.types import Message
from hydrogram.errors import FloodWait

from config import API_ID, API_HASH, BOT_TOKEN, ADMIN_IDS, TARGET_DATE
from database import (
    init_db,
    add_user,
    add_group,
    set_reminder,
    get_reminder,
    get_all_reminders,
    remove_reminder,
    update_reminder_days,
    update_last_post_date,
    get_all_users,
    set_target_group,
    get_target_group,
)
from voice import generate_voice

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

app = Client(
    "reminder_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
)


def generate_post_times(times_per_day):
    if times_per_day <= 1:
        return ["12:00"]
    interval = 24 // times_per_day
    return [f"{h:02d}:00" for h in range(0, 24, interval)][:times_per_day]


async def safe_send(chat_id, voice=None, caption=None):
    try:
        if voice:
            return await app.send_voice(chat_id, voice, caption=caption)
    except FloodWait as e:
        logger.warning(f"Flood wait {e.value}s for {chat_id}")
        await asyncio.sleep(e.value)
        return await safe_send(chat_id, voice=voice, caption=caption)
    except Exception as e:
        logger.error(f"Send failed for {chat_id}: {e}")
    return None


async def is_group(chat_id):
    try:
        chat = await app.get_chat(chat_id)
        return chat.type in (enums.ChatType.GROUP, enums.ChatType.SUPERGROUP)
    except Exception:
        return False


@app.on_message(filters.command("start"))
async def start_cmd(client: Client, message: Message):
    user = message.from_user
    add_user(user.id, user.first_name, user.username)
    text = (
        f"Hey {user.first_name}! 👋\n\n"
        f"I'm a study reminder bot for your group.\n\n"
        f"Commands:\n"
        f"• /post <start_month> <end_day> <times_per_day> [message]\n"
        f"  e.g. /post 5 2 3 — May 1 to Jun 2, 3x daily\n"
        f"• /stop — Stop reminders in the group\n"
        f"• /status or /stats — Check reminder status\n"
        f"• /setgroup — Save this group for /post from DMs\n"
        f"• /broadcast — (Admin) broadcast to all users\n\n"
        f"I'll send voice reminders and @mention everyone!"
    )
    await message.reply_text(text)


@app.on_message(filters.command("post"))
async def post_cmd(client: Client, message: Message):
    user = message.from_user
    chat = message.chat

    is_dm = chat.type == enums.ChatType.PRIVATE
    target_group_id = None

    if is_dm:
        if not user or user.id not in ADMIN_IDS:
            return await message.reply_text("Only admins can use /post in DMs.")
        target_group_id = get_target_group(user.id)
        if not target_group_id:
            return await message.reply_text(
                "No group set. Use /setgroup in the target group first."
            )
        group_chat = await app.get_chat(target_group_id)
        chat = group_chat
    else:
        add_group(chat.id, chat.title)

    try:
        start_month = int(message.command[1])
        end_day = int(message.command[2])
        times_per_day = int(message.command[3])
    except (IndexError, ValueError):
        await message.reply_text(
            "Usage: /post <start_month> <end_day> <times_per_day> [message]\n"
            "e.g. /post 5 2 3 — May 1 until Jun 2, 3x daily"
        )
        return

    custom_message = " ".join(message.command[4:]) if len(message.command) > 4 else ""

    if not (1 <= start_month <= 12):
        return await message.reply_text("Start month must be 1-12.")
    if not (1 <= end_day <= 31):
        return await message.reply_text("End day must be 1-31.")
    if not (1 <= times_per_day <= 24):
        return await message.reply_text("Times per day must be 1-24.")

    year = date.today().year
    try:
        start_date = date(year, start_month, 1)
        end_date = date(year, 6, end_day)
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
        f"✅ Reminders set for {group_name}!\n"
        f"• {start_date} → {end_date} ({remaining} days)\n"
        f"• {', '.join(post_times)} • {times_per_day}x daily\n"
    )
    if custom_message:
        reply += f"• Message: {custom_message}\n"
    reply += "📢 I'll @mention everyone + voice!"
    await message.reply_text(reply)


@app.on_message(filters.command("stop"))
async def stop_cmd(client: Client, message: Message):
    remove_reminder(message.chat.id)
    await message.reply_text("✅ Reminders stopped for this group.")


@app.on_message(filters.command(["status", "stats"]))
async def status_cmd(client: Client, message: Message):
    reminder = get_reminder(message.chat.id)
    if not reminder:
        return await message.reply_text("No active reminders in this group.")

    times = generate_post_times(reminder["post_times"])
    await message.reply_text(
        f"📊 Reminders active:\n"
        f"• Days left: {reminder['days']}\n"
        f"• Times: {', '.join(times)} ({reminder['post_times']}x daily)"
    )


@app.on_message(filters.command("setgroup") & filters.group)
async def setgroup_cmd(client: Client, message: Message):
    user = message.from_user
    if not user or user.id not in ADMIN_IDS:
        return
    set_target_group(user.id, message.chat.id)
    await message.reply_text("✅ This group is now your default for /post from DMs.")


broadcast_waiting = set()


@app.on_message(filters.command("broadcast"))
async def broadcast_cmd(client: Client, message: Message):
    user = message.from_user
    if not user or user.id not in ADMIN_IDS:
        return await message.reply_text("Not authorized.")

    broadcast_waiting.add(user.id)
    await message.reply_text("Send me the message to broadcast:")


BOT_COMMANDS = ["start", "post", "stop", "status", "stats", "setgroup", "broadcast", "test"]


@app.on_message(~filters.command(BOT_COMMANDS))
async def handle_broadcast_message(client: Client, message: Message):
    user = message.from_user
    if not user or user.id not in broadcast_waiting:
        return

    broadcast_waiting.discard(user.id)
    status = await message.reply_text("Broadcasting... 📤")

    users = get_all_users()
    sent = 0
    failed = 0
    for u in users:
        try:
            await message.copy(u["user_id"])
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await status.edit_text(f"📢 Broadcast done. Sent: {sent}, Failed: {failed}")


@app.on_message(filters.command("test"))
async def test_cmd(client: Client, message: Message):
    user = message.from_user
    if not user or user.id not in ADMIN_IDS:
        return await message.reply_text("Not authorized.")

    status = await message.reply_text("Sending test reminder... 📤")
    target = datetime.strptime(TARGET_DATE, "%Y-%m-%d").date()
    days_left = (target - date.today()).days

    voice_file = await generate_voice()
    text = f"📚 TEST REMINDER 📚\n{days_left} day(s) until June 2!\n\n{user.mention}\n\nTime to hit the books! 🎯"

    sent = await safe_send(message.chat.id, voice=voice_file, caption=text)
    if sent and await is_group(message.chat.id):
        try:
            await sent.pin(disable_notification=True)
        except Exception:
            pass

    try:
        os.remove(voice_file)
    except OSError:
        pass
    await status.edit_text("✅ Test done!")


async def post_reminder(chat_id, remaining_days, custom_message=""):
    members = []
    try:
        async for member in app.get_chat_members(chat_id):
            u = member.user
            if u and not u.is_bot and not u.is_deleted:
                members.append(u)
    except Exception as e:
        logger.error(f"Members fetch failed for {chat_id}: {e}")
        return

    if not members:
        return logger.warning(f"No members in {chat_id}")

    mentions = " ".join(u.mention for u in members)
    voice_file = await generate_voice()
    text = f"📚 STUDY REMINDER! 📚\nOnly {remaining_days} day(s) until June 2!\n\n{mentions}\n\nTime to hit the books! 🎯"
    if custom_message:
        text += f"\n\n💬 {custom_message}"

    sent = await safe_send(chat_id, voice=voice_file, caption=text)
    if sent and await is_group(chat_id):
        try:
            await sent.pin(disable_notification=True)
        except Exception:
            pass

    try:
        os.remove(voice_file)
    except OSError:
        pass

    started = {u["user_id"] for u in get_all_users()}
    for user_obj in members:
        if user_obj.id in started:
            pv = await generate_voice(name=user_obj.first_name)
            await safe_send(
                user_obj.id,
                voice=pv,
                caption=f"{user_obj.first_name}, time to study! 💪",
            )
            try:
                os.remove(pv)
            except OSError:
                pass
            await asyncio.sleep(0.5)


async def scheduler_loop():
    target = datetime.strptime(TARGET_DATE, "%Y-%m-%d").date()
    last_posted_minute = {}

    while True:
        now = datetime.now()
        today = now.date()

        if today > target:
            logger.info("Target date passed. Scheduler stopping.")
            break

        current = now.strftime("%H:%M")
        today_str = today.isoformat()
        cal_rem = max(0, (target - today).days)
        reminders = get_all_reminders()

        for r in reminders:
            chat_id = r["chat_id"]
            times = generate_post_times(r["post_times"])
            if current not in times or last_posted_minute.get(chat_id) == (today_str, current):
                continue

            if r["days"] <= 0 or cal_rem <= 0:
                continue

            last_posted_minute[chat_id] = (today_str, current)
            logger.info(f"Posting at {current} for chat {chat_id}")
            await post_reminder(chat_id, r["days"], r["custom_message"] or "")

            if r["last_post_date"] != today_str:
                new_days = r["days"] - 1
                if new_days <= 0:
                    remove_reminder(chat_id)
                else:
                    update_reminder_days(chat_id, new_days)
                update_last_post_date(chat_id, today_str)

        await asyncio.sleep(15)


async def main():
    init_db()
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
