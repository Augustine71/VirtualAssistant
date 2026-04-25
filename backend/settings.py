import json
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Caches
    hf_home: str = "./.cache/huggingface"
    whisper_cache_dir: str = "./.cache/whisper"
    piper_cache_dir: str = "./.cache/piper"

    # STT
    whisper_model: str = "base"
    whisper_compute_type: str = "int8"

    # LLM
    llm_model_id: str = "Qwen/Qwen2.5-0.5B-Instruct"
    llm_max_new_tokens: int = 90

    # TTS
    piper_voice_id: str = "en_US-lessac-medium"
    piper_speaker_wav_reference: str = ""
    # JSON object mapping language code -> Piper voice id.
    # Example: {"en":"en_US-lessac-medium","es":"es_ES-sharvard-medium"}
    piper_voice_map_json: str = "{}"
    piper_voice_map: dict[str, str] = {}

    # Server
    max_upload_mb: int = 30
    tts_output_dir: str = "backend/generated"

    @staticmethod
    def _parse_piper_voice_map_json(s: str) -> dict[str, str]:
        raw = s.strip()
        if not raw:
            return {}
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON for piper_voice_map_json: {e}") from e
        if not isinstance(obj, dict):
            raise ValueError("piper_voice_map_json must be a JSON object")
        return {str(k): str(v) for k, v in obj.items()}

    @field_validator("piper_voice_map", mode="before")
    @classmethod
    def _parse_piper_voice_map(cls, v: Any, info):  # type: ignore[no-untyped-def]
        # Allow providing either a dict (in code/tests) or a JSON string via env.
        if isinstance(v, dict):
            return {str(k): str(val) for k, val in v.items()}
        if v is None:
            return {}
        if isinstance(v, str):
            # Support passing JSON directly to piper_voice_map too.
            return cls._parse_piper_voice_map_json(v)
        return v

    def model_post_init(self, __context: Any) -> None:
        # Prefer the explicit dict if provided; otherwise parse from JSON string.
        if not self.piper_voice_map and self.piper_voice_map_json.strip():
            self.piper_voice_map = self._parse_piper_voice_map_json(self.piper_voice_map_json)

