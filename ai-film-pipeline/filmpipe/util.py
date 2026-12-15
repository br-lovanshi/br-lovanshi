"""Small shared helpers: hashing, atomic writes, subprocess, ffprobe."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Iterator


class PipelineError(Exception):
    """Any user-facing pipeline failure (bad config, missing tool, provider error)."""


def sha(*parts: Any, n: int = 12) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, ensure_ascii=False, default=str).encode())
        h.update(b"\x00")
    return h.hexdigest()[:n]


def file_sig(path: Path) -> str:
    """Content signature of a file (size + sha of first 1 MiB). Empty if missing."""
    if not path.is_file():
        return ""
    with path.open("rb") as f:
        head = f.read(1 << 20)
    return f"{path.stat().st_size}-{hashlib.sha256(head).hexdigest()[:10]}"


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json(path: Path, obj: Any) -> None:
    write_text(path, json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def read_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def have(binary: str) -> bool:
    return shutil.which(binary) is not None


def need(binary: str) -> None:
    if not have(binary):
        raise PipelineError(f"`{binary}` not found on PATH (needed for this step)")


def run(cmd: list[str], *, what: str = "") -> subprocess.CompletedProcess:
    need(cmd[0])
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        tail = "\n".join(p.stderr.strip().splitlines()[-12:])
        raise PipelineError(f"{what or cmd[0]} failed (exit {p.returncode}):\n{tail}")
    return p


def probe_duration(path: Path) -> float:
    p = run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        what=f"ffprobe {path.name}",
    )
    try:
        return float(p.stdout.strip())
    except ValueError as e:
        raise PipelineError(f"could not read duration of {path}") from e


def probe_streams(path: Path) -> list[str]:
    p = run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
        what=f"ffprobe {path.name}",
    )
    return [s for s in p.stdout.split() if s]


def shot_letters() -> Iterator[str]:
    """A..Z, then AA..AZ, BA.. — keeps IDs `S<scene><letters>` unique past 26 beats."""
    import string

    for c in string.ascii_uppercase:
        yield c
    for a in string.ascii_uppercase:
        for b in string.ascii_uppercase:
            yield a + b
