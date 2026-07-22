"""Embedding provider contracts and the local Stage 13 bootstrap provider."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol, Sequence


EMBEDDING_DIMS = 1536
_FEATURE_PATTERN = re.compile(r"\w+", re.UNICODE)
_ALGORITHM_VERSION = "local-deterministic-v1"


class TextEmbeddingProvider(Protocol):
    def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]:
        ...


def _features(text: str) -> tuple[str, ...]:
    normalized = " ".join(text.casefold().split())
    tokens = _FEATURE_PATTERN.findall(normalized)
    if not tokens:
        return (f"{_ALGORITHM_VERSION}:empty",)

    features: list[str] = []
    for token in tokens:
        features.append(f"{_ALGORITHM_VERSION}:token:{token}")
        for width in (2, 3):
            if len(token) < width:
                continue
            features.extend(
                f"{_ALGORITHM_VERSION}:char{width}:{token[index:index + width]}"
                for index in range(len(token) - width + 1)
            )
    return tuple(features)


class LocalDeterministicEmbeddingProvider:
    """Generate stable local vectors for pipeline validation.

    This is a deterministic feature-hashing adapter, not a semantic model.
    It exists so private content stays local while the vector pipeline is
    validated end to end.
    """

    def embed(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        if isinstance(texts, (str, bytes)) or not isinstance(texts, Sequence):
            raise ValueError("texts must be a sequence of strings")

        vectors: list[tuple[float, ...]] = []
        for text in texts:
            if not isinstance(text, str):
                raise ValueError("texts must contain only strings")
            values = [0.0] * EMBEDDING_DIMS
            for feature in _features(text):
                digest = hashlib.sha256(feature.encode("utf-8")).digest()
                bucket = int.from_bytes(digest[:8], "big") % EMBEDDING_DIMS
                values[bucket] += 1.0 if digest[8] & 1 else -1.0

            norm = math.sqrt(sum(value * value for value in values))
            if not math.isfinite(norm) or norm == 0.0:
                values[0] = 1.0
                norm = 1.0
            vectors.append(tuple(value / norm for value in values))
        return tuple(vectors)


def build_embedding_provider(name: str) -> TextEmbeddingProvider:
    normalized = name.strip().casefold()
    if normalized in {"local", "local_deterministic", "local-hash"}:
        return LocalDeterministicEmbeddingProvider()
    raise ValueError(f"unsupported_embedding_provider:{name}")
