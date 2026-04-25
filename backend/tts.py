from __future__ import annotations

import os
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

try:
    # piper-tts / piper1-gpl exposes PiperVoice at the package root.
    from piper import PiperVoice  # type: ignore
except Exception:  # pragma: no cover
    # Older layouts.
    from piper.voice import PiperVoice  # type: ignore


@dataclass
class TTSResult:
    audio_path: str


class TTSService:
    def __init__(self, voice_id: str, speaker_wav_reference: str, cache_dir: str):
        self._mock = os.getenv("MOCK_MODELS", "").lower() in {"1", "true", "yes"}
        self._voice_id = voice_id
        self._speaker_wav_reference = speaker_wav_reference
        self._cache_dir = Path(cache_dir).expanduser().resolve()
        self._cache_dir.mkdir(parents=True, exist_ok=True)

        if self._mock:
            self._voice = None
            return

        self._voice = self._load_or_download_voice()

    def _piper_config_path(self, onnx_path: Path) -> Path:
        # PiperVoice.load uses config_path = f"{model_path}.json" (i.e. *.onnx.json).
        return Path(str(onnx_path) + ".json")

    def _load_or_download_voice(self) -> PiperVoice:
        onnx_path = self._find_in_cache(f"{self._voice_id}.onnx")
        force_redownload = False

        # Stale/partial cache: .onnx present without Piper's companion *.onnx.json
        if onnx_path is not None and not self._piper_config_path(onnx_path).is_file():
            onnx_path = None
            force_redownload = True

        if onnx_path is None:
            # Must use the same interpreter as this process — plain `python` on PATH
            # is often system/Homebrew Python without `piper-tts` installed.
            cmd = [
                sys.executable,
                "-m",
                "piper.download_voices",
                "--data-dir",
                str(self._cache_dir),
            ]
            if force_redownload:
                cmd.append("--force-redownload")
            cmd.append(self._voice_id)
            subprocess.run(cmd, check=True)
            onnx_path = self._find_in_cache(f"{self._voice_id}.onnx")

        if onnx_path is None:
            raise RuntimeError(
                f"Could not locate Piper voice ONNX for '{self._voice_id}' under '{self._cache_dir}'."
            )

        onnx_path = onnx_path.resolve()
        cfg = self._piper_config_path(onnx_path)
        if not cfg.is_file():
            raise RuntimeError(
                f"Piper voice config missing next to model: expected '{cfg}'. "
                "Try deleting the voice files in your Piper cache and restarting."
            )

        # PiperVoice.load infers config as f"{model_path}.json" (absolute path avoids cwd issues).
        return PiperVoice.load(str(onnx_path))

    def _find_in_cache(self, filename: str) -> Optional[Path]:
        # Keep this resilient to piper's internal folder layout.
        for p in self._cache_dir.rglob(filename):
            return p
        return None

    def synthesize_to_wav(self, text: str, output_wav_path: str) -> TTSResult:
        output_path = Path(output_wav_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if self._mock:
            # Generate 1 second of silence for tests/dev.
            sample_rate = 22050
            with wave.open(str(output_path), "w") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                silence = (b"\x00\x00") * sample_rate
                wf.writeframes(silence)
            return TTSResult(audio_path=str(output_path))

        with wave.open(str(output_path), "w") as wav_file:
            # Piper 1.4+: use synthesize_wav (synthesize() returns AudioChunk iterators).
            self._voice.synthesize_wav(text, wav_file)

        return TTSResult(audio_path=str(output_path))

