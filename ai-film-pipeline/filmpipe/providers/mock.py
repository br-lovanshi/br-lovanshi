"""Mock provider: fast placeholder media so the WHOLE pipeline (gates, timing, assembly,
mix, captions) can be exercised with zero credits. Output is deliberately obvious
placeholders — never ship it."""
from __future__ import annotations

import math
import struct
import wave
import zlib
from pathlib import Path

from ..util import PipelineError, run, sha
from .base import Ctx, Provider


def _with(base: Path, ext: str) -> Path:
    return base.parent / (base.name + ext)


def _size(aspect: str, long_side: int = 640) -> tuple[int, int]:
    a, b = (int(x) for x in aspect.split(":"))
    if a >= b:
        return long_side, max(2, (long_side * b // a) // 2 * 2)
    return max(2, (long_side * a // b) // 2 * 2), long_side


def write_png(path: Path, w: int, h: int, seed: str, label: str = "") -> None:
    hue = int(sha(seed, n=6), 16)
    base = tuple(((hue >> sh) & 0xFF) // 2 + 60 for sh in (16, 8, 0))
    try:  # nicer placeholder when Pillow is around
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (w, h), base)
        d = ImageDraw.Draw(img)
        for i in range(0, h, 4):  # vertical gradient
            f = i / h
            d.line([(0, i), (w, i)], fill=tuple(int(c * (1.0 - 0.5 * f)) for c in base))
        d.text((12, 12), label or seed, fill=(255, 255, 255))
        img.save(path)
        return
    except ImportError:
        pass
    rows = bytearray()
    for y in range(h):
        f = 1.0 - 0.5 * y / h
        px = bytes(int(c * f) for c in base) * w
        rows += b"\x00" + px

    def chunk(tag: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))
    path.write_bytes(png)


def write_tone(path: Path, seconds: float, freq: float, amp: float = 0.25, sr: int = 48000) -> None:
    n = max(1, int(seconds * sr))
    fade = min(n // 10, sr // 20)
    frames = bytearray()
    for i in range(n):
        env = min(1.0, i / fade if fade else 1.0, (n - i) / fade if fade else 1.0)
        frames += struct.pack("<h", int(32767 * amp * env * math.sin(2 * math.pi * freq * i / sr)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(bytes(frames))


class Mock(Provider):
    name = "mock"
    kinds = ("image", "video", "voice")

    def generate(self, job: dict, out_base: Path, ctx: Ctx) -> Path | None:
        out_base.parent.mkdir(parents=True, exist_ok=True)
        stage = job["stage"]
        if stage in ("refs", "keyframes"):
            out = _with(out_base, ".png")
            w, h = _size(job["aspect"])
            write_png(out, w, h, job["id"], job.get("mock_label", job["id"]))
            return out
        if stage == "vo":
            out = _with(out_base, ".wav")
            freq = 220.0 if job["lang"] == "hi" else 180.0
            write_tone(out, job["est_dur"], freq)
            return out
        if stage == "clips":
            frame = ctx.find(job["start_frame"], "keyframes")
            if frame is None:
                raise PipelineError(f"mock clip {job['id']}: start frame missing")
            out = _with(out_base, ".mp4")
            g = job["gen_dur"]
            w, h = _size(job["aspect"])
            vf = (f"scale={w * 2}:{h * 2},crop=w=iw*0.9:h=ih*0.9:x='(iw-ow)*t/{g}':y='(ih-oh)/2',"
                  f"scale={w}:{h},format=yuv420p")
            run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "24", "-t", str(g), "-i", str(frame),
                 "-vf", vf, "-r", "24", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)],
                what=f"mock clip {job['id']}")
            return out
        raise PipelineError(f"mock: no generator for stage {stage}")


def make_beds(audio_dir: Path, seconds: float) -> None:
    """Placeholder ambience + score so the 4-layer mix path runs end-to-end."""
    (audio_dir / "sfx_ambience").mkdir(parents=True, exist_ok=True)
    (audio_dir / "music").mkdir(parents=True, exist_ok=True)
    amb, mus = audio_dir / "sfx_ambience" / "ambience.wav", audio_dir / "music" / "score.wav"
    if not amb.exists():
        write_tone(amb, min(seconds, 30), 55.0, amp=0.2)
    if not mus.exists():
        write_tone(mus, min(seconds, 30), 330.0, amp=0.2)
