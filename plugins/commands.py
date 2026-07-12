import os
import sys
import asyncio 
from database import db, mongodb_version
from config import Config, temp
from platform import python_version
from translation import Translation
from pyrogram import Client, filters, enums, __version__ as pyrogram_version
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, BotCommand

# ─────────────────────────────────────────────
# SINGULAR MAIN MENU (one UI)
# ─────────────────────────────────────────────
def get_main_menu():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🚀 Forward", callback_data="menu#forward"),
            InlineKeyboardButton("⚙️ Settings", callback_data="settings#main")
        ],
        [
            InlineKeyboardButton("🧹 Unequify", callback_data="menu#unequify"),
            InlineKeyboardButton("📊 Status", callback_data="menu#status")
        ],
        [
            InlineKeyboardButton("📜 Help", callback_data="menu#help"),
            InlineKeyboardButton("ℹ️ About", callback_data="menu#about")
        ],
        [
            InlineKeyboardButton("❌ Cancel Jobs", callback_data="menu#cancel")
        ]
    ])

def get_back_to_menu():
    return InlineKeyboardMarkup([[InlineKeyboardButton("↩ Back to Menu", callback_data="menu#main")]])

# Keep old main_buttons for compatibility if other code uses it
main_buttons = [
    [InlineKeyboardButton("🚀 Open Main Menu", callback_data="menu#main")],
    [InlineKeyboardButton("⚙️ Settings", callback_data="settings#main")],
    [
        InlineKeyboardButton("📜 Help", callback_data="menu#help"),
        InlineKeyboardButton("ℹ️ About", callback_data="menu#about")
    ]
]

# ─────────────────────────────────────────────
# /start  +  /menu
# ─────────────────────────────────────────────
@Client.on_message(filters.private & filters.command(["start", "menu"]))
async def start_handler(client, message):
    user = message.from_user
    if not await db.is_user_exist(user.id):
        await db.add_user(user.id, user.first_name)

    await client.send_message(
        chat_id=message.chat.id,
        text=Translation.START_TXT.format(user.first_name),
        reply_markup=get_main_menu(),
        disable_web_page_preview=True
    )

# ─────────────────────────────────────────────
# /help
# ─────────────────────────────────────────────
@Client.on_message(filters.private & filters.command("help"))
async def help_cmd(client, message):
    await message.reply_text(
        Translation.HELP_TXT,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("❓ How to Use", callback_data="menu#how")],
            [InlineKeyboardButton("↩ Menu", callback_data="menu#main")]
        ]),
        disable_web_page_preview=True
    )

# ─────────────────────────────────────────────
# /cancel
# ─────────────────────────────────────────────
@Client.on_message(filters.private & filters.command("cancel"))
async def cancel_forward(client, message):
    user_id = message.from_user.id
    active = temp.lock.get(user_id, [])
    if not active:
        return await message.reply("No active batch forwards running.")
    for fid in list(active):
        temp.CANCEL[fid] = True
    await message.reply(f"❌ Cancelling {len(active)} forward job(s)...")

# ─────────────────────────────────────────────
# Owner restart
# ─────────────────────────────────────────────
@Client.on_message(filters.private & filters.command("restart") & filters.user(Config.BOT_OWNER_ID))
async def restart(client, message):
    msg = await message.reply_text("<i>Trying to restarting.....</i>")
    await asyncio.sleep(3)
    await msg.edit("<i>Server restarted successfully ✅</i>")
    os.execl(sys.executable, sys.executable, *sys.argv)

# ─────────────────────────────────────────────
# Menu Callback Router (singular UI)
# ─────────────────────────────────────────────
@Client.on_callback_query(filters.regex(r"^menu#"))
async def menu_router(bot, query):
    data = query.data.split("#", 1)[1]
    user_id = query.from_user.id

    if data == "main":
        await query.message.edit_text(
            Translation.START_TXT.format(query.from_user.first_name),
            reply_markup=get_main_menu(),
            disable_web_page_preview=True
        )

    elif data == "help":
        await query.message.edit_text(
            Translation.HELP_TXT,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❓ How to Use", callback_data="menu#how")],
                [InlineKeyboardButton("↩ Menu", callback_data="menu#main")]
            ]),
            disable_web_page_preview=True
        )

    elif data == "how":
        await query.message.edit_text(
            Translation.HOW_USE_TXT,
            reply_markup=get_back_to_menu(),
            disable_web_page_preview=True
        )

    elif data == "about":
        await query.message.edit_text(
            Translation.ABOUT_TXT.format(
                python_version=python_version(),
                pyrogram_version=pyrogram_version,
                mongodb_version=await mongodb_version()
            ),
            reply_markup=get_back_to_menu(),
            parse_mode=enums.ParseMode.HTML,
            disable_web_page_preview=True
        )

    elif data == "status":
        users_count, bots_count = await db.total_users_bots_count()
        total_channels = await db.total_channels()
        await query.message.edit_text(
            Translation.STATUS_TXT.format(
                users_count, 
                bots_count, 
                getattr(temp, 'forwardings', 0),
                total_channels, 
                getattr(temp, 'BANNED_USERS', 0)
            ),
            reply_markup=get_back_to_menu(),
            parse_mode=enums.ParseMode.HTML
        )

    elif data == "forward":
        await query.message.edit_text(
            "<b>🚀 Batch Forward</b>\n\n"
            "Send <code>/forward</code> or <code>/fwd</code> to start guided flow.\n\n"
            "Bot will ask:\n• Source chat\n• Target chat\n• Skip count",
            reply_markup=get_back_to_menu()
        )

    elif data == "unequify":
        await query.message.edit_text(
            "<b>🧹 Unequify (Remove Duplicates)</b>\n\n"
            "Send <code>/unequify</code> then follow steps to clean duplicate messages from a channel.",
            reply_markup=get_back_to_menu()
        )

    elif data == "cancel":
        active = temp.lock.get(user_id, [])
        if not active:
            await query.answer("No active batch jobs.", show_alert=True)
            return
        for fid in list(active):
            temp.CANCEL[fid] = True
        await query.answer(f"Cancelling {len(active)} job(s)...", show_alert=True)
        await query.message.edit_text(
            f"❌ Cancelling {len(active)} forward job(s)...",
            reply_markup=get_back_to_menu()
        )

    await query.answer()

# ─────────────────────────────────────────────
# Old compatibility callbacks (keep working)
# ─────────────────────────────────────────────
@Client.on_callback_query(filters.regex(r'^help$'))
async def helpcb(bot, query):
    await query.message.edit_text(
        text=Translation.HELP_TXT,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton('ʜᴏᴡ ᴛᴏ ᴜsᴇ ᴍᴇ ❓', callback_data='menu#how')],
            [
                InlineKeyboardButton('⚙️ sᴇᴛᴛɪɴɢs ', callback_data='settings#main'),
                InlineKeyboardButton('📜 sᴛᴀᴛᴜs ', callback_data='menu#status')
            ],
            [InlineKeyboardButton('↩ ʙᴀᴄᴋ', callback_data='menu#main')]
        ])
    )

@Client.on_callback_query(filters.regex(r'^how_to_use$'))
async def how_to_use(bot, query):
    await query.message.edit_text(
        text=Translation.HOW_USE_TXT,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('↩ Back', callback_data='menu#help')]]),
        disable_web_page_preview=True
    )

@Client.on_callback_query(filters.regex(r'^back$'))
async def back(bot, query):
    await query.message.edit_text(
        reply_markup=get_main_menu(),
        text=Translation.START_TXT.format(query.from_user.first_name)
    )

@Client.on_callback_query(filters.regex(r'^about$'))
async def about(bot, query):
    await query.message.edit_text(
        text=Translation.ABOUT_TXT.format(
            python_version=python_version(),
            pyrogram_version=pyrogram_version,
            mongodb_version=await mongodb_version()
        ),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('↩ Back', callback_data='menu#main')]]),
        disable_web_page_preview=True,
        parse_mode=enums.ParseMode.HTML,
    )

@Client.on_callback_query(filters.regex(r'^status$'))
async def status(bot, query):
    users_count, bots_count = await db.total_users_bots_count()
    total_channels = await db.total_channels()
    await query.message.edit_text(
        text=Translation.STATUS_TXT.format(
            users_count, bots_count, 
            getattr(temp, 'forwardings', 0),
            total_channels, 
            getattr(temp, 'BANNED_USERS', 0)
        ),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('↩ Back', callback_data='menu#help')]]),
        parse_mode=enums.ParseMode.HTML,
        disable_web_page_preview=True,
    )