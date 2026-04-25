from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .llm import LLMService
from .schemas import VoiceChatResponse
from .settings import Settings
from .stt import STTService
from .tts import TTSService


def _get_project_root() -> Path:
    # backend/main.py -> backend/ -> project root
    return Path(__file__).resolve().parent.parent


app = FastAPI(title="Elderly Voice Assistant (MVP)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

settings = Settings()

# Browser MediaRecorder often sends WebM; WAV upload still supported.
_MIME_TO_SUFFIX: dict[str, str] = {
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/webm": ".webm",
    "video/webm": ".webm",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/mpeg": ".mp3",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
}


def _infer_audio_suffix(content_type: Optional[str], filename: Optional[str]) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in _MIME_TO_SUFFIX:
        return _MIME_TO_SUFFIX[ct]
    fn = (filename or "").lower()
    for ext in (".wav", ".webm", ".mp4", ".m4a", ".ogg", ".opus", ".mp3"):
        if fn.endswith(ext):
            return ext
    if ct == "application/octet-stream" and fn.endswith(".webm"):
        return ".webm"
    raise HTTPException(
        status_code=400,
        detail="Unsupported audio type. Use a browser recording or a .wav / .webm file.",
    )


stt_service: Optional[STTService] = None
llm_service: Optional[LLMService] = None
tts_service: Optional[TTSService] = None
tts_by_voice_id: dict[str, TTSService] = {}


@app.on_event("startup")
def on_startup() -> None:
    global stt_service, llm_service, tts_service, tts_by_voice_id

    # Heavy model loading happens here so request latency stays low.
    stt_service = STTService(
        model_name=settings.whisper_model,
        compute_type=settings.whisper_compute_type,
        cache_dir=settings.whisper_cache_dir,
    )
    llm_service = LLMService(
        model_id=settings.llm_model_id,
        max_new_tokens=settings.llm_max_new_tokens,
    )
    tts_service = TTSService(
        voice_id=settings.piper_voice_id,
        speaker_wav_reference=settings.piper_speaker_wav_reference,
        cache_dir=settings.piper_cache_dir,
    )
    tts_by_voice_id = {settings.piper_voice_id: tts_service}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/voice-chat", response_model=VoiceChatResponse)
async def voice_chat(
    audio: UploadFile = File(...),
    language: Optional[str] = Form(default=None),
) -> VoiceChatResponse:
    if stt_service is None or llm_service is None or tts_service is None:
        raise HTTPException(status_code=503, detail="Server is not ready yet.")

    suffix = _infer_audio_suffix(audio.content_type, audio.filename)

    max_bytes = settings.max_upload_mb * 1024 * 1024
    content = await audio.read()
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413, detail=f"File too large. Max is {settings.max_upload_mb}MB."
        )

    tmp_dir = Path(tempfile.gettempdir()) / "elderly_assistant_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    audio_in_path = tmp_dir / f"{uuid.uuid4()}{suffix}"
    wav_out_filename = f"{uuid.uuid4()}.wav"

    try:
        audio_in_path.write_bytes(content)

        # faster-whisper decodes via ffmpeg for WebM and other formats.
        lang = (language or "").strip().lower() or None
        if lang in {"auto", "detect"}:
            lang = None

        stt_res = stt_service.transcribe_wav(str(audio_in_path), language=lang)
        llm_res = llm_service.generate_reply(stt_res.transcript, language=lang or "auto")

        output_dir = Path(settings.tts_output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        wav_out_path = output_dir / wav_out_filename

        # Pick Piper voice by language (fallback to default).
        voice_id = settings.piper_voice_id
        if lang and settings.piper_voice_map:
            voice_id = settings.piper_voice_map.get(lang, voice_id)

        svc = tts_by_voice_id.get(voice_id)
        if svc is None:
            svc = TTSService(
                voice_id=voice_id,
                speaker_wav_reference=settings.piper_speaker_wav_reference,
                cache_dir=settings.piper_cache_dir,
            )
            tts_by_voice_id[voice_id] = svc

        svc.synthesize_to_wav(llm_res.reply_text, str(wav_out_path))

        return VoiceChatResponse(
            transcript=stt_res.transcript,
            reply_text=llm_res.reply_text,
            audio_url=f"/audio/{wav_out_filename}",
        )
    finally:
        try:
            if audio_in_path.exists():
                audio_in_path.unlink()
        except OSError:
            # Temp files are non-critical; ignore failures.
            pass


@app.get("/audio/{filename}")
def get_audio(filename: str):
    output_dir = Path(settings.tts_output_dir)
    file_path = output_dir / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Audio not found.")
    return FileResponse(str(file_path), media_type="audio/wav")


# Frontend (HTML/JS)
project_root = _get_project_root()
frontend_dir = project_root / "frontend"
if frontend_dir.exists():
    # Ensure backend routes like `/audio/...` and `/voice-chat` win over the mount.
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")

