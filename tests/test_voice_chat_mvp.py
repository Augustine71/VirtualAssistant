import os
import wave
from io import BytesIO

from fastapi.testclient import TestClient


def _make_wav_bytes(seconds: float = 0.2, sample_rate: int = 22050) -> bytes:
    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(sample_rate)
        n_frames = int(sample_rate * seconds)
        silence = (b"\x00\x00") * n_frames
        wf.writeframes(silence)
    return buf.getvalue()


def test_voice_chat_end_to_end_schema():
    os.environ["MOCK_MODELS"] = "1"

    # Import after setting MOCK_MODELS so startup uses mocks.
    from backend.main import app

    with TestClient(app) as client:
        wav_bytes = _make_wav_bytes()
        files = {"audio": ("test.wav", wav_bytes, "audio/wav")}

        res = client.post("/voice-chat", files=files)
        assert res.status_code == 200, res.text

        data = res.json()
        assert "transcript" in data and isinstance(data["transcript"], str)
        assert "reply_text" in data and isinstance(data["reply_text"], str)
        assert "audio_url" in data and isinstance(data["audio_url"], str)

        audio_res = client.get(data["audio_url"])
        assert audio_res.status_code == 200
        assert audio_res.headers.get("content-type", "").startswith("audio/wav")

