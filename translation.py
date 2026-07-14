import os
from config import Config

class Translation(object):
    START_TXT = """<b>👋 Hello {}</b>

Me <b>Singular Auto Forward Bot</b>.

• Batch forward  
• Restricted content  
• Custom caption / button / filters  
• Settings + unequify  

Tap buttons below or type /help.  
/menu always open main UI."""

    HELP_TXT = """<b>🔆 SINGULAR HELP</b>

<b>📚 Core</b>
• /start or /menu – Main menu
• /help – This help
• /status – Bot stats
• /cancel – Cancel batch jobs

<b>🚀 Forward</b>
• /forward or /fwd – Batch forward (auto/download restricted modes)
• /unequify – Delete duplicate messages
• /live /stoplive /lives – Live mirror (restricted-safe + topic targets)
• /schedule /listschedule – Timed forward (name ID + auto/download mode)
• Target topic: <code>-100CHAT/TOPIC_ID</code> in settings / schedule / live

<b>💾 Save Restricted</b>
• /save – Save one post by t.me link (download+reupload)
• /batchsave – Save a range of restricted posts
• /cancelsave – Stop save job
(Private/restricted needs userbot session in /settings)

<b>🔌 Connections</b>
• /addconn /listconn /useconn – Named bot/session profiles

<b>⚙️ Settings</b>
• /settings – Bots, channels, caption, filters, button, database
• /reset – Reset your settings

<b>👑 Owner</b>
• /broadcast – Broadcast to users
• /resetall – Reset all
• /restart – Restart bot

Use buttons in /menu. Best way."""

    HOW_USE_TXT = """<b>⚠️ How Use (Quick)</b>

1. /settings → Add <b>Bot</b> or <b>Userbot</b>
2. Add at least one <b>Target Channel</b> (bot/userbot must be admin)
3. Private source? Userbot must be member
4. Run /forward and follow steps
5. Optional: set caption, button, filters in settings

Web dashboard (if you have): open your Space URL."""

    ABOUT_TXT = """<b>╭── Singular Forward Bot ──╮
│ Name: Auto Forward Bot
│ Stack: Pyrogram + Motor
│ Features: Batch • Filters • Caption • Restricted
│ Host: Your Space / VPS / Docker
│ Python: {python_version}
│ Pyrogram: {pyrogram_version}
│ Mongo: {mongodb_version}
╰──────────────────────────╯</b>"""

    STATUS_TXT = """<b>╭── Bot Status ──╮
├ Users: {}
├ Bots/Sessions: {}
├ Active Forwards: {}
├ Channels: {}
├ Banned: {}
╰────────────────╯</b>"""

    FROM_MSG = "<b>❪ SET SOURCE CHAT ❫\n\nForward the last message or last message link of source chat.\nType <code>me</code> or <code>saved</code> to forward from Saved Messages.\n/cancel - cancel this process</b>"
    TO_MSG = "<b>❪ CHOOSE TARGET CHAT ❫\n\nChoose your target chat from the given buttons.\n/cancel - Cancel this process</b>"
    SAVED_MSG_MODE = "<b>❪ SELECT MODE ❫\n\nChoose the forwarding mode for Saved Messages:\n\n1. <code>batch</code> - Forward existing messages (you can set a limit or choose All).\n2. <code>live</code> - Forward existing messages and keep waiting for new ones (Continuous).</b>"
    SAVED_MSG_LIMIT = "<b>❪ NUMBER OF MESSAGES ❫\n\nHow many messages do you want to forward from Saved Messages?\nEnter a number (e.g., 100) or type <code>all</code> to forward everything.</b>"
    SKIP_MSG = "<b>❪ SET MESSAGE SKIPING NUMBER ❫</b>\n\n<b>Skip the message as much as you enter the number and the rest of the message will be forwarded\nDefault Skip Number =</b> <code>0</code>\n<code>eg: You enter 0 = 0 message skiped\n You enter 5 = 5 message skiped</code>\n/cancel <b>- cancel this process</b>"
    CANCEL = "<b>Process Cancelled Succefully !</b>"
    BOT_DETAILS = "<b><u>📄 BOT DETAILS</b></u>\n\n<b>➣ NAME:</b> <code>{}</code>\n<b>➣ BOT ID:</b> <code>{}</code>\n<b>➣ USERNAME:</b> @{}"
    USER_DETAILS = "<b><u>📄 USERBOT DETAILS</b></u>\n\n<b>➣ NAME:</b> <code>{}</code>\n<b>➣ USER ID:</b> <code>{}</code>\n<b>➣ USERNAME:</b> @{}"  
           
    TEXT = """<b>╭────❰ <u>Forwarded Status</u> ❱────❍
┃
┣⊸<b>🕵 ғᴇᴄʜᴇᴅ ᴍsɢ :</b> <code>{}</code>
┣⊸<b>✅ sᴜᴄᴄᴇғᴜʟʟʏ ғᴡᴅ :</b> <code>{}</code>
┣⊸<b>👥 ᴅᴜᴘʟɪᴄᴀᴛᴇ ᴍsɢ :</b> <code>{}</code>
┣⊸<b>🗑️ ᴅᴇʟᴇᴛᴇᴅ ᴍsɢ :</b> <code>{}</code>
┣⊸<b>🪆 sᴋɪᴘᴘᴇᴅ ᴍsɢ :</b> <code>{}</code>
┣⊸<b>📊 sᴛᴀᴛᴜs  :</b> <code>{}</code>
┣⊸<b>⏳ ᴘʀᴏɢʀᴇss  :</b> <code>{}</code> %
┣⊸<b>⏰ ᴇᴛᴀ :</b> <code>{}</code>
┃
╰────⌊ <b>{}</b> ⌉───❍</b>"""

    TEXT1 = """<b>╭─❰ <u>Forwarded Status</u> ❱─❍
┃
┣⊸🕵𝙁𝙚𝙘𝙝𝙚𝙙 𝙈𝙨𝙜 : {}
┣⊸✅𝙎𝙪𝙘𝙘𝙚𝙛𝙪𝙡𝙮 𝙁𝙬𝙙 : {}
┣⊸👥𝘿𝙪𝙥𝙡𝙞𝙘𝙖𝙩𝙚 𝙈𝙨𝙜: {}
┣⊸🗑𝘿𝙚𝙡𝙚𝙩𝙚𝙙 𝙈𝙨𝙜: {}
┣⊸🪆𝙎𝙠𝙞𝙥𝙥𝙚𝙙 : {}
┣⊸📊𝙎𝙩𝙖𝙩𝙨 : {}
┣⊸⏳𝙋𝙧𝙤𝙜𝙧𝙚𝙨𝙨 : {}
┣⊸𝙀𝙏𝘼 : {}
┃
╰─⌊ {} ⌉─❍</b>"""

    DUPLICATE_TEXT = """
╔════❰ ᴜɴᴇǫᴜɪғʏ sᴛᴀᴛᴜs ❱═❍⊱❁۪۪
║╭━━━━━━━━━━━━━━━➣
║┣⪼ <b>ғᴇᴛᴄʜᴇᴅ ғɪʟᴇs:</b> <code>{}</code>
║┃
║┣⪼ <b>ᴅᴜᴘʟɪᴄᴀᴛᴇ ᴅᴇʟᴇᴛᴇᴅ:</b> <code>{}</code> 
║╰━━━━━━━━━━━━━━━➣
╚════❰ {} ❱══❍⊱❁۪۪
"""
    DOUBLE_CHECK = """<b><u>DOUBLE CHECKING ⚠️</b></u>
<code>Before forwarding the messages Click the Yes button only after checking the following</code>

<b>★ YOUR BOT:</b> [{botname}](t.me/{botuname})
<b>★ FROM CHANNEL:</b> `{from_chat}`
<b>★ TO CHANNEL:</b> `{to_chat}`
<b>★ SKIP MESSAGES:</b> `{skip}`

<i>° [{botname}](t.me/{botuname}) must be admin in **TARGET CHAT**</i> (`{to_chat}`)
<i>° If the **SOURCE CHAT** is private your userbot must be member or your bot must be admin in there also</b></i>

<b>If the above is checked then the yes button can be clicked</b>"""