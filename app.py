import os
import tempfile
import subprocess
import json
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def health():
    return {"status": "ok", "service": "Musify Audio Endpoint"}


@app.get("/search")
def search_tracks(q: str, limit: int = 12):
    query = q.strip()
    if not query:
        return {"results": []}

    cmd = [
        "yt-dlp",
        f"ytsearch{min(limit, 20)}:{query}",
        "--dump-json",
        "--flat-playlist",
        "--no-warnings",
        "--ignore-errors",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
    results = []

    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except Exception:
            continue

        vid = item.get("id")
        title = item.get("title")
        duration = item.get("duration") or 0
        if not vid or not title or duration <= 0:
            continue

        uploader = (item.get("uploader") or item.get("channel") or "YouTube Music").replace(" - Topic", "")
        thumbs = item.get("thumbnails") or []
        artwork = thumbs[-1]["url"] if thumbs else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

        results.append({
            "id": vid,
            "title": title,
            "artist": uploader,
            "album": "YouTube Music",
            "duration": duration,
            "artworkUrl": artwork,
            "isDownloadable": True,
        })

    return {"results": results[:limit]}


def _cleanup_file(path: str):
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


@app.get("/stream/{video_id}")
def stream_or_download_track(video_id: str, background_tasks: BackgroundTasks):
    url = f"https://www.youtube.com/watch?v={video_id}"
    tmp_dir = tempfile.mkdtemp()
    out_template = os.path.join(tmp_dir, f"{video_id}.%(ext)s")

    cmd = [
        "yt-dlp",
        "-f", "bestaudio[ext=m4a]/bestaudio",
        "--no-playlist",
        "--no-warnings",
        "-o", out_template,
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise HTTPException(status_code=502, detail="Failed to fetch audio stream")

    files = os.listdir(tmp_dir)
    if not files:
        raise HTTPException(status_code=404, detail="Audio file not produced")

    file_path = os.path.join(tmp_dir, files[0])
    ext = os.path.splitext(files[0])[1].lower()
    media_type = "audio/mp4" if ext == ".m4a" else "audio/mpeg"

    background_tasks.add_task(_cleanup_file, file_path)
    return FileResponse(
        path=file_path,
        media_type=media_type,
        filename=f"{video_id}{ext}",
    )
