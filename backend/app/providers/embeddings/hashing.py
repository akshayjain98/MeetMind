"""Deterministic feature-hashing embedder: offline, instant, lexical only (not semantic).

Used by tests and for keyless local development. Texts that share words land close together, so
retrieval behaves sensibly enough to test the pipeline end to end.
"""

import hashlib
import itertools
import math
import re
from collections.abc import Sequence

_TOKEN = re.compile(r"[a-z0-9]+")


class HashingEmbeddingProvider:
    def __init__(self, dimensions: int = 256) -> None:
        self._dims = dimensions

    @property
    def model_id(self) -> str:
        return f"hash:v1@{self._dims}"

    @property
    def dimensions(self) -> int:
        return self._dims

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self._dims
        tokens = _TOKEN.findall(text.lower())
        for token in tokens + [f"{a}_{b}" for a, b in itertools.pairwise(tokens)]:
            digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "little") % self._dims
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[bucket] += sign
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed(text)
