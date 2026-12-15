"""Manual hand-off: the pipeline writes the prompt queue, YOU (or Claude with a media connector,
or any web tool — Midjourney, Kling, Veo, Runway, Higgsfield…) drop the result at the expected path."""
from __future__ import annotations

from pathlib import Path

from .base import Ctx, Provider


class Manual(Provider):
    name = "manual"
    kinds = ("image", "video", "voice")

    def generate(self, job: dict, out_base: Path, ctx: Ctx) -> Path | None:
        return self.existing(job, out_base)
