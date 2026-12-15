"""Provider registry: names used in series.yaml → implementations."""
from __future__ import annotations

from ..util import PipelineError
from .base import Ctx, Provider
from .image import Gemini, OpenAIImage
from .manual import Manual
from .mock import Mock
from .voice import EdgeTTS, ElevenLabs

REGISTRY: dict[str, type[Provider]] = {
    "manual": Manual,
    "mock": Mock,
    "edge_tts": EdgeTTS,
    "elevenlabs": ElevenLabs,
    "gemini": Gemini,
    "openai": OpenAIImage,
}

# series.yaml `providers:` keys → job stages they serve
STAGE_KIND = {"refs": "image", "keyframes": "image", "clips": "video", "vo": "voice"}


def get_provider(name: str, kind: str) -> Provider:
    cls = REGISTRY.get(name)
    if cls is None:
        raise PipelineError(f"unknown provider `{name}` (have: {', '.join(sorted(REGISTRY))})")
    if kind not in cls.kinds:
        raise PipelineError(f"provider `{name}` cannot do {kind} (it does: {', '.join(cls.kinds)})")
    return cls()


__all__ = ["Ctx", "Provider", "get_provider", "STAGE_KIND", "REGISTRY"]
