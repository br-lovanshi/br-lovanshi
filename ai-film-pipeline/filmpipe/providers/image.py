"""Image providers: Gemini and OpenAI. Used for ref sheets (character / location / prop) and keyframes.

Reference images (approved ref sheets) are sent with every keyframe prompt so looks stay consistent.
Neither API has a negative-prompt field, so the bible's `negative` list is appended as an "Avoid:" sentence.

Written from public API docs; unit-tested against fakes only. Model names change often — set them in
series.yaml under `image:` (gemini_model / openai_model). Generate ONE ref sheet first before a big run.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable

from ..util import PipelineError
from .base import Ctx, Provider

MAX_REFS = 6


def _out(out_base: Path, ext: str) -> Path:
    return out_base.parent / (out_base.name + ext)


def _prompt(job: dict) -> str:
    neg = job.get("negative") or []
    return job["prompt"] + (" Avoid: " + "; ".join(neg) + "." if neg else "")


def _ref_files(job: dict, ctx: Ctx) -> list[Path]:
    """Approved ref images for this job's CHAR_/LOC_/PROP_ names (chars first; capped)."""
    found = [ctx.find(r, "refs") for r in job.get("refs", [])]
    return [f for f in found if f is not None][:MAX_REFS]


def _http(opener: Callable[..., Any], req: urllib.request.Request, who: str, job_id: str) -> bytes:
    try:
        with opener(req, timeout=180) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise PipelineError(f"{who} HTTP {e.code} for {job_id}: {e.read()[:300]!r}") from e
    except urllib.error.URLError as e:
        raise PipelineError(f"{who} unreachable for {job_id}: {e.reason}") from e


class Gemini(Provider):
    name = "gemini"
    kinds = ("image",)
    ext = ".png"
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, opener: Callable[..., Any] | None = None, api_key: str | None = None, model: str | None = None):
        self._open = opener or urllib.request.urlopen
        self._key = api_key
        self._model = model

    def generate(self, job: dict, out_base: Path, ctx: Ctx) -> Path | None:
        key = self._key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise PipelineError("set GEMINI_API_KEY to use the gemini provider")
        cfg = ctx.series.cfg.get("image", {}) if ctx.series else {}
        model = self._model or cfg.get("gemini_model", "gemini-2.5-flash-image")
        parts: list[dict] = [{"text": _prompt(job)}]
        for f in _ref_files(job, ctx):
            mime = mimetypes.guess_type(f.name)[0] or "image/png"
            parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(f.read_bytes()).decode()}})
        body = {"contents": [{"parts": parts}],
                "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": job["aspect"]}}}
        req = urllib.request.Request(self.URL.format(model=model), data=json.dumps(body).encode(), method="POST",
                                     headers={"x-goog-api-key": key, "Content-Type": "application/json"})
        resp = json.loads(_http(self._open, req, "gemini", job["id"]))
        img, said = None, []
        for cand in resp.get("candidates", []):
            for p in (cand.get("content") or {}).get("parts", []):
                d = p.get("inlineData") or p.get("inline_data")
                if d and d.get("data"):
                    img = base64.b64decode(d["data"])
                elif p.get("text"):
                    said.append(p["text"])
        if img is None:
            why = " ".join(said)[:200] or (resp.get("promptFeedback") or resp.get("candidates") or "no image returned")
            raise PipelineError(f"gemini returned no image for {job['id']}: {why}")
        out = _out(out_base, self.ext)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(img)
        return out


class OpenAIImage(Provider):
    name = "openai"
    kinds = ("image",)
    ext = ".png"
    GEN = "https://api.openai.com/v1/images/generations"
    EDIT = "https://api.openai.com/v1/images/edits"

    def __init__(self, opener: Callable[..., Any] | None = None, api_key: str | None = None, model: str | None = None):
        self._open = opener or urllib.request.urlopen
        self._key = api_key
        self._model = model

    @staticmethod
    def size_for(aspect: str) -> str:
        a, b = (int(x) for x in aspect.split(":"))
        return "1024x1024" if a == b else ("1536x1024" if a > b else "1024x1536")  # 16:9 is cropped in assembly

    def generate(self, job: dict, out_base: Path, ctx: Ctx) -> Path | None:
        key = self._key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise PipelineError("set OPENAI_API_KEY to use the openai provider")
        cfg = ctx.series.cfg.get("image", {}) if ctx.series else {}
        model = self._model or cfg.get("openai_model", "gpt-image-1")
        size = self.size_for(job["aspect"])
        refs = _ref_files(job, ctx)
        if refs:  # edits endpoint takes reference images as multipart `image[]`
            boundary = uuid.uuid4().hex
            chunks: list[bytes] = []

            def field(name: str, value: str) -> None:
                chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())

            field("model", model)
            field("prompt", _prompt(job))
            field("size", size)
            for f in refs:
                mime = mimetypes.guess_type(f.name)[0] or "image/png"
                chunks.append((f'--{boundary}\r\nContent-Disposition: form-data; name="image[]"; filename="{f.name}"\r\n'
                               f"Content-Type: {mime}\r\n\r\n").encode() + f.read_bytes() + b"\r\n")
            chunks.append(f"--{boundary}--\r\n".encode())
            req = urllib.request.Request(self.EDIT, data=b"".join(chunks), method="POST", headers={
                "Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={boundary}"})
        else:
            body = {"model": model, "prompt": _prompt(job), "size": size, "n": 1}
            req = urllib.request.Request(self.GEN, data=json.dumps(body).encode(), method="POST", headers={
                "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        resp = json.loads(_http(self._open, req, "openai", job["id"]))
        data = (resp.get("data") or [{}])[0]
        if not data.get("b64_json"):
            raise PipelineError(f"openai returned no image for {job['id']}: {str(resp)[:200]}")
        out = _out(out_base, self.ext)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(data["b64_json"]))
        return out
