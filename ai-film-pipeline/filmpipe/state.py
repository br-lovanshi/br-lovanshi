"""Job store: what has been planned / generated / approved, persisted as JSON.

Idempotent by design — re-planning never regenerates anything unless a job's
inputs (prompt, refs, voice, start frame, generator length) actually changed,
in which case a finished job turns `stale` and waits for an explicit decision
(`approve` = keep as is, `reject` = regenerate).
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterable

from .util import PipelineError, read_json, sha, write_json

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
VIDEO_EXTS = (".mp4", ".mov", ".webm", ".mkv")
AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".flac", ".ogg")
EXTS = {"refs": IMAGE_EXTS, "keyframes": IMAGE_EXTS, "clips": VIDEO_EXTS, "vo": AUDIO_EXTS}

STATUSES = ("planned", "done", "approved", "stale", "failed")
NOT_HASHED = {"status", "attempt", "error", "hash", "dur", "est_dur"}


class Store:
    def __init__(self, path: Path, root: Path):
        self.path = path
        self.root = root  # series root: all job paths are relative to it
        self.jobs: dict[str, dict] = (read_json(path, {}) or {}).get("jobs", {})

    # ---- persistence
    def save(self) -> None:
        write_json(self.path, {"jobs": self.jobs})

    # ---- planning
    def sync(self, planned: Iterable[dict], prune: bool = True) -> None:
        seen = set()
        for p in planned:
            seen.add(p["id"])
            h = sha({k: v for k, v in p.items() if k not in NOT_HASHED})
            old = self.jobs.get(p["id"])
            if old is None:
                self.jobs[p["id"]] = {**p, "hash": h, "status": "planned", "attempt": 1, "error": ""}
                continue
            keep = {k: old.get(k) for k in ("status", "attempt", "error")}
            changed = old.get("hash") != h
            old.clear()
            old.update({**p, "hash": h, **keep})
            if changed and old["status"] in ("done", "approved"):
                old["status"] = "stale"
            elif changed and old["status"] == "failed":
                old["status"] = "planned"
        if prune:
            for jid in [j for j in self.jobs if j not in seen]:
                del self.jobs[jid]  # beat removed from script; files on disk are left alone

    # ---- queries
    def get(self, jid: str) -> dict:
        try:
            return self.jobs[jid]
        except KeyError as e:
            raise PipelineError(f"unknown job `{jid}`") from e

    def by_stage(self, stage: str) -> list[dict]:
        return [j for j in self.jobs.values() if j["stage"] == stage]

    def stem(self, job: dict) -> str:
        s = job["out_stem"]
        return f"{s}_v{job['attempt']}" if job.get("versioned") else s

    def find_out(self, job: dict) -> Path | None:
        return find_file(self.root, self.stem(job), EXTS[job["stage"]])

    def status_map(self) -> dict[str, str]:
        return {jid: j["status"] for jid, j in self.jobs.items()}

    # ---- transitions
    def collect(self) -> int:
        """planned/failed jobs whose output file already exists → done (drop-in files from any tool)."""
        n = 0
        for j in self.jobs.values():
            if j["status"] in ("planned", "failed") and self.find_out(j):
                j["status"], j["error"] = "done", ""
                n += 1
        return n

    def mark_done(self, jid: str) -> None:
        j = self.get(jid)
        j["status"], j["error"] = "done", ""

    def mark_failed(self, jid: str, err: str) -> None:
        j = self.get(jid)
        j["status"], j["error"] = "failed", err[:500]

    def approve(self, jid: str) -> None:
        j = self.get(jid)
        if j["status"] not in ("done", "stale", "approved"):
            raise PipelineError(f"`{jid}` is {j['status']}: nothing to approve yet")
        j["status"] = "approved"

    def reject(self, jid: str) -> None:
        """Archive the current output and queue a fresh attempt."""
        j = self.get(jid)
        out = self.find_out(j)
        if out and not j.get("versioned"):
            arch = out.parent / "_rejected"
            arch.mkdir(exist_ok=True)
            shutil.move(str(out), arch / f"{out.stem}_a{j['attempt']}{out.suffix}")
        j["attempt"] += 1
        j["status"], j["error"] = "planned", ""


def find_file(root: Path, stem: str, exts: tuple[str, ...]) -> Path | None:
    for ext in exts:
        p = root / f"{stem}{ext}"
        if p.is_file() and p.stat().st_size > 0:
            return p
    return None
