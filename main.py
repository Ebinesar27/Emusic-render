"""YouTube link -> MP3 backend. Run: uvicorn main:app"""
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from yt_dlp import YoutubeDL

BASE = Path(__file__).parent
MEDIA = BASE / "downloads"
MEDIA.mkdir(exist_ok=True)
MAX_SECONDS = 60 * 60  # reject anything longer than 1 hour

app = FastAPI(title="YouTube MP3")
pool = ThreadPoolExecutor(max_workers=2)
jobs: dict[str, dict] = {}


class LinkIn(BaseModel):
    url: str


def video_id(url: str) -> str:
    """Accept only YouTube links and return the 11-character video id."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    parts = parsed.path.strip("/").split("/")
    vid = ""
    if host == "youtu.be":
        vid = parts[0]
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        if parsed.path == "/watch":
            vid = parse_qs(parsed.query).get("v", [""])[0]
        elif len(parts) == 2 and parts[0] in {"shorts", "live", "embed"}:
            vid = parts[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        raise HTTPException(400, "Not a valid YouTube video link")
    return vid


def mp3_path(vid: str) -> Path:
    return MEDIA / f"{vid}.mp3"


def download(vid: str) -> None:
    job = jobs[vid]

    def progress(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                job["progress"] = round(d["downloaded_bytes"] * 100 / total)
        elif d["status"] == "finished":
            job["status"] = "converting"

    def check(info, *, incomplete=False):
        if info.get("is_live"):
            return "Live streams are not supported"
        if (info.get("duration") or 0) > MAX_SECONDS:
            return "Video is longer than 1 hour"
        return None

    options = {
        "format": "bestaudio/best",
        "outtmpl": str(MEDIA / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "match_filter": check,
        "progress_hooks": [progress],
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
    }
    try:
        with YoutubeDL(options) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=True)
        if not mp3_path(vid).exists():
            raise RuntimeError(check(info or {}) or "No MP3 was produced")
        (MEDIA / f"{vid}.txt").write_text(info.get("title") or vid, encoding="utf-8")
        job.update(status="ready", progress=100)
    except Exception as exc:
        job.update(status="error", error=str(exc))


def describe(vid: str) -> dict:
    if mp3_path(vid).exists() and jobs.get(vid, {}).get("status") in (None, "ready"):
        title_file = MEDIA / f"{vid}.txt"
        title = title_file.read_text(encoding="utf-8") if title_file.exists() else vid
        return {"id": vid, "status": "ready", "progress": 100, "title": title,
                "stream_url": f"/api/audio/{vid}/stream",
                "download_url": f"/api/audio/{vid}/download"}
    if vid not in jobs:
        raise HTTPException(404, "Unknown id")
    return {"id": vid, **jobs[vid]}


def ready_file(vid: str) -> tuple[Path, str]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        raise HTTPException(404, "Unknown id")
    info = describe(vid)
    if info["status"] != "ready":
        raise HTTPException(409, "MP3 is not ready yet")
    return mp3_path(vid), info["title"]


@app.get("/")
def home():
    return FileResponse(BASE / "index.html")


@app.post("/api/audio", status_code=202)
def create(link: LinkIn):
    vid = video_id(link.url)
    if shutil.which("ffmpeg") is None:
        raise HTTPException(500, "ffmpeg is not installed or not on PATH")
    busy = jobs.get(vid, {}).get("status") in ("downloading", "converting")
    done = mp3_path(vid).exists() and jobs.get(vid, {}).get("status") in (None, "ready")
    if not busy and not done:
        jobs[vid] = {"status": "downloading", "progress": 0}
        pool.submit(download, vid)
    return describe(vid)


@app.get("/api/audio/{vid}")
def status(vid: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        raise HTTPException(404, "Unknown id")
    return describe(vid)


@app.get("/api/audio/{vid}/stream")
def stream(vid: str):
    path, _ = ready_file(vid)
    return FileResponse(path, media_type="audio/mpeg")  # supports seeking


@app.get("/api/audio/{vid}/download")
def save(vid: str):
    path, title = ready_file(vid)
    return FileResponse(path, media_type="audio/mpeg", filename=f"{title}.mp3")
