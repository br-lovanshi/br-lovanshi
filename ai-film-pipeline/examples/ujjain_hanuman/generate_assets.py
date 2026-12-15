#!/usr/bin/env python3
"""Generate voice + images from the filmpipe queue. Run from this folder (examples/ujjain_hanuman).

  pip install requests edge-tts
  export GEMINI_API_KEY=...        # key from a billing-enabled Google AI account (never commit it)
  python generate_assets.py            # all: refs -> keyframes -> voice
  python generate_assets.py images     # or: voice | refs | keyframes
Skips files that already exist. Afterwards: python -m filmpipe collect && python -m filmpipe approve refs keyframes
"""
import asyncio, base64, json, mimetypes, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
QUEUE = ROOT / "episodes/S01E01/generation_queue.json"
MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"


def gemini_image(prompt, negative, refs, aspect="16:9"):
    import requests
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        sys.exit("set GEMINI_API_KEY")
    parts = []
    for r in refs[:6]:
        p = ROOT / r
        if p.exists():
            mime = mimetypes.guess_type(p.name)[0] or "image/png"
            parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(p.read_bytes()).decode()}})
    text = prompt + (" Avoid: " + "; ".join(negative) + "." if negative else "")
    if parts:
        text = "Use the attached reference images for exact character/location/prop appearance. " + text
    parts.append({"text": text})
    body = {"contents": [{"parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}}}
    for attempt in range(4):
        r = requests.post(URL, headers={"x-goog-api-key": key}, json=body, timeout=180)
        if r.status_code == 429 and attempt < 3:
            time.sleep(20 * (attempt + 1)); continue
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
        for c in r.json().get("candidates", []):
            for p in c.get("content", {}).get("parts", []):
                d = p.get("inlineData") or p.get("inline_data")
                if d:
                    return base64.b64decode(d["data"])
        raise RuntimeError("no image in response: " + r.text[:300])


def images(stage):
    for it in [i for i in json.loads(QUEUE.read_text()) if i["stage"] == stage]:
        out = ROOT / it["expected_out"]
        if out.exists():
            print("skip", out.name); continue
        out.parent.mkdir(parents=True, exist_ok=True)
        print("gen ", it["id"], flush=True)
        try:
            out.write_bytes(gemini_image(it["prompt"], it.get("negative", []), it.get("refs", []), it.get("aspect", "16:9")))
        except Exception as e:
            print("  FAILED:", e)


def voice():
    import edge_tts
    items = [i for i in json.loads(QUEUE.read_text()) if i["stage"] == "vo"]

    async def one(it):
        out = ROOT / (it["out_stem"] + ".mp3")
        if out.exists():
            print("skip", out.name); return
        out.parent.mkdir(parents=True, exist_ok=True)
        print("vo  ", it["id"], flush=True)
        await edge_tts.Communicate(it["text"], it["voice"]["voice"]).save(str(out))

    async def main():
        for it in items:
            await one(it)
    asyncio.run(main())


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("all", "images", "refs"): images("refs")
    if what in ("all", "images", "keyframes"): images("keyframes")
    if what in ("all", "voice"): voice()
