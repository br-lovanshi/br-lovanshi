"""Audio-first timing (template §0 rule 4): estimate VO length, then replace with measured."""
from __future__ import annotations

import math
import re

from .config import Beat

_ELLIPSIS = re.compile(r"\.\.\.|…")
_SENT_END = re.compile(r"[.!?।]+(?=\s|$)")
_COMMA = re.compile(r"[,;:—–]")


def wps(lang: str, cfg: dict) -> float:
    t = cfg["timing"]
    return float(t["wps"].get(lang, t["default_wps"]))


def estimate_vo(text: str, lang: str, cfg: dict) -> float:
    """Words / words-per-second + a pause per comma, sentence end and ellipsis."""
    t = cfg["timing"]
    p = t["pause"]
    ell = len(_ELLIPSIS.findall(text))
    clean = _ELLIPSIS.sub(" ", text)
    words = len([w for w in clean.split() if re.search(r"\w", w)])  # a lone dash is not a word
    secs = words / wps(lang, cfg)
    secs += ell * p["ellipsis"]
    secs += len(_SENT_END.findall(clean)) * p["sentence"]
    secs += len(_COMMA.findall(clean)) * p["comma"]
    return round(secs, 2)


def snap(seconds: float, fps: float) -> float:
    """Round UP to a whole number of frames so segments concat frame-exactly."""
    return round(math.ceil(seconds * fps - 1e-6) / fps, 4)


def beat_duration(beat: Beat, vo_durs: dict[str, float], cfg: dict) -> float:
    """Shot length: longest VO across languages + lead-in + pad (floor: clip.min / beat.duration)."""
    t = cfg["timing"]
    if beat.vo:
        longest = max(vo_durs[lang] for lang in beat.vo if lang in vo_durs)
        d = max(longest + t["lead_in"] + t["pad"], t["clip"]["min"], beat.duration or 0.0)
    else:
        d = beat.duration if beat.duration else t["silent_default"]
    return snap(d, float(cfg["fps"]))


def gen_duration(dur: float, cfg: dict) -> int:
    """Smallest length the video generator supports that covers `dur` (trimmed in assembly)."""
    opts = sorted(cfg["timing"]["generator_durations"])
    for o in opts:
        if o >= dur:
            return o
    return opts[-1]


def max_clip(beat: Beat, cfg: dict) -> float:
    c = cfg["timing"]["clip"]
    return float(c["establishing_max"] if beat.establishing else c["max"])


def word_budget(lang: str, cfg: dict, establishing: bool = False) -> int:
    """Max VO words that still fit the clip limit — used in the drafting prompt and lint hints."""
    t = cfg["timing"]
    limit = t["clip"]["establishing_max"] if establishing else t["clip"]["max"]
    room = limit - t["lead_in"] - t["pad"]
    # leave ~0.7 s for sentence pauses
    return max(3, int((room - 0.7) * wps(lang, cfg)))
