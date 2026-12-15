"""Provider interface.

A provider turns one job into a file. `generate()` returns the written Path, or
None when the output is not available yet (manual hand-off). Providers never
touch job status; the pipeline does.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..config import Series
from ..state import EXTS, find_file


@dataclass
class Ctx:
    series: Series

    @property
    def root(self) -> Path:
        return self.series.root

    def find(self, rel_stem: str, stage: str) -> Path | None:
        """Existing file for a root-relative stem, any extension valid for `stage`."""
        return find_file(self.root, rel_stem, EXTS[stage])


class Provider:
    name = ""
    kinds: tuple[str, ...] = ()
    ext = ""

    def generate(self, job: dict, out_base: Path, ctx: Ctx) -> Path | None:  # pragma: no cover - interface
        raise NotImplementedError

    @staticmethod
    def existing(job: dict, out_base: Path) -> Path | None:
        return find_file(out_base.parent, out_base.name, EXTS[job["stage"]])
