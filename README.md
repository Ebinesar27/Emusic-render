# YouTube link to MP3

## Install (Windows)
    winget install Gyan.FFmpeg
    winget install DenoLand.Deno
Open a new terminal, then in this folder:

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt

## Run
    uvicorn main:app --reload
Open http://127.0.0.1:8000 (API docs at /docs).

## API
| Method | Path | Purpose |
|---|---|---|
| POST | /api/audio `{"url": "..."}` | start conversion |
| GET | /api/audio/{id} | status and progress |
| GET | /api/audio/{id}/stream | play |
| GET | /api/audio/{id}/download | save the MP3 |

## Notes
- If YouTube downloads start failing: `pip install -U "yt-dlp[default]"`.
- Use it only for your own uploads or audio you have permission to download;
  YouTube's terms restrict downloading.
- There is no login. Keep it on your own machine.
