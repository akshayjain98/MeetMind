"""One Gemini client shared by transcription, embeddings and the LLM.

Sharing matters for latency. Each ``genai.Client`` has its own HTTP connection pool, and httpx
drops idle connections after 5 s by default, so a separate client per provider meant most
answer and query-embedding requests opened a fresh TLS connection (~100-300 ms). With one pool
and a longer keep-alive, the steady stream of transcription calls keeps connections warm for
everything else.
"""

import httpx
from google import genai
from google.genai import types

from app.core.config import Settings

KEEPALIVE_EXPIRY_S = 120.0


def build_gemini_client(settings: Settings) -> genai.Client | None:
    """None when no API key is configured: providers then report a clear "key not set" error."""
    key = settings.gemini_api_key.get_secret_value().strip() if settings.gemini_api_key else ""
    if not key:
        return None
    limits = httpx.Limits(
        max_connections=None, max_keepalive_connections=20, keepalive_expiry=KEEPALIVE_EXPIRY_S
    )
    return genai.Client(
        api_key=key,
        http_options=types.HttpOptions(async_client_args={"limits": limits}),
    )
