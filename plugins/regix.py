import os
import sys 
import math
import time
import asyncio 
import logging
from .utils import STS
from database import db 
from .test import CLIENT , start_clone_bot
from config import Config, temp
from translation import Translation
from pyrogram import Client, filters 
#from pyropatch.utils import unpack_new_file_id
from pyrogram.errors import FloodWait, MessageNotModified, RPCError
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery, Message 

CLIENT = CLIENT()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
TEXT = Translation.TEXT

@Client.on_callback_query(filters.regex(r'^start_public'))
async def pub_(bot, message):
    user = message.from_user.id
    frwd_id = message.data.split("_")[2]
    temp.CANCEL[frwd_id] = False
    active_tasks = temp.lock.get(user, [])
    if len(active_tasks) >= 3:
      return await message.answer("Max 3 concurrent forwards running. Cancel one first.", show_alert=True)
    sts = STS(frwd_id)
    if not sts.verify():
      await message.answer("your are clicking on my old button", show_alert=True)
      return await message.message.delete()
    i = sts.get(full=True)
    if i.TO in temp.IS_FRWD_CHAT:
      return await message.answer("In Target chat a task is progressing. please wait until task complete", show_alert=True)
    m = await msg_edit(message.message, "<code>verifying your data's, please wait.</code>")
    _bot, caption, forward_tag, data, protect, button = await sts.get_data(user)
    if not _bot:
      return await msg_edit(m, "<code>You didn't added any bot. Please add a bot using /settings !</code>", wait=True)
    try:
      client = await start_clone_bot(CLIENT.client(_bot))
    except Exception as e:  
      return await m.edit(e)
    await msg_edit(m, "<code>processing..</code>")
    try: 
       # Just check if we can access messages. If continuous, limit might be huge.
       await client.get_messages(sts.get("FROM"), 1)
    except:
       await msg_edit(m, f"**Source chat may be a private channel / group. Use userbot (user must be member over there) or  if Make Your [Bot](t.me/{_bot['username']}) an admin over there**", retry_btn(frwd_id), True)
       return await stop(client, user, frwd_id)
    try:
       k = await client.send_message(i.TO, "Testing")
       await k.delete()
    except:
       await msg_edit(m, f"**Please Make Your [UserBot / Bot](t.me/{_bot['username']}) Admin In Target Channel With Full Permissions**", retry_btn(frwd_id), True)
       return await stop(client, user, frwd_id)
    temp.forwardings += 1
    await db.add_frwd(user)
    await send(client, user, "<b>ғᴏʀᴡᴀʀᴅɪɴɢ sᴛᴀʀᴛᴇᴅ <a href=https://t.me/dev_gagan>Dev Gagan</a></b>")
    sts.add(time=True)
    sleep = 0.3 if _bot['is_bot'] else 0.5
    await msg_edit(m, "<code>Processing...</code>") 
    temp.IS_FRWD_CHAT.append(i.TO)
    if user not in temp.lock:
        temp.lock[user] = []
    temp.lock[user].append(frwd_id)
    if True:
        try:
          MSG = []
          pling=0
          await edit(m, 'Progressing', 10, sts)
          print(f"Starting Forwarding Process... From :{sts.get('FROM')} To: {sts.get('TO')} Totel: {sts.get('limit')} stats : {sts.get('skip')})")

          # Use getattr to safely check for 'continuous' attribute since old STS objects might not have it
          is_continuous = getattr(sts, 'continuous', False)

          async for message in client.iter_messages(
            client,
            chat_id=sts.get('FROM'), 
            limit=int(sts.get('limit')), 
            offset=int(sts.get('skip')) if sts.get('skip') else 0,
            continuous=is_continuous
            ):
                if await is_cancelled(client, user, m, sts):
                   return
                if pling %20 == 0: 
                   await edit(m, 'Progressing', 10, sts)
                pling += 1
                sts.add('fetched')
                if message == "DUPLICATE":
                   sts.add('duplicate')
                   continue 
                elif message == "FILTERED":
                   sts.add('filtered')
                   continue 
                if message.empty or message.service:
                   sts.add('deleted')
                   continue
                if forward_tag:
                   MSG.append(message.id)
                   notcompleted = len(MSG)
                   completed = sts.get('total') - sts.get('fetched')
                   if ( notcompleted >= 100 
                        or completed <= 100): 
                      await forward(client, MSG, m, sts, protect)
                      sts.add('total_files', notcompleted)
                      await asyncio.sleep(1)
                      MSG = []
                else:
                   new_caption = custom_caption(message, caption)
                   details = {"msg_id": message.id, "media": media(message), "caption": new_caption, 'button': button, "protect": protect}
                   await copy(client, details, m, sts)
                   sts.add('total_files')
                   await asyncio.sleep(sleep) 
        except Exception as e:
            await msg_edit(m, f'<b>ERROR:</b>\n<code>{e}</code>', wait=True)
            temp.IS_FRWD_CHAT.remove(sts.TO)
            return await stop(client, user, frwd_id)
        temp.IS_FRWD_CHAT.remove(sts.TO)
        await send(client, user, "<b>🎉 ғᴏʀᴡᴀᴅɪɴɢ ᴄᴏᴍᴘʟᴇᴛᴇᴅ 🥀 <a href=https://t.me/dev_gagan>SUPPORT</a>🥀</b>")
        await edit(m, 'Completed', "completed", sts) 
        await stop(client, user, frwd_id)
            
async def copy(bot, msg, m, sts):
   try:
     await bot.copy_message(
           chat_id=sts.get('TO'),
           from_chat_id=sts.get('FROM'),
           message_id=msg.get("msg_id"),
           caption=msg.get("caption"),
           reply_markup=msg.get('button'),
           protect_content=msg.get("protect"))
   except FloodWait as e:
     await edit(m, 'Progressing', e.value, sts)
     await asyncio.sleep(e.value)
     await edit(m, 'Progressing', 10, sts)
     await copy(bot, msg, m, sts)
   except Exception as e:
     print(f"Failed to copy message {msg.get('msg_id')}: {e}")
     sts.add('deleted')
        
async def forward(bot, msg, m, sts, protect):
   try:                             
     await bot.forward_messages(
           chat_id=sts.get('TO'),
           from_chat_id=sts.get('FROM'), 
           protect_content=protect,
           message_ids=msg)
   except FloodWait as e:
     await edit(m, 'Progressing', e.value, sts)
     await asyncio.sleep(e.value)
     await edit(m, 'Progressing', 10, sts)
     await forward(bot, msg, m, sts, protect)
   except Exception as e:
      print(f"Failed to forward messages {msg}: {e}")
      sts.add('deleted')

PROGRESS = """
📈 Percetage: {0} %

♻️ Feched: {1}

♻️ Fowarded: {2}

♻️ Remaining: {3}

♻️ Stataus: {4}

⏳️ ETA: {5}
"""

async def msg_edit(msg, text, button=None, wait=None):
    try:
        return await msg.edit(text, reply_markup=button)
    except MessageNotModified:
        pass 
    except FloodWait as e:
        if wait:
           await asyncio.sleep(e.value)
           return await msg_edit(msg, text, button, wait)
        
async def edit(msg, title, status, sts):
   i = sts.get(full=True)
   status = 'Forwarding' if status == 10 else f"Sleeping {status} s" if str(status).isnumeric() else status
   # Handle division by zero if total is 0 (which happens if infinite/continuous without known total)
   total = float(i.total) if float(i.total) > 0 else 1.0
   percentage = "{:.0f}".format(float(i.fetched)*100/total)
   
   now = time.time()
   diff = int(now - i.start)
   speed = sts.divide(i.fetched, diff)
   elapsed_time = round(diff) * 1000
   time_to_completion = round(sts.divide(i.total - i.fetched, int(speed))) * 1000
   estimated_total_time = elapsed_time + time_to_completion  
   progress = "◉{0}{1}".format(
       ''.join(["◉" for i in range(math.floor(int(percentage) / 10))]),
       ''.join(["◎" for i in range(10 - math.floor(int(percentage) / 10))]))
   button =  [[InlineKeyboardButton(title, f'fwrdstatus#{status}#{estimated_total_time}#{percentage}#{i.id}')]]
   estimated_total_time = TimeFormatter(milliseconds=estimated_total_time)
   estimated_total_time = estimated_total_time if estimated_total_time != '' else '0 s'

   text = TEXT.format(i.fetched, i.total_files, i.duplicate, i.deleted, i.skip, status, percentage, estimated_total_time, progress)
   if status in ["cancelled", "completed"]:
      button.append(
         [InlineKeyboardButton('Support', url='https://t.me/dev_gagan'),
         InlineKeyboardButton('Updates', url='https://t.me/dev_gagan')]
         )
   else:
      button.append([InlineKeyboardButton('• ᴄᴀɴᴄᴇʟ', f'terminate_frwd#{i.id}')])
   await msg_edit(msg, text, InlineKeyboardMarkup(button))
   
async def is_cancelled(client, user, msg, sts):
   frwd_id = sts.id
   if temp.CANCEL.get(frwd_id)==True:
      if sts.TO in temp.IS_FRWD_CHAT:
         temp.IS_FRWD_CHAT.remove(sts.TO)
      await edit(msg, "Cancelled", "completed", sts)
      await send(client, user, "<b>❌ Forwarding Process Cancelled</b>")
      await stop(client, user, frwd_id)
      return True 
   return False 

async def stop(client, user, frwd_id=None):
   try:
     await client.stop()
   except:
     pass 
   await db.rmve_frwd(user)
   temp.forwardings -= 1
   if frwd_id and user in temp.lock:
       try:
           temp.lock[user].remove(frwd_id)
       except ValueError:
           pass
   if frwd_id:
       temp.CANCEL.pop(frwd_id, None)
    
async def send(bot, user, text):
   try:
      await bot.send_message(user, text=text)
   except:
      pass 
     
def custom_caption(msg, caption):
  if msg.media:
    if (msg.video or msg.document or msg.audio or msg.photo):
      media = getattr(msg, msg.media.value, None)
      if media:
        file_name = getattr(media, 'file_name', '')
        file_size = getattr(media, 'file_size', '')
        fcaption = getattr(msg, 'caption', '')
        if fcaption:
          fcaption = fcaption.html
        if caption:
          return caption.format(filename=file_name, size=get_size(file_size), caption=fcaption)
        return fcaption
  return None

def get_size(size):
  units = ["Bytes", "KB", "MB", "GB", "TB", "PB", "EB"]
  size = float(size)
  i = 0
  while size >= 1024.0 and i < len(units):
     i += 1
     size /= 1024.0
  return "%.2f %s" % (size, units[i]) 

def media(msg):
  if msg.media:
     media = getattr(msg, msg.media.value, None)
     if media:
        return getattr(media, 'file_id', None)
  return None 

def TimeFormatter(milliseconds: int) -> str:
    seconds, milliseconds = divmod(int(milliseconds), 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    tmp = ((str(days) + "d, ") if days else "") + \
        ((str(hours) + "h, ") if hours else "") + \
        ((str(minutes) + "m, ") if minutes else "") + \
        ((str(seconds) + "s, ") if seconds else "") + \
        ((str(milliseconds) + "ms, ") if milliseconds else "")
    return tmp[:-2]

def retry_btn(id):
    return InlineKeyboardMarkup([[InlineKeyboardButton('♻️ RETRY ♻️', f"start_public_{id}")]])

@Client.on_callback_query(filters.regex(r'^terminate_frwd'))
async def terminate_frwding(bot, m):
    # callback_data = "terminate_frwd#{frwd_id}"
    parts = m.data.split("#")
    if len(parts) > 1:
        frwd_id = parts[1]
        temp.CANCEL[frwd_id] = True
    else:
        # fallback: cancel all tasks for user
        user_id = m.from_user.id
        for fid in temp.lock.get(user_id, []):
            temp.CANCEL[fid] = True
    await m.answer("Forwarding cancelled !", show_alert=True)
          
@Client.on_callback_query(filters.regex(r'^fwrdstatus'))
async def status_msg(bot, msg):
    _, status, est_time, percentage, frwd_id = msg.data.split("#")
    sts = STS(frwd_id)
    if not sts.verify():
       fetched, forwarded, remaining = 0
    else:
       fetched, forwarded = sts.get('fetched'), sts.get('total_files')
       remaining = fetched - forwarded 
    est_time = TimeFormatter(milliseconds=est_time)
    est_time = est_time if (est_time != '' or status not in ['completed', 'cancelled']) else '0 s'
    return await msg.answer(PROGRESS.format(percentage, fetched, forwarded, remaining, status, est_time), show_alert=True)
                  
@Client.on_callback_query(filters.regex(r'^close_btn$'))
async def close(bot, update):
    await update.answer()
    await update.message.delete()



# ─── LIVE FORWARD ────────────────────────────────────────────────────────────

async def _live_watcher(client, from_id, to_id, user_id, notify_bot, auto_restart=False):
    """Watches from_id for new messages and copies them to to_id (no forward tag)."""
    key = (from_id, to_id)
    last_id = 0
    flood_notified = False

    # Seed last_id with current latest message
    try:
        async for msg in client.get_chat_history(from_id, limit=1):
            last_id = msg.id
    except Exception:
        last_id = 0

    while key in temp.LIVE_WATCHERS:
        await asyncio.sleep(3)
        try:
            new_msgs = []
            async for msg in client.get_chat_history(from_id, limit=50):
                if msg.id <= last_id:
                    break
                if msg.empty or msg.service:
                    continue
                new_msgs.append(msg)

            # Process in chronological order
            for msg in reversed(new_msgs):
                if key not in temp.LIVE_WATCHERS:
                    break
                try:
                    await client.copy_message(
                        chat_id=to_id,
                        from_chat_id=from_id,
                        message_id=msg.id
                    )
                    last_id = max(last_id, msg.id)
                    flood_notified = False
                    await asyncio.sleep(0.5)
                except FloodWait as e:
                    wait = e.value
                    logger.warning(f"[LiveFwd] FloodWait {wait}s on msg {msg.id}")
                    if not flood_notified:
                        try:
                            await notify_bot.send_message(
                                user_id,
                                f"⚠️ <b>Live Forward FloodWait</b>\n"
                                f"From: <code>{from_id}</code> → <code>{to_id}</code>\n"
                                f"Sleeping <b>{wait}s</b> due to Telegram rate limit. Will resume automatically."
                            )
                            flood_notified = True
                        except Exception:
                            pass
                    await asyncio.sleep(wait)
                    try:
                        await client.copy_message(
                            chat_id=to_id,
                            from_chat_id=from_id,
                            message_id=msg.id
                        )
                        last_id = max(last_id, msg.id)
                    except Exception as retry_err:
                        logger.error(f"[LiveFwd] Retry failed msg {msg.id}: {retry_err}")
                except Exception as e:
                    err_str = str(e).lower()
                    # Fatal errors — stop watcher and notify user
                    fatal_keywords = [
                        "copyright", "banned", "blocked", "channel_private",
                        "chat_write_forbidden", "user_banned_in_channel",
                        "chat_admin_required", "forbidden", "not accessible",
                        "channelprivate", "chatwriteforbidden", "userbannedinchannel"
                    ]
                    if any(k in err_str for k in fatal_keywords):
                        logger.error(f"[LiveFwd] Fatal error on msg {msg.id}: {e}")
                        try:
                            await notify_bot.send_message(
                                user_id,
                                f"🚫 <b>Live Forward Stopped</b>\n\n"
                                f"From: <code>{from_id}</code> → <code>{to_id}</code>\n\n"
                                f"<b>Reason:</b> <code>{e}</code>\n\n"
                                f"Channel may be blocked, copyright struck, or bot lost access.\n"
                                f"Watcher has been removed."
                            )
                        except Exception:
                            pass
                        temp.LIVE_WATCHERS.pop(key, None)
                        await db.remove_live_watcher(user_id, from_id, to_id)
                        return
                    logger.error(f"[LiveFwd] Error msg {msg.id}: {e}")
                    last_id = max(last_id, msg.id)  # skip broken msg

        except FloodWait as e:
            wait = e.value
            logger.warning(f"[LiveFwd] Outer FloodWait {wait}s")
            if not flood_notified:
                try:
                    await notify_bot.send_message(
                        user_id,
                        f"⚠️ <b>Live Forward FloodWait</b>\n"
                        f"From: <code>{from_id}</code> → <code>{to_id}</code>\n"
                        f"Sleeping <b>{wait}s</b>. Will resume automatically."
                    )
                    flood_notified = True
                except Exception:
                    pass
            await asyncio.sleep(wait)
        except Exception as e:
            err_str = str(e).lower()
            fatal_keywords = [
                "copyright", "banned", "blocked", "channel_private",
                "chat_write_forbidden", "user_banned_in_channel",
                "chat_admin_required", "forbidden", "not accessible",
                "channelprivate", "chatwriteforbidden", "userbannedinchannel"
            ]
            if any(k in err_str for k in fatal_keywords):
                logger.error(f"[LiveFwd] Fatal outer error: {e}")
                try:
                    await notify_bot.send_message(
                        user_id,
                        f"🚫 <b>Live Forward Stopped</b>\n\n"
                        f"From: <code>{from_id}</code> → <code>{to_id}</code>\n\n"
                        f"<b>Reason:</b> <code>{e}</code>\n\n"
                        f"Channel may be blocked, copyright struck, or bot lost access.\n"
                        f"Watcher has been removed."
                    )
                except Exception:
                    pass
                temp.LIVE_WATCHERS.pop(key, None)
                await db.remove_live_watcher(user_id, from_id, to_id)
                return
            logger.error(f"[LiveFwd] Watcher crashed: {e}")
            if auto_restart and key in temp.LIVE_WATCHERS:
                logger.info(f"[LiveFwd] Auto-restarting in 10s...")
                await asyncio.sleep(10)
                continue
            break

    # Cleanup
    try:
        await client.stop()
    except Exception:
        pass
    temp.LIVE_WATCHERS.pop(key, None)
    await db.remove_live_watcher(user_id, from_id, to_id)
    try:
        await notify_bot.send_message(user_id, f"🔴 <b>Live forward stopped</b>\n<code>{from_id}</code> → <code>{to_id}</code>")
    except Exception:
        pass


async def _start_live_watcher(bot, user_id, from_id, to_id, conn_name=None, notify=True):
    """Helper to start a watcher task and register it."""
    key = (from_id, to_id)
    if key in temp.LIVE_WATCHERS:
        return False, "already_running"

    if conn_name:
        conn = await db.get_connection(user_id, conn_name)
        if not conn:
            return False, f"no_conn:{conn_name}"
        _bot_data = conn["bot_data"]
        _bot_data["user_id"] = user_id
    else:
        _bot_data = await db.get_bot(user_id)
    if not _bot_data:
        return False, "no_bot"
    try:
        client = await start_clone_bot(CLIENT.client(_bot_data))
    except Exception as e:
        return False, str(e)
    temp.LIVE_WATCHERS[key] = {"client": client, "user_id": user_id, "conn_name": conn_name or "default"}
    await db.save_live_watcher(user_id, from_id, to_id, conn_name=conn_name)
    asyncio.create_task(_live_watcher(client, from_id, to_id, user_id, bot, auto_restart=True))
    return True, "ok"


@Client.on_message(filters.private & filters.command("live"))
async def live_forward_setup(bot, message):
    """Start a live forward watcher: /live <from_chat_id> <to_chat_id> [conn_name]"""
    user_id = message.from_user.id
    args = message.text.split()
    if len(args) < 3:
        return await message.reply(
            "<b>Usage:</b> <code>/live from_chat_id to_chat_id [conn_name]</code>\n"
            "Example: <code>/live -1001234567890 -1009876543210</code>\n"
            "With named conn: <code>/live -1001234567890 -1009876543210 myconn</code>"
        )
    try:
        from_id = int(args[1])
        to_id = int(args[2])
    except ValueError:
        return await message.reply("Invalid chat IDs. Use numeric IDs.")

    conn_name = args[3].strip().lower() if len(args) >= 4 else None

    # If no conn specified, check for saved live connections to pick from
    if not conn_name:
        from plugins.connections import get_conn_for
        live_conns = await get_conn_for(user_id, "live")
        if live_conns:
            buttons = [[InlineKeyboardButton(
                f"@{c['bot_data'].get('username','?')} ({c['name']})",
                callback_data=f"live_conn#{from_id}#{to_id}#{c['name']}#{user_id}"
            )] for c in live_conns]
            buttons.append([InlineKeyboardButton(
                "🔄 Use Active Connection",
                callback_data=f"live_conn#{from_id}#{to_id}#default#{user_id}"
            )])
            return await message.reply(
                "<b>Select connection for live forward:</b>",
                reply_markup=InlineKeyboardMarkup(buttons)
            )

    ok, reason = await _start_live_watcher(bot, user_id, from_id, to_id, conn_name=conn_name)
    if not ok:
        if reason == "already_running":
            return await message.reply("Live watcher already running for this pair.")
        elif reason == "no_bot":
            return await message.reply("No bot/session configured. Use /settings first.")
        elif reason.startswith("no_conn:"):
            return await message.reply(f"Connection <code>{reason.split(':')[1]}</code> not found. Use /listconn.")
        else:
            return await message.reply(f"Failed to start: <code>{reason}</code>")

    conn_label = f"<code>{conn_name}</code>" if conn_name else "active connection"
    await message.reply(
        f"✅ <b>Live forward started</b>\n"
        f"From: <code>{from_id}</code>\n"
        f"To: <code>{to_id}</code>\n"
        f"Connection: {conn_label}\n\n"
        f"No forward tag. Auto-restarts on crash.\n"
        f"Use /stoplive to manage."
    )


@Client.on_callback_query(filters.regex(r'^live_conn#'))
async def live_conn_picker(bot, query):
    parts = query.data.split("#")
    _, from_id, to_id, conn_name, uid = parts
    if int(uid) != query.from_user.id:
        return await query.answer("Not your request.", show_alert=True)
    user_id = int(uid)
    conn_name = None if conn_name == "default" else conn_name
    ok, reason = await _start_live_watcher(bot, user_id, int(from_id), int(to_id), conn_name=conn_name)
    if not ok:
        return await query.answer(f"Failed: {reason}", show_alert=True)
    conn_label = conn_name or "active"
    await query.message.edit(
        f"✅ <b>Live forward started</b>\n"
        f"From: <code>{from_id}</code>\n"
        f"To: <code>{to_id}</code>\n"
        f"Connection: <code>{conn_label}</code>"
    )


@Client.on_message(filters.private & filters.command("stoplive"))
async def stop_live(bot, message):
    """Stop a live watcher: /stoplive OR /stoplive <from_id> <to_id>"""
    user_id = message.from_user.id
    args = message.text.split()

    if len(args) == 1:
        # Show all watchers with stop buttons
        user_watchers = [(k, v) for k, v in temp.LIVE_WATCHERS.items() if v.get("user_id") == user_id]
        if not user_watchers:
            return await message.reply("No live watchers running.")
        buttons = []
        text = "<b>Active Live Watchers:</b>\n\n"
        for i, ((fid, tid), _) in enumerate(user_watchers, 1):
            text += f"{i}. <code>{fid}</code> → <code>{tid}</code>\n"
            buttons.append([InlineKeyboardButton(
                f"🔴 Stop {i}", callback_data=f"stoplive#{fid}#{tid}#{user_id}"
            )])
        buttons.append([InlineKeyboardButton("🔴 Stop All", callback_data=f"stoplive_all#{user_id}")])
        return await message.reply(text, reply_markup=InlineKeyboardMarkup(buttons))

    if len(args) != 3:
        return await message.reply("Usage: /stoplive <from_chat_id> <to_chat_id>")
    try:
        key = (int(args[1]), int(args[2]))
    except ValueError:
        return await message.reply("Invalid chat IDs.")
    if key not in temp.LIVE_WATCHERS:
        return await message.reply("No live watcher found for that pair.")
    temp.LIVE_WATCHERS.pop(key, None)
    await db.remove_live_watcher(user_id, key[0], key[1])
    await message.reply("✅ Live watcher stopped.")


@Client.on_callback_query(filters.regex(r'^stoplive#'))
async def stoplive_btn(bot, query):
    _, from_id, to_id, uid = query.data.split("#")
    if int(uid) != query.from_user.id:
        return await query.answer("Not your watcher.", show_alert=True)
    key = (int(from_id), int(to_id))
    temp.LIVE_WATCHERS.pop(key, None)
    await db.remove_live_watcher(int(uid), int(from_id), int(to_id))
    await query.answer("Stopped.", show_alert=True)
    await query.message.edit(f"🔴 Stopped: <code>{from_id}</code> → <code>{to_id}</code>")


@Client.on_callback_query(filters.regex(r'^stoplive_all#'))
async def stoplive_all_btn(bot, query):
    _, uid = query.data.split("#")
    if int(uid) != query.from_user.id:
        return await query.answer("Not your watchers.", show_alert=True)
    user_id = int(uid)
    stopped = 0
    for key in list(temp.LIVE_WATCHERS.keys()):
        if temp.LIVE_WATCHERS[key].get("user_id") == user_id:
            temp.LIVE_WATCHERS.pop(key, None)
            await db.remove_live_watcher(user_id, key[0], key[1])
            stopped += 1
    await query.answer(f"Stopped {stopped} watcher(s).", show_alert=True)
    await query.message.edit(f"🔴 All {stopped} live watcher(s) stopped.")


@Client.on_message(filters.private & filters.command("status"))
async def forward_status(bot, message):
    """Show all active batch forwards and live watchers."""
    user_id = message.from_user.id

    # Batch forwards
    active_batches = [fid for fid in temp.lock.get(user_id, []) if not temp.CANCEL.get(fid)]
    # Live watchers
    live = [(k, v) for k, v in temp.LIVE_WATCHERS.items() if v.get("user_id") == user_id]

    if not active_batches and not live:
        return await message.reply("No active forwards or live watchers.")

    text = "<b>📊 Forward Status</b>\n\n"

    if active_batches:
        text += f"<b>Batch Forwards:</b> {len(active_batches)} running\n"
        for fid in active_batches:
            sts = STS(fid)
            if sts.verify():
                i = sts.get(full=True)
                pct = int(i.fetched * 100 / i.total) if i.total else 0
                text += f"  • <code>{fid}</code> — {pct}% ({i.fetched}/{i.total})\n"
        text += "\n"

    if live:
        text += f"<b>Live Watchers:</b> {len(live)} active\n"
        for (fid, tid), _ in live:
            text += f"  • <code>{fid}</code> → <code>{tid}</code>\n"

    await message.reply(text)


async def restore_live_watchers(bot):
    """Called on bot startup — restores live watchers saved in DB."""
    try:
        watchers = await db.get_all_live_watchers()
        count = 0
        async for w in watchers:
            user_id = w["user_id"]
            from_id = w["from_id"]
            to_id = w["to_id"]
            conn_name = w.get("conn_name")
            key = (from_id, to_id)
            if key in temp.LIVE_WATCHERS:
                continue
            # Use saved named connection if exists, else fall back to active bot
            if conn_name:
                conn = await db.get_connection(user_id, conn_name)
                _bot_data = conn["bot_data"] if conn else await db.get_bot(user_id)
            else:
                _bot_data = await db.get_bot(user_id)
            if not _bot_data:
                continue
            try:
                client = await start_clone_bot(CLIENT.client(_bot_data))
                temp.LIVE_WATCHERS[key] = {"client": client, "user_id": user_id, "conn_name": conn_name or "default"}
                asyncio.create_task(_live_watcher(client, from_id, to_id, user_id, bot, auto_restart=True))
                count += 1
            except Exception as e:
                logger.error(f"[AutoRestart] Failed to restore watcher {from_id}→{to_id}: {e}")
        if count:
            logger.info(f"[AutoRestart] Restored {count} live watcher(s) from DB.")
    except Exception as e:
        logger.error(f"[AutoRestart] restore_live_watchers error: {e}")