import asyncio
import uuid
import logging
from datetime import datetime, timezone
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from pyrogram.errors import FloodWait
from database import db
from config import temp
from .test import CLIENT as _CLIENT_CLASS, start_clone_bot
from pyrogram.errors import FloodWait

CLIENT = _CLIENT_CLASS()

logger = logging.getLogger(__name__)

# ── In-memory schedule task registry ──────────────────────────────────────────
# sched_id -> asyncio.Task
SCHEDULE_TASKS = {}


# ══════════════════════════════════════════════════════════════════════════════
# NAMED CONNECTIONS
# ══════════════════════════════════════════════════════════════════════════════

@Client.on_message(filters.private & filters.command("addconn"))
async def add_connection(bot, message: Message):
    """Save current bot/session under a name with a type tag."""
    user_id = message.from_user.id
    args = message.text.split()
    if len(args) < 2:
        return await message.reply(
            "<b>Usage:</b> <code>/addconn name type</code>\n\n"
            "Types:\n"
            "• <code>live</code> — for live forwarding\n"
            "• <code>schedule</code> — for scheduled forwarding\n"
            "• <code>batch</code> — for batch forwarding\n"
            "• <code>all</code> — usable for any type\n\n"
            "Example: <code>/addconn main live</code>"
        )
    name = args[1].strip().lower().replace(" ", "_")
    if len(name) > 20:
        return await message.reply("Name too long. Max 20 characters.")

    conn_type = args[2].strip().lower() if len(args) >= 3 else "all"
    if conn_type not in ("live", "schedule", "batch", "all"):
        return await message.reply(
            "Invalid type. Use: <code>live</code>, <code>schedule</code>, <code>batch</code>, or <code>all</code>"
        )

    bot_data = await db.get_bot(user_id)
    if not bot_data:
        return await message.reply("No bot/session configured yet.\nUse /settings to add one first.")

    await db.save_connection(user_id, name, bot_data, conn_type=conn_type)
    kind = "🤖 Bot" if bot_data.get("is_bot") else "👤 Userbot"
    await message.reply(
        f"✅ <b>Connection saved</b>\n\n"
        f"Name: <code>{name}</code>\n"
        f"Type: <code>{conn_type}</code>\n"
        f"{kind}: @{bot_data.get('username', 'unknown')}\n\n"
        f"Use /listconn to manage."
    )


async def get_conn_for(user_id: int, conn_type: str):
    """Return list of saved connections matching a type (or 'all')."""
    conns = await db.get_all_connections(user_id)
    result = []
    async for c in conns:
        t = c.get("conn_type", "all")
        if t in (conn_type, "all"):
            result.append(c)
    return result


@Client.on_message(filters.private & filters.command("listconn"))
async def list_connections(bot, message: Message):
    """List all saved named connections."""
    user_id = message.from_user.id
    conns = await db.get_all_connections(user_id)
    conn_list = [c async for c in conns]

    if not conn_list:
        return await message.reply(
            "No saved connections.\n"
            "Use /addconn <name> to save your current bot/session."
        )

    text = "<b>📋 Saved Connections:</b>\n\n"
    buttons = []
    for c in conn_list:
        name = c["name"]
        bd = c.get("bot_data", {})
        is_bot = bd.get("is_bot", False)
        uname = bd.get("username", "unknown")
        conn_type = c.get("conn_type", "all")
        kind = "🤖 Bot" if is_bot else "👤 Userbot"
        text += f"• <code>{name}</code> — {kind} (@{uname}) | type: <code>{conn_type}</code>\n"
        buttons.append([
            InlineKeyboardButton(f"✅ Use {name}", callback_data=f"useconn#{name}#{user_id}"),
            InlineKeyboardButton(f"🗑 Delete", callback_data=f"delconn#{name}#{user_id}")
        ])

    await message.reply(text, reply_markup=InlineKeyboardMarkup(buttons))


@Client.on_message(filters.private & filters.command("useconn"))
async def use_connection(bot, message: Message):
    """Switch active bot/session to a saved connection: /useconn <name>"""
    user_id = message.from_user.id
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        return await message.reply("<b>Usage:</b> <code>/useconn name</code>")

    name = args[1].strip().lower()
    conn = await db.get_connection(user_id, name)
    if not conn:
        return await message.reply(
            f"No connection named <code>{name}</code>.\n"
            f"Use /listconn to see saved connections."
        )

    bot_data = conn["bot_data"]
    bot_data["user_id"] = user_id
    await db.remove_bot(user_id)
    await db.add_bot(bot_data)
    uname = bot_data.get("username", "unknown")
    kind = "Bot" if bot_data.get("is_bot") else "Userbot"
    await message.reply(
        f"✅ <b>Switched to:</b> <code>{name}</code>\n"
        f"{kind}: @{uname}\n\n"
        f"All forwards will now use this connection."
    )


@Client.on_message(filters.private & filters.command("delconn"))
async def del_connection(bot, message: Message):
    """Delete a saved connection: /delconn <name>"""
    user_id = message.from_user.id
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        return await message.reply("<b>Usage:</b> <code>/delconn name</code>")

    name = args[1].strip().lower()
    conn = await db.get_connection(user_id, name)
    if not conn:
        return await message.reply(f"No connection named <code>{name}</code>.")

    await db.delete_connection(user_id, name)
    await message.reply(f"🗑 Connection <code>{name}</code> deleted.")


@Client.on_callback_query(filters.regex(r'^useconn#'))
async def useconn_btn(bot, query):
    _, name, uid = query.data.split("#")
    if int(uid) != query.from_user.id:
        return await query.answer("Not your connection.", show_alert=True)
    user_id = int(uid)
    conn = await db.get_connection(user_id, name)
    if not conn:
        return await query.answer("Connection not found.", show_alert=True)
    bot_data = conn["bot_data"]
    bot_data["user_id"] = user_id
    await db.remove_bot(user_id)
    await db.add_bot(bot_data)
    await query.answer(f"Switched to: {name}", show_alert=True)
    await query.message.edit(f"✅ Now using connection: <code>{name}</code>")


@Client.on_callback_query(filters.regex(r'^delconn#'))
async def delconn_btn(bot, query):
    _, name, uid = query.data.split("#")
    if int(uid) != query.from_user.id:
        return await query.answer("Not your connection.", show_alert=True)
    await db.delete_connection(int(uid), name)
    await query.answer(f"Deleted: {name}", show_alert=True)
    await query.message.edit(f"🗑 Connection <code>{name}</code> deleted.")


# ══════════════════════════════════════════════════════════════════════════════
# SCHEDULED FORWARDING
# ══════════════════════════════════════════════════════════════════════════════

PENDING_SCHEDULE = {}  # user_id -> partial schedule data


@Client.on_message(filters.private & filters.command("schedule"))
async def schedule_cmd(bot, message: Message):
    """Guided flow to set up a scheduled forward."""
    user_id = message.from_user.id

    # Check connection
    bot_data = await db.get_bot(user_id)
    if not bot_data:
        return await message.reply("No bot/session configured. Use /settings first.")

    PENDING_SCHEDULE[user_id] = {"step": "from_id"}
    await message.reply(
        "<b>📅 Schedule Forward Setup</b>\n\n"
        "<b>Step 1/3:</b> Send the <b>source chat ID</b>\n"
        "Example: <code>-1001234567890</code>"
    )


@Client.on_message(filters.private & ~filters.command([
    "start", "fwd", "forward", "settings", "reset", "status",
    "live", "stoplive", "cancel", "addconn", "listconn", "useconn",
    "delconn", "schedule", "listschedule", "cancelschedule", "help",
    "broadcast", "resetall", "unequify"
]))
async def schedule_flow(bot, message: Message):
    """Handle multi-step schedule setup conversation."""
    user_id = message.from_user.id
    if user_id not in PENDING_SCHEDULE:
        return

    state = PENDING_SCHEDULE[user_id]
    step = state.get("step")
    text = message.text.strip() if message.text else ""

    # Step 1: from_id
    if step == "from_id":
        try:
            state["from_id"] = int(text)
        except ValueError:
            return await message.reply("Invalid chat ID. Send a numeric ID like <code>-1001234567890</code>")
        state["step"] = "to_id"
        return await message.reply(
            "<b>Step 2/3:</b> Send the <b>target chat ID</b>\n"
            "Example: <code>-1009876543210</code>"
        )

    # Step 2: to_id
    if step == "to_id":
        try:
            state["to_id"] = int(text)
        except ValueError:
            return await message.reply("Invalid chat ID.")
        state["step"] = "interval"
        return await message.reply(
            "<b>Step 3/3:</b> How often should it forward?\n\n"
            "Send interval like:\n"
            "• <code>30m</code> — every 30 minutes\n"
            "• <code>6h</code> — every 6 hours\n"
            "• <code>1d</code> — every 1 day"
        )

    # Step 3: interval — then ask start message ID
    if step == "interval":
        seconds = _parse_interval(text)
        if not seconds:
            return await message.reply(
                "Invalid format. Use <code>30m</code>, <code>6h</code>, or <code>1d</code>"
            )
        state["interval_seconds"] = seconds
        state["interval_label"] = text
        state["step"] = "start_id"
        return await message.reply(
            "<b>Start message ID:</b> Send the message ID to start forwarding from.\n\n"
            "Example: <code>1</code>\n\n"
            "It will automatically continue from where it left off each session."
        )

    # Step 4: start message ID
    if step == "start_id":
        try:
            start_id = int(text)
        except ValueError:
            return await message.reply("Invalid message ID. Send a number like <code>1</code>")

        # Create schedule
        sched_id = str(uuid.uuid4())[:8]
        sched_data = {
            "from_id": state["from_id"],
            "to_id": state["to_id"],
            "interval_seconds": state["interval_seconds"],
            "interval_label": state["interval_label"],
            "from_msg": start_id,
            "last_forwarded_id": start_id - 1,  # will resume from start_id
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.save_schedule(user_id, sched_id, sched_data)
        PENDING_SCHEDULE.pop(user_id, None)

        # Start task
        task = asyncio.create_task(
            _run_schedule(bot, user_id, sched_id, sched_data)
        )
        SCHEDULE_TASKS[sched_id] = task

        await message.reply(
            f"✅ <b>Schedule created!</b>\n\n"
            f"ID: <code>{sched_id}</code>\n"
            f"From: <code>{state['from_id']}</code>\n"
            f"To: <code>{state['to_id']}</code>\n"
            f"Start msg ID: <code>{start_id}</code>\n"
            f"Interval: every <b>{state['interval_label']}</b>\n\n"
            f"Continues from last forwarded message each run.\n"
            f"Use /listschedule to manage."
        )


def _parse_interval(text: str) -> int:
    """Parse interval string to seconds. Returns 0 on invalid."""
    text = text.strip().lower()
    try:
        if text.endswith("m"):
            return int(text[:-1]) * 60
        elif text.endswith("h"):
            return int(text[:-1]) * 3600
        elif text.endswith("d"):
            return int(text[:-1]) * 86400
    except ValueError:
        pass
    return 0


async def _run_schedule(bot, user_id: int, sched_id: str, data: dict):
    """Run a scheduled forward, always continuing from last forwarded message."""
    from_id = data["from_id"]
    to_id = data["to_id"]
    interval = data["interval_seconds"]

    # Start client once and reuse across all cycles
    bot_data = await db.get_bot(user_id)
    if not bot_data:
        logger.error(f"[Schedule {sched_id}] No bot found for user {user_id}")
        SCHEDULE_TASKS.pop(sched_id, None)
        return

    # Prefer userbot over bot token for restricted channel access
    if bot_data.get("is_bot"):
        await bot.send_message(
            user_id,
            f"⚠️ <b>Schedule</b> [<code>{sched_id}</code>]\n"
            f"Active connection is a bot token — cannot read restricted channels.\n"
            f"Add a userbot session via /settings or /addconn and use /useconn."
        )

    try:
        client = await start_clone_bot(CLIENT.client(bot_data))
    except Exception as e:
        logger.error(f"[Schedule {sched_id}] Client start error: {e}")
        await bot.send_message(user_id, f"❌ Schedule [<code>{sched_id}</code>] failed to start client: <code>{e}</code>")
        SCHEDULE_TASKS.pop(sched_id, None)
        return

    try:
        while sched_id in SCHEDULE_TASKS:
            forwarded = 0
            failed = 0
            try:
                # Reload from DB to get latest last_forwarded_id
                fresh = await db.sched.find_one({"sched_id": sched_id})
                if fresh:
                    data = fresh

                resume_from = data.get("last_forwarded_id", data.get("from_msg", 1) - 1) + 1

                # Get latest message ID in source chat
                latest_id = resume_from - 1
                async for msg in client.get_chat_history(from_id, limit=1):
                    latest_id = msg.id

                if resume_from > latest_id:
                    await bot.send_message(
                        user_id,
                        f"📅 <b>Schedule</b> [<code>{sched_id}</code>] — No new messages. Next check in <b>{data['interval_label']}</b>"
                    )
                else:
                    for msg_id in range(resume_from, latest_id + 1):
                        if sched_id not in SCHEDULE_TASKS:
                            break
                        try:
                            await client.copy_message(
                                chat_id=to_id,
                                from_chat_id=from_id,
                                message_id=msg_id
                            )
                            forwarded += 1
                            await db.save_schedule(user_id, sched_id, {**data, "last_forwarded_id": msg_id})
                            await asyncio.sleep(0.5)
                        except FloodWait as e:
                            await bot.send_message(
                                user_id,
                                f"⚠️ <b>Schedule FloodWait</b> [<code>{sched_id}</code>]\n"
                                f"Sleeping {e.value}s. Progress saved at msg {msg_id}."
                            )
                            await asyncio.sleep(e.value)
                            try:
                                await client.copy_message(chat_id=to_id, from_chat_id=from_id, message_id=msg_id)
                                forwarded += 1
                                await db.save_schedule(user_id, sched_id, {**data, "last_forwarded_id": msg_id})
                            except Exception as retry_e:
                                logger.error(f"[Schedule {sched_id}] Retry failed msg {msg_id}: {retry_e}")
                                failed += 1
                        except Exception as e:
                            err_str = str(e).lower()
                            fatal_keywords = [
                                "copyright", "banned", "blocked", "channel_private",
                                "chat_write_forbidden", "user_banned_in_channel",
                                "chat_admin_required", "forbidden", "not accessible",
                                "channelprivate", "chatwriteforbidden", "userbannedinchannel"
                            ]
                            if any(k in err_str for k in fatal_keywords):
                                logger.error(f"[Schedule {sched_id}] Fatal error: {e}")
                                await bot.send_message(
                                    user_id,
                                    f"🚫 <b>Schedule Stopped</b> [<code>{sched_id}</code>]\n\n"
                                    f"From: <code>{from_id}</code> → <code>{to_id}</code>\n\n"
                                    f"<b>Reason:</b> <code>{e}</code>\n\n"
                                    f"Channel may be blocked, copyright struck, or bot lost access.\n"
                                    f"Schedule has been removed."
                                )
                                await _cancel_schedule(sched_id)
                                return
                            logger.error(f"[Schedule {sched_id}] msg {msg_id} error: {e}")
                            failed += 1

                    await bot.send_message(
                        user_id,
                        f"✅ <b>Schedule Run Complete</b> [<code>{sched_id}</code>]\n"
                        f"Forwarded: {forwarded} | Failed: {failed}\n"
                        f"Last msg ID: <code>{latest_id}</code>\n"
                        f"Next run in: <b>{data['interval_label']}</b>"
                    )

            except FloodWait as e:
                await asyncio.sleep(e.value)
            except Exception as e:
                err_str = str(e).lower()
                fatal_keywords = [
                    "copyright", "banned", "blocked", "channel_private",
                    "chat_write_forbidden", "user_banned_in_channel",
                    "chat_admin_required", "forbidden", "not accessible",
                    "channelprivate", "chatwriteforbidden", "userbannedinchannel"
                ]
                if any(k in err_str for k in fatal_keywords):
                    logger.error(f"[Schedule {sched_id}] Fatal outer error: {e}")
                    await bot.send_message(
                        user_id,
                        f"🚫 <b>Schedule Stopped</b> [<code>{sched_id}</code>]\n\n"
                        f"From: <code>{from_id}</code> → <code>{to_id}</code>\n\n"
                        f"<b>Reason:</b> <code>{e}</code>\n\n"
                        f"Channel may be blocked, copyright struck, or bot lost access.\n"
                        f"Schedule has been removed."
                    )
                    await _cancel_schedule(sched_id)
                    return
                logger.error(f"[Schedule {sched_id}] Run error: {e}")
                await bot.send_message(user_id, f"⚠️ Schedule [<code>{sched_id}</code>] error: <code>{e}</code>")

            # Wait for next interval
            await asyncio.sleep(interval)

    finally:
        try:
            await client.stop()
        except Exception:
            pass
        SCHEDULE_TASKS.pop(sched_id, None)


@Client.on_message(filters.private & filters.command("listschedule"))
async def list_schedules(bot, message: Message):
    """List all active schedules for the user."""
    user_id = message.from_user.id
    scheds = await db.get_all_schedules(user_id)
    sched_list = [s async for s in scheds]

    if not sched_list:
        return await message.reply(
            "No active schedules.\n"
            "Use /schedule to create one."
        )

    text = "<b>📅 Active Schedules:</b>\n\n"
    buttons = []
    for s in sched_list:
        sid = s["sched_id"]
        running = "🟢" if sid in SCHEDULE_TASKS else "🔴"
        last = s.get("last_forwarded_id", s.get("from_msg", 1) - 1)
        text += (
            f"{running} <code>{sid}</code>\n"
            f"  {s['from_id']} → {s['to_id']}\n"
            f"  Every {s['interval_label']} | Last msg: <code>{last}</code>\n\n"
        )
        buttons.append([InlineKeyboardButton(
            f"❌ Cancel {sid}", callback_data=f"cancelsched#{sid}#{user_id}"
        )])

    await message.reply(text, reply_markup=InlineKeyboardMarkup(buttons))


@Client.on_message(filters.private & filters.command("cancelschedule"))
async def cancel_schedule_cmd(bot, message: Message):
    """Cancel a schedule: /cancelschedule <sched_id>"""
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        return await message.reply("<b>Usage:</b> <code>/cancelschedule sched_id</code>")
    sched_id = args[1].strip()
    await _cancel_schedule(sched_id)
    await message.reply(f"❌ Schedule <code>{sched_id}</code> cancelled.")


@Client.on_callback_query(filters.regex(r'^cancelsched#'))
async def cancelsched_btn(bot, query):
    _, sched_id, uid = query.data.split("#")
    if int(uid) != query.from_user.id:
        return await query.answer("Not your schedule.", show_alert=True)
    await _cancel_schedule(sched_id)
    await query.answer("Cancelled.", show_alert=True)
    await query.message.edit(f"❌ Schedule <code>{sched_id}</code> cancelled.")


async def _cancel_schedule(sched_id: str):
    task = SCHEDULE_TASKS.pop(sched_id, None)
    if task:
        task.cancel()
    await db.delete_schedule(sched_id)


# ── Restore schedules on startup ───────────────────────────────────────────────

async def restore_schedules(bot):
    """Called on startup — restores all saved schedules from DB."""
    try:
        scheds = await db.get_all_schedules()
        count = 0
        async for s in scheds:
            sched_id = s["sched_id"]
            user_id = s["user_id"]
            if sched_id in SCHEDULE_TASKS:
                continue
            task = asyncio.create_task(_run_schedule(bot, user_id, sched_id, s))
            SCHEDULE_TASKS[sched_id] = task
            count += 1
        if count:
            logger.info(f"[AutoRestart] Restored {count} schedule(s) from DB.")
    except Exception as e:
        logger.error(f"[AutoRestart] restore_schedules error: {e}")