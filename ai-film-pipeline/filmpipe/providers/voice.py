"""Voice providers (template §5: generate audio BEFORE video).

edge_tts    free, no key, good Hindi + English drafts / animatics. Unofficial Microsoft
            endpoint via the `edge-tts` package — fine for drafts, check terms before a release.
elevenlabs  the Bible's choice for final narration. Needs ELEVENLABS_API_KEY.

Both are written from public docs and unit-tested against fakes only; run ONE line
first (`filmpipe run … --until vo` on a one-beat script) before spending real credits.
"""
from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from ..util import PipelineError
from .base import Ctx, Provider

EDGE_DEFAULT_VOICES = {"hi": "hi-IN-MadhurNeural", "en": "en-IN-PrabhatNeural"}


def _out(out_base: Path, ext: str) -> Path:
    return out_base.parent / (out_base.name + ext)


class EdgeTTS(Provider):
    name = "edge_tts"
    kinds = ("voice",)
    ext = ".mp3"

    def __init__(self, module: Any = None):
        self._module = module

    def generate(self, job: dict, out_base: Path, ctx: Ctx) -> Path | None:
        mod = self._module
        if mod is None:
            try:
                import edge_tts as mod  # type: ignore[no-redef]
            except ImportError as e:
                raise PipelineError("edge_tts provider needs `pip install edge-tts`") from e
        v = job.get("voice") or {}
        voice = v.get("voice") or EDGE_DEFAULT_VOICES.get(job["lang"])
        if not voice:
            raise PipelineError(f"no edge voice for language `{job['lang']}` — set voices.{job['lang']}.voice in series.yaml")
        out = _out(out_base, self.ext)
        out.parent.mkdir(parents=True, exist_ok=True)
        comm = mod.Communicate(job["text"], voice, rate=v.get("rate", "+0%"), pitch=v.get("pitch", "+0Hz"))
        try:
            asyncio.run(comm.save(str(out)))
        except Exception as e:  # network / service errors surface as many types
            raise PipelineError(f"edge_tts failed for {job['id']}: {e}") from e
        return out


class ElevenLabs(Provider):
    name = "elevenlabs"
    kinds = ("voice",)
    ext = ".mp3"
    URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128"

    def __init__(self, opener: Callable[..., Any] | None = None, api_key: str | None = None):
        self._open = opener or urllib.request.urlopen
        self._key = api_key

    def generate(self, job: dict, out_base: Path, ctx: Ctx) -> Path | None:
        key = self._key or os.environ.get("ELEVENLABS_API_KEY")
        if not key:
            raise PipelineError("set ELEVENLABS_API_KEY to use the elevenlabs provider")
        v = job.get("voice") or {}
        voice_id = v.get("voice_id")
        if not voice_id:
            raise PipelineError(f"voices.{job['lang']}.voice_id missing in series.yaml")
        body = {
            "text": job["text"],
            "model_id": v.get("model_id", "eleven_multilingual_v2"),
            "voice_settings": {"stability": v.get("stability", 0.5), "similarity_boost": v.get("similarity_boost", 0.75)},
        }
        req = urllib.request.Request(
            self.URL.format(voice_id=voice_id), data=json.dumps(body).encode(), method="POST",
            headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
        )
        try:
            with self._open(req, timeout=120) as r:
                audio = r.read()
        except urllib.error.HTTPError as e:
            raise PipelineError(f"elevenlabs HTTP {e.code} for {job['id']}: {e.read()[:200]!r}") from e
        except urllib.error.URLError as e:
            raise PipelineError(f"elevenlabs unreachable for {job['id']}: {e.reason}") from e
        if not audio:
            raise PipelineError(f"elevenlabs returned empty audio for {job['id']}")
        out = _out(out_base, self.ext)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(audio)
        return out
