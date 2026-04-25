from pydantic import BaseModel


class VoiceChatResponse(BaseModel):
    transcript: str
    reply_text: str
    audio_url: str

