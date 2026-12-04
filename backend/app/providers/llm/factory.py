from google import genai

from app.core.config import Settings
from app.providers.llm.base import LLMProvider
from app.providers.llm.fake import FakeLLM
from app.providers.llm.gemini import GeminiLLM


def build_llm(settings: Settings, client: genai.Client | None = None) -> LLMProvider:
    if settings.llm_provider == "fake":
        return FakeLLM(delay_s=0.02)
    key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None
    return GeminiLLM(api_key=key, model=settings.llm_model, client=client)
