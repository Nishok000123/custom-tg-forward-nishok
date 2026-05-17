from os import environ 

class Config:
    API_ID = environ.get("API_ID", "25459774")
    API_HASH = environ.get("API_HASH", "35bab14bad0a971f7a5dbb1347edfaed")
    BOT_TOKEN = environ.get("BOT_TOKEN", "6643661622:AAFyQozXKfplG3KtNKpizNHrJN_1850kVhc") 
    BOT_SESSION = environ.get("BOT_SESSION", "bot") 
    DATABASE_URI = environ.get("DATABASE", "mongodb+srv://Kathir:PaEdVy2pAwyHY7k6@team-xr.q72jqgc.mongodb.net/?appName=team-xr")
    DATABASE_NAME = environ.get("DATABASE_NAME", "forward-bot")
    BOT_OWNER_ID = [int(id) for id in environ.get("BOT_OWNER_ID", '5594142866').split()]

class temp(object): 
    lock = {}         # user_id -> list of active forward_ids (multi-task)
    CANCEL = {}       # forward_id -> bool
    forwardings = 0
    BANNED_USERS = []
    IS_FRWD_CHAT = []
    LIVE_WATCHERS = {}  # (from_chat_id, to_chat_id) -> client instance

