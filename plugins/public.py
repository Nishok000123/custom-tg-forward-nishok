import re
import asyncio 
from .utils import STS
from database import db
from config import temp 
from translation import Translation
from pyrogram import Client, filters, enums
from pyrogram.errors import FloodWait 
from pyrogram.errors.exceptions.not_acceptable_406 import ChannelPrivate as PrivateChat
from pyrogram.errors.exceptions.bad_request_400 import ChannelInvalid, ChatAdminRequired, UsernameInvalid, UsernameNotModified, ChannelPrivate
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery, KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove
 
#===================Run Function===================#

@Client.on_message(filters.private & filters.command(["fwd", "forward"]))
async def run(bot, message):
    buttons = []
    btn_data = {}
    user_id = message.from_user.id
    _bot = await db.get_bot(user_id)
    if not _bot:
      return await message.reply("<code>You didn't added any bot. Please add a bot using /settings !</code>")
    channels = await db.get_user_channels(user_id)
    if not channels:
       return await message.reply_text("please set a to channel in /settings before forwarding")
    to_topic = None
    if len(channels) > 1:
       for channel in channels:
          label = channel['title']
          if channel.get('topic_id'):
             label = f"{label} (topic {channel['topic_id']})"
          buttons.append([KeyboardButton(label)])
          btn_data[label] = channel
       buttons.append([KeyboardButton("cancel")]) 
       _toid = await bot.ask(message.chat.id, Translation.TO_MSG.format(_bot['name'], _bot['username']), reply_markup=ReplyKeyboardMarkup(buttons, one_time_keyboard=True, resize_keyboard=True))
       if _toid.text.startswith(('/', 'cancel')):
          return await message.reply_text(Translation.CANCEL, reply_markup=ReplyKeyboardRemove())
       to_title = _toid.text
       ch = btn_data.get(to_title)
       if not ch:
          return await message.reply_text("wrong channel choosen !", reply_markup=ReplyKeyboardRemove())
       toid = ch['chat_id']
       to_topic = ch.get('topic_id')
       to_title = ch.get('title') or to_title
    else:
       toid = channels[0]['chat_id']
       to_title = channels[0]['title']
       to_topic = channels[0].get('topic_id')
    fromid = await bot.ask(message.chat.id, Translation.FROM_MSG, reply_markup=ReplyKeyboardRemove())
    if fromid.text and fromid.text.startswith('/'):
        await message.reply(Translation.CANCEL)
        return 

    continuous = False

    # Handle "Saved Messages" input
    if fromid.text and fromid.text.lower() in ["me", "saved"]:
        if _bot.get('is_bot'):
            return await message.reply("<b>You cannot forward from Saved Messages using a Bot. Please add a Userbot session via /settings to use this feature.</b>")

        chat_id = "me"
        title = "Saved Messages"

        # Ask for mode: Batch vs Live
        mode_msg = await bot.ask(message.chat.id, Translation.SAVED_MSG_MODE)
        if mode_msg.text.startswith('/'):
             await message.reply(Translation.CANCEL)
             return

        if "live" in mode_msg.text.lower() or "2" in mode_msg.text:
            continuous = True
            last_msg_id = 1000000
        else:
            limit_msg = await bot.ask(message.chat.id, Translation.SAVED_MSG_LIMIT)
            if limit_msg.text.startswith('/'):
                 await message.reply(Translation.CANCEL)
                 return

            if limit_msg.text.lower() == "all":
                 last_msg_id = 10000000
            elif not limit_msg.text.isdigit():
                 await message.reply("Invalid number.")
                 return
            else:
                 last_msg_id = int(limit_msg.text)

    elif fromid.text and not fromid.forward_date:
        # FIX: Added (?:\d+/)? to support topic/thread links like t.me/c/CHAT_ID/TOPIC_ID/MSG_ID
        regex = re.compile(r"(https://)?(t\.me/|telegram\.me/|telegram\.dog/)(c/)?(\d+|[a-zA-Z_0-9]+)/(?:\d+/)?(\d+)$")
        match = regex.search(fromid.text.replace("?single", ""))
        if not match:
            return await message.reply('Invalid link')
        chat_id = match.group(4)
        last_msg_id = int(match.group(5))
        if chat_id.isnumeric():
            chat_id = int(("-100" + chat_id))
    elif fromid.forward_from_chat.type in [enums.ChatType.CHANNEL]:
        last_msg_id = fromid.forward_from_message_id
        chat_id = fromid.forward_from_chat.username or fromid.forward_from_chat.id
        if last_msg_id == None:
           return await message.reply_text("**This may be a forwarded message from a group and sended by anonymous admin. instead of this please send last message link from group**")
    else:
        await message.reply_text("**invalid !**")
        return 

    if chat_id != "me":
        try:
            title = (await bot.get_chat(chat_id)).title
        except (PrivateChat, ChannelPrivate, ChannelInvalid):
            title = "private" if fromid.text else fromid.forward_from_chat.title
        except (UsernameInvalid, UsernameNotModified):
            return await message.reply('Invalid Link specified.')
        except Exception as e:
            return await message.reply(f'Errors - {e}')

    skipno = await bot.ask(message.chat.id, Translation.SKIP_MSG)
    if skipno.text.startswith('/'):
        await message.reply(Translation.CANCEL)
        return

    mode_ask = await bot.ask(
        message.chat.id,
        "<b>Transfer mode</b>\n\n"
        "1. <code>auto</code> — copy first, download+reupload if restricted (default)\n"
        "2. <code>download</code> — always download+reupload (best for restricted)\n\n"
        "Send <code>auto</code> or <code>download</code>"
    )
    if mode_ask.text.startswith('/'):
        await message.reply(Translation.CANCEL)
        return
    force_download = "download" in mode_ask.text.lower() or mode_ask.text.strip() == "2"

    forward_id = f"{user_id}-{skipno.id}"
    buttons = [[
        InlineKeyboardButton('Yes', callback_data=f"start_public_{forward_id}"),
        InlineKeyboardButton('No', callback_data="close_btn")
    ]]
    reply_markup = InlineKeyboardMarkup(buttons)
    topic_note = f" topic/{to_topic}" if to_topic else ""
    mode_note = "download" if force_download else "auto"
    await message.reply_text(
        text=Translation.DOUBLE_CHECK.format(
            botname=_bot['name'], botuname=_bot['username'],
            from_chat=title, to_chat=f"{to_title}{topic_note}", skip=skipno.text
        ) + f"\n\n<b>Mode:</b> <code>{mode_note}</code> (restricted-safe)",
        disable_web_page_preview=True,
        reply_markup=reply_markup
    )
    STS(forward_id).store(
        chat_id, toid, int(skipno.text), int(last_msg_id),
        continuous=continuous, to_topic=to_topic, force_download=force_download,
    )