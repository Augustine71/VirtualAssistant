## Setup

This project is a local-first voice assistant:
Microphone → STT (faster-whisper) → LLM (Transformers) → TTS (Piper) → browser playback.

---

## Prerequisites

- **Python 3.11** (recommended)
- **FFmpeg** installed and available on your `PATH` (required to decode browser-recorded WebM/Opus)

Install FFmpeg:
- **macOS (Homebrew):** `brew install ffmpeg`
- **Ubuntu/Debian:** `sudo apt install ffmpeg`
- **Windows:** install FFmpeg and add it to PATH

---

## Install

From the project root:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

---

## Configure (optional)

Copy the example env file:

```bash
cp .env.example .env
```

Common settings in `.env`:
- `WHISPER_MODEL`, `WHISPER_COMPUTE_TYPE`
- `LLM_MODEL_ID`, `LLM_MAX_NEW_TOKENS`
- `PIPER_VOICE_ID`
- `PIPER_VOICE_MAP_JSON` (optional: language → voice mapping)
- `MAX_UPLOAD_MB`, `TTS_OUTPUT_DIR`

Example multilingual Piper voices mapping:

```env
PIPER_VOICE_ID=en_US-lessac-medium
PIPER_VOICE_MAP_JSON={"en":"en_US-lessac-medium","es":"es_ES-sharvard-medium"}
```

If a language is missing from the map, it falls back to `PIPER_VOICE_ID`.

---

## Run

From the project root:

```bash
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Open:
- `http://127.0.0.1:8000/`

If you see `Address already in use`, another process is using port 8000. Either stop it or run on a different port:

```bash
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8001
```

---

## Using the app

- Choose **Language** (or **Auto detect**)
- Either:
  - Click **Record** → speak → **Send**
  - Or enable **Hands‑free** to keep listening and auto-send when you stop speaking

Tip: Hands‑free works best with headphones to reduce microphone feedback.

---

## Tests

```bash
pytest -q
```

If `pytest` isn’t found, ensure your venv is active (`source .venv/bin/activate`) and dependencies are installed.

---

## Troubleshooting

### Install fails on Python 3.14+

Use Python 3.11. Some dependencies include native extensions and may not yet ship wheels for newer Python versions.

### Transcription fails on browser recordings

Confirm FFmpeg is installed:

```bash
ffmpeg -version
```

