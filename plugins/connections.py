import asyncio
import uuid
import logging
from datetime import datetime, timezone
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from pyrogram.errors import FloodWait
from database import db
from config import temp
from .test import CLIENT, start_clone_bot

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
        "<b>Step 1/4:</b> Send the <b>source chat ID</b>\n"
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
            "<b>Step 2/4:</b> Send the <b>target chat ID</b>\n"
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
            "<b>Step 3/4:</b> How often should it forward?\n\n"
            "Send interval like:\n"
            "• <code>30m</code> — every 30 minutes\n"
            "• <code>6h</code> — every 6 hours\n"
            "• <code>1d</code> — every 1 day"
        )

    # Step 3: interval
    if step == "interval":
        seconds = _parse_interval(text)
        if not seconds:
            return await message.reply(
                "Invalid format. Use <code>30m</code>, <code>6h</code>, or <code>1d</code>"
            )
        state["interval_seconds"] = seconds
        state["interval_label"] = text
        state["step"] = "msg_range"
        return await message.reply(
            "<b>Step 4/4:</b> Send message range to forward\n\n"
            "Format: <code>start_id end_id</code>\n"
            "Example: <code>1 500</code>\n\n"
            "Or send <code>all</code> to forward all messages from that chat."
        )

    # Step 4: message range
    if step == "msg_range":
        if text.lower() == "all":
            state["from_msg"] = 1
            state["to_msg"] = 0  # 0 = all
        else:
            parts = text.split()
            if len(parts) != 2:
                return await message.reply("Send two numbers: <code>start_id end_id</code> or <code>all</code>")
            try:
                state["from_msg"] = int(parts[0])
                state["to_msg"] = int(parts[1])
            except ValueError:
                return await message.reply("Invalid message IDs.")

        # Create schedule
        sched_id = str(uuid.uuid4())[:8]
        sched_data = {
            "from_id": state["from_id"],
            "to_id": state["to_id"],
            "interval_seconds": state["interval_seconds"],
            "interval_label": state["interval_label"],
            "from_msg": state["from_msg"],
            "to_msg": state["to_msg"],
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.save_schedule(user_id, sched_id, sched_data)
        PENDING_SCHEDULE.pop(user_id, None)

        # Start task
        task = asyncio.create_task(
            _run_schedule(bot, user_id, sched_id, sched_data)
        )
        SCHEDULE_TASKS[sched_id] = task

        range_str = "all messages" if state["to_msg"] == 0 else f"msgs {state['from_msg']}–{state['to_msg']}"
        await message.reply(
            f"✅ <b>Schedule created!</b>\n\n"
            f"ID: <code>{sched_id}</code>\n"
            f"From: <code>{state['from_id']}</code>\n"
            f"To: <code>{state['to_id']}</code>\n"
            f"Interval: every <b>{state['interval_label']}</b>\n"
            f"Range: {range_str}\n\n"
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
    """Run a scheduled forward repeatedly at the given interval, resuming from last position."""
    from_id = data["from_id"]
    to_id = data["to_id"]
    interval = data["interval_seconds"]
    from_msg = data.get("from_msg", 1)
    to_msg = data.get("to_msg", 0)

    while sched_id in SCHEDULE_TASKS:
        bot_data = await db.get_bot(user_id)
        if not bot_data:
            logger.error(f"[Schedule {sched_id}] No bot found for user {user_id}")
            break

        try:
            client = await start_clone_bot(CLIENT.client(bot_data))
        except Exception as e:
            logger.error(f"[Schedule {sched_id}] Client start error: {e}")
            await asyncio.sleep(60)
            continue

        forwarded = 0
        failed = 0
        try:
            # Reload data fresh from DB to get latest last_forwarded_id
            fresh = await db.sched.find_one({"sched_id": sched_id})
            if fresh:
                data = fresh

            # Resume from where we left off
            resume_from = data.get("last_forwarded_id", from_msg - 1) + 1

            if to_msg == 0:
                async for msg in client.get_chat_history(from_id, limit=1):
                    to_msg = msg.id

            if resume_from > to_msg:
                # Completed full range — reset for next cycle
                resume_from = from_msg
                await db.save_schedule(user_id, sched_id, {**data, "last_forwarded_id": from_msg - 1})

            for msg_id in range(resume_from, to_msg + 1):
                if sched_id not in SCHEDULE_TASKS:
                    break
                try:
                    await client.copy_message(
                        chat_id=to_id,
                        from_chat_id=from_id,
                        message_id=msg_id
                    )
                    forwarded += 1
                    # Save progress after every message
                    await db.save_schedule(user_id, sched_id, {**data, "last_forwarded_id": msg_id})
                    await asyncio.sleep(0.5)
                except FloodWait as e:
                    await bot.send_message(
                        user_id,
                        f"⚠️ <b>Schedule FloodWait</b> [<code>{sched_id}</code>]\n"
                        f"Sleeping {e.value}s. Progress saved — will resume from msg {msg_id}."
                    )
                    await asyncio.sleep(e.value)
                    # Retry same message
                    try:
                        await client.copy_message(chat_id=to_id, from_chat_id=from_id, message_id=msg_id)
                        forwarded += 1
                        await db.save_schedule(user_id, sched_id, {**data, "last_forwarded_id": msg_id})
                    except Exception:
                        failed += 1
                except Exception:
                    failed += 1

            await bot.send_message(
                user_id,
                f"✅ <b>Schedule Run Complete</b> [<code>{sched_id}</code>]\n"
                f"Forwarded: {forwarded} | Failed: {failed}\n"
                f"Next run in: <b>{data['interval_label']}</b>"
            )
        except Exception as e:
            logger.error(f"[Schedule {sched_id}] Run error: {e}")
        finally:
            try:
                await client.stop()
            except Exception:
                pass

        await asyncio.sleep(interval)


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
        range_str = "all" if s.get("to_msg") == 0 else f"{s.get('from_msg')}–{s.get('to_msg')}"
        text += (
            f"{running} <code>{sid}</code>\n"
            f"  {s['from_id']} → {s['to_id']}\n"
            f"  Every {s['interval_label']} | Range: {range_str}\n\n"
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
        