from google import genai

from app.core.config import Settings
from app.stt.base import Transcriber
from app.stt.fake import FakeTranscriber
from app.stt.gemini import GeminiTranscriber


def build_transcriber(settings: Settings, client: genai.Client | None = None) -> Transcriber:
    if settings.stt_provider == "fake":
        return FakeTranscriber(settings.stt_fake_script, cycle=True)
    key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None
    return GeminiTranscriber(api_key=key, model=settings.stt_model, client=client)
