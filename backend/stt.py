from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from faster_whisper import WhisperModel


@dataclass
class STTResult:
    transcript: str


class STTService:
    def __init__(self, model_name: str, compute_type: str, cache_dir: Optional[str] = None):
        self._mock = os.getenv("MOCK_MODELS", "").lower() in {"1", "true", "yes"}

        if self._mock:
            self._model = None
            return

        # Note: faster-whisper caches model files automatically under HF/whisper caches.
        self._model = WhisperModel(
            model_name,
            device="cpu",
            compute_type=compute_type,
            download_root=cache_dir,
        )

    def transcribe_wav(self, wav_path: str, language: Optional[str] = None) -> STTResult:
        if self._mock:
            return STTResult(transcript="This is a test transcript.")

        # If language is None, faster-whisper will auto-detect.
        segments, _info = self._model.transcribe(
            wav_path,
            language=language,
            vad_filter=True,
        )
        text = " ".join([seg.text.strip() for seg in segments if seg.text.strip()])
        return STTResult(transcript=text)

