from google import genai

from app.core.config import Settings
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.embeddings.gemini import GeminiEmbeddingProvider
from app.providers.embeddings.hashing import HashingEmbeddingProvider


def build_embedding_provider(
    settings: Settings, client: genai.Client | None = None
) -> EmbeddingProvider:
    if settings.embedding_provider == "hash":
        return HashingEmbeddingProvider(dimensions=settings.embedding_dimensions)
    key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None
    return GeminiEmbeddingProvider(
        api_key=key,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        client=client,
    )
