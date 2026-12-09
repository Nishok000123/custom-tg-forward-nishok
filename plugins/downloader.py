"""
Downloader engine (self-contained plugin; delete this file to disable it).

  /dl <link> [link ...]   queue magnet / .torrent URL / direct file link / video-site link
  (send a magnet link)    queued automatically
  (send a .torrent file)  queued automatically
  /dlq                    show the queue
  /dlcancel [id|all]      cancel a job (or everything)

Engines
  * aria2c  -> magnets, .torrent, direct HTTP(S)/FTP file links  (no seeding)
  * yt-dlp  -> YouTube & ~1000 other video sites (falls back to aria2c if unsupported)

Finished files are uploaded to the requester's DM, then deleted from disk.
Files above ~1.9 GB are split into .001/.002 parts (Telegram bot upload limit is 2 GB).

Owner only (BOT_OWNER_ID). Jobs run one at a time by default (DL_CONCURRENCY env
raises that). Own handler group, so it never competes with the existing catch-alls.
"""
import os
import re
import html
import json
import time
import shutil
import asyncio
import logging
import tempfile
import itertools
from urllib.parse import urlparse, parse_qs, unquote

from pyrogram import Client, filters
from pyrogram.errors import FloodWait
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, CallbackQuery

from config import Config
from .engine import human_size

log = logging.getLogger(__name__)

GROUP = 7  # separate dispatcher group: independent of every group-0 handler
DL_ROOT = os.environ.get("DL_DIR") or os.path.join(tempfile.gettempdir(), "tgdl")
CONCURRENCY = max(1, int(os.environ.get("DL_CONCURRENCY", "1") or 1))
MAX_PART = 1900 * 1024 * 1024
MAX_FILES = 40
TRACKERS = os.environ.get("DL_TRACKERS", "").strip()  # optional comma-separated extra trackers

DIRECT_EXT = {
    ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".apk", ".exe", ".msi", ".dmg",
    ".pdf", ".epub", ".mobi", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv",
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".ts",
    ".mp3", ".flac", ".wav", ".m4a", ".ogg", ".opus", ".aac",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".torrent",
}
SKIP_SUFFIX = (".aria2", ".torrent", ".part", ".ytdl", ".tmp")
VIDEO_EXT = {".mp4", ".mov", ".m4v"}
AUDIO_EXT = {".mp3", ".m4a", ".flac", ".ogg", ".opus", ".aac", ".wav"}

LINK_RE = re.compile(r"(magnet:\?[^\s]+|https?://[^\s]+|ftp://[^\s]+)", re.I)
PROG_RE = re.compile(r"\[#\w+\s+([\d.]+\w*)/([\d.]+\w*)\((\d+)%\)([^\]]*)\]")
DL_RE = re.compile(r"DL:(\S+)")
ETA_RE = re.compile(r"ETA:([^\s\]]+)")

JOBS = {}                 # id -> Job
_ids = itertools.count(1)
QUEUE = None              # asyncio.Queue, created lazily inside the running loop
_workers = []


class Cancelled(Exception):
    pass


class Job:
    def __init__(self, user: int, src: str, torrent_path: str = None, title: str = ""):
        self.id = next(_ids)
        self.user = user
        self.src = src
        self.torrent_path = torrent_path
        self.title = title or _short_name(src)
        self.status = "queued"      # queued | downloading | done | failed | cancelled
        self.stage = "Queued"
        self.pct = 0.0
        self.speed = "-"
        self.eta = "-"
        self.cancel = False
        self.proc = None
        self.msg = None
        self.dir = ""
        self.last_edit = 0.0


# ── helpers ───────────────────────────────────────────────────────────────────

def _short_name(src: str) -> str:
    s = src.strip()
    if s.lower().startswith("magnet:"):
        dn = parse_qs(urlparse(s).query).get("dn")
        name = dn[0] if dn else "magnet link"
    elif os.path.isabs(s) or s.lower().endswith(".torrent") and not s.lower().startswith("http"):
        name = os.path.basename(s)
    else:
        name = unquote(os.path.basename(urlparse(s).path)) or urlparse(s).netloc or s
    return name[:70]


def _bar(p: float) -> str:
    n = max(0, min(10, int(p // 10)))
    return "█" * n + "░" * (10 - n)


def _fmt_eta(sec) -> str:
    try:
        sec = int(sec)
    except Exception:
        return "-"
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}h{m:02d}m" if h else f"{m}m{s:02d}s"


def _is_owner(user_id: int) -> bool:
    return user_id in Config.BOT_OWNER_ID


def _kb(job: Job):
    return InlineKeyboardMarkup([[InlineKeyboardButton("⏹ Cancel", callback_data=f"dl#c#{job.id}")]])


def _render(job: Job) -> str:
    return (
        f"<b>⬇️ #{job.id}</b> {html.escape(job.title)}\n"
        f"{_bar(job.pct)} <b>{job.pct:.1f}%</b>\n"
        f"{html.escape(job.stage)} · {html.escape(str(job.speed))} · ETA {html.escape(str(job.eta))}"
    )


async def _edit(job: Job, text: str, markup=None, force: bool = False):
    now = time.time()
    if not force and now - job.last_edit < 3.5:
        return
    job.last_edit = now
    try:
        await job.msg.edit_text(text, reply_markup=markup, disable_web_page_preview=True)
    except FloodWait as e:
        await asyncio.sleep(min(e.value, 30))
    except Exception:
        pass  # MessageNotModified etc.


async def _ticker(job: Job):
    while True:
        await _edit(job, _render(job), _kb(job))
        await asyncio.sleep(4)


def detect_kind(src: str) -> str:
    s = src.strip()
    if s.lower().startswith("magnet:"):
        return "aria"
    ext = os.path.splitext(urlparse(s).path.lower())[1]
    return "aria" if (ext in DIRECT_EXT or s.lower().startswith("ftp://")) else "ytdlp"


# ── engines ───────────────────────────────────────────────────────────────────

async def run_aria(job: Job):
    if not shutil.which("aria2c"):
        raise RuntimeError("aria2c is not installed in this container (rebuild the image).")
    target = job.torrent_path or job.src
    if target.startswith("-"):
        raise RuntimeError("Invalid link.")
    cmd = [
        "aria2c", f"--dir={job.dir}", "--seed-time=0", "--file-allocation=none",
        "--summary-interval=3", "--show-console-readout=false", "--console-log-level=warn",
        "--enable-color=false", "--max-connection-per-server=8", "--split=8",
        "--min-split-size=10M", "--bt-stop-timeout=600", "--bt-save-metadata=false",
        "--max-tries=3", "--connect-timeout=30", "--auto-file-renaming=true",
        "--allow-overwrite=true", "--max-overall-upload-limit=1K",
    ]
    if TRACKERS:
        cmd.append(f"--bt-tracker={TRACKERS}")
    cmd.append(target)

    job.stage = "Connecting…"
    job.proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    buf = ""
    while True:
        chunk = await job.proc.stdout.read(2048)
        if not chunk:
            break
        buf = (buf + chunk.decode(errors="ignore"))[-6000:]
        found = list(PROG_RE.finditer(buf))
        if found:
            m = found[-1]
            job.pct = float(m.group(3))
            rest = m.group(4)
            d, e = DL_RE.search(rest), ETA_RE.search(rest)
            job.speed = (d.group(1) + "/s") if d else "-"
            job.eta = e.group(1) if e else "-"
            job.stage = f"Downloading {m.group(1)} / {m.group(2)}"
        elif "[#" in buf:
            job.stage = "Fetching metadata / finding peers…"
    rc = await job.proc.wait()
    job.proc = None
    if job.cancel:
        raise Cancelled()
    if rc != 0:
        tail = " ".join(buf.strip().splitlines()[-3:])[-300:]
        raise RuntimeError(f"aria2c exited with code {rc}: {tail}")
    job.pct = 100.0


async def run_ytdlp(job: Job):
    import yt_dlp  # lazy: bot still starts if the package is missing

    def hook(d):
        if job.cancel:
            raise yt_dlp.utils.DownloadCancelled()
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            job.pct = (done * 100.0 / tot) if tot else job.pct
            sp = d.get("speed")
            job.speed = (human_size(int(sp)) + "/s") if sp else "-"
            job.eta = _fmt_eta(d["eta"]) if d.get("eta") is not None else "-"
            job.stage = f"Downloading {human_size(done)}" + (f" / {human_size(tot)}" if tot else "")
        elif d.get("status") == "finished":
            job.stage = "Processing…"

    opts = {
        "outtmpl": os.path.join(job.dir, "%(title).150B [%(id)s].%(ext)s"),
        "format": "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 5,
        "concurrent_fragment_downloads": 4,
        "progress_hooks": [hook],
    }

    def work():
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(job.src, download=True)
            return (info or {}).get("title")

    job.stage = "Starting…"
    try:
        title = await asyncio.get_running_loop().run_in_executor(None, work)
    except yt_dlp.utils.DownloadCancelled:
        raise Cancelled()
    except Exception as e:
        if job.cancel:
            raise Cancelled()
        if "Unsupported URL" in str(e):
            raise LookupError("unsupported")
        raise RuntimeError(str(e)[-300:])
    if title:
        job.title = title[:70]
    job.pct = 100.0


# ── upload ────────────────────────────────────────────────────────────────────

def _split(path: str):
    if os.path.getsize(path) <= MAX_PART:
        return [path]
    parts, n = [], 1
    with open(path, "rb") as src:
        while True:
            p = f"{path}.{n:03d}"
            written = 0
            with open(p, "wb") as out:
                while written < MAX_PART:
                    buf = src.read(min(8 * 1024 * 1024, MAX_PART - written))
                    if not buf:
                        break
                    out.write(buf)
                    written += len(buf)
            if written == 0:
                os.remove(p)
                break
            parts.append(p)
            n += 1
    os.remove(path)
    return parts


async def _probe(path: str):
    try:
        p = await asyncio.create_subprocess_exec(
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height:format=duration", "-of", "json", path,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await asyncio.wait_for(p.communicate(), 20)
        d = json.loads(out)
        s = (d.get("streams") or [{}])[0]
        return int(s.get("width", 0)), int(s.get("height", 0)), int(float(d.get("format", {}).get("duration", 0)))
    except Exception:
        return 0, 0, 0


async def _send_file(bot: Client, job: Job, path: str, label: str):
    name = os.path.basename(path)
    size = os.path.getsize(path)
    caption = f"<b>{html.escape(name)}</b>\n<code>{human_size(size)}</code>"
    ext = os.path.splitext(name)[1].lower()

    async def prog(cur, tot):
        job.pct = (cur * 100.0 / tot) if tot else 0.0
        job.stage = f"Uploading {label} · {human_size(cur)} / {human_size(tot)}"
        job.speed, job.eta = "-", "-"

    job.pct = 0.0
    job.stage = f"Uploading {label}"
    for _ in range(3):
        try:
            if ext in VIDEO_EXT:
                w, h, dur = await _probe(path)
                return await bot.send_video(
                    job.user, path, caption=caption, supports_streaming=True,
                    width=w, height=h, duration=dur, progress=prog,
                )
            if ext in AUDIO_EXT:
                return await bot.send_audio(job.user, path, caption=caption, progress=prog)
            return await bot.send_document(job.user, path, caption=caption, force_document=True, progress=prog)
        except FloodWait as e:
            await asyncio.sleep(e.value + 1)
    raise RuntimeError(f"Upload kept hitting FloodWait: {name}")


async def upload_all(bot: Client, job: Job):
    files = []
    for root, _, names in os.walk(job.dir):
        for n in names:
            if not n.lower().endswith(SKIP_SUFFIX):
                files.append(os.path.join(root, n))
    files.sort()
    if not files:
        raise RuntimeError("Download finished but no files were produced.")
    skipped = max(0, len(files) - MAX_FILES)
    files = files[:MAX_FILES]

    loop = asyncio.get_running_loop()
    sent = 0
    for i, f in enumerate(files, 1):
        if job.cancel:
            raise Cancelled()
        if os.path.getsize(f) == 0:
            continue
        parts = await loop.run_in_executor(None, _split, f)
        for j, p in enumerate(parts, 1):
            if job.cancel:
                raise Cancelled()
            label = f"{i}/{len(files)}" + (f" (part {j}/{len(parts)})" if len(parts) > 1 else "")
            await _send_file(bot, job, p, label)
            sent += 1
            try:
                os.remove(p)  # free disk as we go
            except OSError:
                pass
    return sent, skipped


# ── queue / worker ────────────────────────────────────────────────────────────

async def _process(bot: Client, job: Job):
    job.status = "downloading"
    job.dir = os.path.join(DL_ROOT, f"{job.user}_{job.id}")
    os.makedirs(job.dir, exist_ok=True)
    ticker = asyncio.create_task(_ticker(job))
    final, markup = "", None
    try:
        if job.cancel:
            raise Cancelled()
        if detect_kind(job.src) == "ytdlp" and not job.torrent_path:
            try:
                await run_ytdlp(job)
            except LookupError:
                job.pct, job.stage = 0.0, "Not a video site, trying direct download…"
                await run_aria(job)
        else:
            await run_aria(job)
        sent, skipped = await upload_all(bot, job)
        job.status = "done"
        final = f"✅ <b>#{job.id}</b> {html.escape(job.title)}\nSent {sent} file(s) to this chat."
        if skipped:
            final += f"\n⚠️ {skipped} more file(s) skipped (limit {MAX_FILES})."
    except Cancelled:
        job.status = "cancelled"
        final = f"⏹ <b>#{job.id}</b> cancelled."
    except Exception as e:
        job.status = "failed"
        log.exception(f"[dl] job {job.id} failed")
        final = f"❌ <b>#{job.id}</b> {html.escape(job.title)}\n<code>{html.escape(str(e)[:400])}</code>"
    finally:
        ticker.cancel()
        if job.proc and job.proc.returncode is None:
            try:
                job.proc.terminate()
            except Exception:
                pass
        shutil.rmtree(job.dir, ignore_errors=True)
        if job.torrent_path:
            try:
                os.remove(job.torrent_path)
            except OSError:
                pass
    await _edit(job, final, markup, force=True)


async def _worker(bot: Client):
    while True:
        job = await QUEUE.get()
        try:
            if job.cancel:
                job.status = "cancelled"
                await _edit(job, f"⏹ <b>#{job.id}</b> cancelled.", force=True)
            else:
                await _process(bot, job)
        except Exception:
            log.exception("[dl] worker error")
        finally:
            QUEUE.task_done()


def _ensure_workers(bot: Client):
    global QUEUE
    if QUEUE is None:
        QUEUE = asyncio.Queue()
    while len(_workers) < CONCURRENCY:
        _workers.append(asyncio.create_task(_worker(bot)))


async def _enqueue(bot: Client, message: Message, src: str, torrent_path: str = None, title: str = ""):
    _ensure_workers(bot)
    job = Job(message.from_user.id, src, torrent_path, title)
    ahead = sum(1 for j in JOBS.values() if j.status in ("queued", "downloading"))
    job.msg = await message.reply(
        f"⏳ <b>#{job.id}</b> queued ({ahead} ahead)\n{html.escape(job.title)}",
        reply_markup=_kb(job), disable_web_page_preview=True, quote=True,
    )
    JOBS[job.id] = job
    await QUEUE.put(job)
    return job


def _prune():
    for jid in [k for k, j in JOBS.items() if j.status in ("done", "failed", "cancelled")][:-20]:
        JOBS.pop(jid, None)


def _cancel_job(job: Job):
    job.cancel = True
    if job.proc and job.proc.returncode is None:
        try:
            job.proc.terminate()
        except Exception:
            pass


# ── handlers (group 7, owner only) ────────────────────────────────────────────

USAGE = (
    "<b>⬇️ Downloader</b>\n\n"
    "<code>/dl &lt;link&gt;</code> — magnet, .torrent URL, direct file link, or a video-site link "
    "(YouTube etc.). Several links can go in one message.\n"
    "You can also just send a <b>magnet link</b> or a <b>.torrent file</b>.\n\n"
    "/dlq — queue · /dlcancel [id|all] — cancel\n"
    "Jobs run one after another; files are sent here and then deleted."
)

_CMDS = ["dl", "dlq", "dlcancel"]


@Client.on_message(filters.private & filters.command("dl"), group=GROUP)
async def dl_cmd(bot: Client, message: Message):
    if not _is_owner(message.from_user.id):
        return await message.reply("🔒 The downloader is owner-only.")
    text = message.text or ""
    if message.reply_to_message:
        text += "\n" + (message.reply_to_message.text or message.reply_to_message.caption or "")
    links = list(dict.fromkeys(LINK_RE.findall(text)))
    if not links:
        return await message.reply(USAGE)
    for link in links[:20]:
        await _enqueue(bot, message, link)


@Client.on_message(
    filters.private & filters.text & ~filters.command(_CMDS) & filters.regex(r"magnet:\?xt="),
    group=GROUP,
)
async def dl_magnet(bot: Client, message: Message):
    if not _is_owner(message.from_user.id):
        return
    for link in dict.fromkeys(l for l in LINK_RE.findall(message.text) if l.lower().startswith("magnet:")):
        await _enqueue(bot, message, link)


def _is_torrent_file(_, __, m: Message) -> bool:
    d = getattr(m, "document", None)
    return bool(d and (d.file_name or "").lower().endswith(".torrent"))


@Client.on_message(filters.private & filters.create(_is_torrent_file), group=GROUP)
async def dl_torrent_file(bot: Client, message: Message):
    if not _is_owner(message.from_user.id):
        return
    os.makedirs(DL_ROOT, exist_ok=True)
    path = await bot.download_media(
        message, file_name=os.path.join(DL_ROOT, f"{message.id}_{message.document.file_name}")
    )
    if not path:
        return await message.reply("❌ Could not download the .torrent file.")
    await _enqueue(bot, message, path, torrent_path=str(path), title=message.document.file_name)


@Client.on_message(filters.private & filters.command("dlq"), group=GROUP)
async def dl_queue(bot: Client, message: Message):
    if not _is_owner(message.from_user.id):
        return await message.reply("🔒 The downloader is owner-only.")
    _prune()
    if not JOBS:
        return await message.reply("Queue is empty. Send a link with /dl.")
    icon = {"queued": "⏳", "downloading": "⬇️", "done": "✅", "failed": "❌", "cancelled": "⏹"}
    lines = [
        f"{icon.get(j.status, '•')} <b>#{j.id}</b> {html.escape(j.title)} — {j.status}"
        + (f" {j.pct:.0f}%" if j.status == "downloading" else "")
        for j in JOBS.values()
    ]
    await message.reply("<b>Downloads</b>\n" + "\n".join(lines))


@Client.on_message(filters.private & filters.command("dlcancel"), group=GROUP)
async def dl_cancel_cmd(bot: Client, message: Message):
    if not _is_owner(message.from_user.id):
        return await message.reply("🔒 The downloader is owner-only.")
    arg = (message.text.split(maxsplit=1) + [""])[1].strip().lstrip("#")
    active = [j for j in JOBS.values() if j.status in ("queued", "downloading")]
    if arg == "all":
        for j in active:
            _cancel_job(j)
        return await message.reply(f"⏹ Cancelling {len(active)} job(s).")
    if arg.isdigit() and int(arg) in JOBS:
        _cancel_job(JOBS[int(arg)])
        return await message.reply(f"⏹ Cancelling #{arg}.")
    await message.reply("Usage: <code>/dlcancel &lt;id&gt;</code> or <code>/dlcancel all</code> (see /dlq).")


@Client.on_callback_query(filters.regex(r"^dl#c#\d+$"), group=GROUP)
async def dl_cancel_cb(bot: Client, cq: CallbackQuery):
    if not _is_owner(cq.from_user.id):
        return await cq.answer("Owner only.", show_alert=True)
    job = JOBS.get(int(cq.data.split("#")[2]))
    if not job or job.status not in ("queued", "downloading"):
        return await cq.answer("Already finished.")
    _cancel_job(job)
    await cq.answer("Cancelling…")
