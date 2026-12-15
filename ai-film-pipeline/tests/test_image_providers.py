import base64
import io
import json

import pytest

from filmpipe.pipeline import Pipeline
from filmpipe.providers.image import Gemini, OpenAIImage
from filmpipe.providers.mock import write_png
from filmpipe.util import PipelineError

PNG = b"\x89PNG-fake"


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _setup(series_dir):
    p = Pipeline(series_dir, "S01E01")
    p.plan()
    write_png(series_dir / "02_visual_bible/refs/CHAR_Barbarika.png", 32, 18, "x")
    return p, p.store.get("kf:S01C")


def test_gemini_request_has_prompt_refs_aspect_and_negative(series_dir):
    p, job = _setup(series_dir)
    seen = {}

    def opener(req, timeout):
        seen["url"], seen["h"], seen["b"] = req.full_url, dict(req.header_items()), json.loads(req.data)
        return Resp(json.dumps({"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(PNG).decode()}}]}}]}).encode())

    out = Gemini(opener=opener, api_key="k").generate(job, series_dir / "episodes/S01E01/04_shots/keyframes/S01C", p.ctx)
    assert out.read_bytes() == PNG
    assert "gemini-2.5-flash-image:generateContent" in seen["url"] and seen["h"]["X-goog-api-key"] == "k"
    parts = seen["b"]["contents"][0]["parts"]
    assert "Avoid:" in parts[0]["text"] and p.series.bible.characters["CHAR_Barbarika"] in parts[0]["text"]
    assert sum("inline_data" in x for x in parts) == 1  # only the ref that exists on disk
    assert seen["b"]["generationConfig"]["imageConfig"]["aspectRatio"] == "16:9"


def test_gemini_errors(series_dir):
    p, job = _setup(series_dir)
    ok_text = lambda req, timeout: Resp(json.dumps({"candidates": [{"content": {"parts": [{"text": "blocked"}]}}]}).encode())
    with pytest.raises(PipelineError, match="no image.*blocked"):
        Gemini(opener=ok_text, api_key="k").generate(job, series_dir / "x", p.ctx)
    import os
    old = {k: os.environ.pop(k, None) for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}
    try:
        with pytest.raises(PipelineError, match="GEMINI_API_KEY"):
            Gemini(opener=ok_text).generate(job, series_dir / "x", p.ctx)
    finally:
        os.environ.update({k: v for k, v in old.items() if v})


def test_openai_uses_edit_endpoint_with_refs_and_generation_without(series_dir):
    p, job = _setup(series_dir)
    seen = []

    def opener(req, timeout):
        seen.append((req.full_url, req.data))
        return Resp(json.dumps({"data": [{"b64_json": base64.b64encode(PNG).decode()}]}).encode())

    prov = OpenAIImage(opener=opener, api_key="k")
    out = prov.generate(job, series_dir / "a", p.ctx)
    assert out.read_bytes() == PNG and seen[0][0].endswith("/images/edits")
    assert b'name="image[]"' in seen[0][1] and b"1536x1024" in seen[0][1]
    ref_job = p.refs.get("ref:CHAR_Barbarika")
    prov.generate(ref_job, series_dir / "b", p.ctx)
    assert seen[1][0].endswith("/images/generations") and json.loads(seen[1][1])["model"] == "gpt-image-1"


def test_openai_size_mapping():
    assert OpenAIImage.size_for("16:9") == "1536x1024"
    assert OpenAIImage.size_for("9:16") == "1024x1536"
    assert OpenAIImage.size_for("1:1") == "1024x1024"
