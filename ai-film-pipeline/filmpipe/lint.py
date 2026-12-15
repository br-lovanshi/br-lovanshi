"""QA lint — the two source docs' rules, as executable checks.

Errors block generation spend; warnings are advice. Run via `filmpipe check`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .config import SHOT_RE, Episode, Series
from .plan import Shot
from .timing import max_clip, word_budget


@dataclass
class Issue:
    level: str  # error | warn
    code: str
    where: str
    msg: str

    def __str__(self) -> str:
        return f"{self.level.upper():5} {self.code:<14} {self.where}: {self.msg}"


def lint_script(series: Series, ep: Episode, shots: list[Shot], *, strict: bool = False) -> list[Issue]:
    cfg = series.cfg
    bible = series.bible
    out: list[Issue] = []

    def add(level: str, code: str, where: str, msg: str) -> None:
        out.append(Issue(level, code, where, msg))

    if str(cfg["aspect_ratio"]) not in bible.style:
        add("warn", "W_STYLE_AR", "bible.yaml style",
            f"[STYLE_LOCK] should end with the aspect ratio ({cfg['aspect_ratio']}) — template §4")

    banned = [p.lower() for p in cfg["banned_phrases"]]
    langs = set(series.languages)
    seen_ids: set[str] = set()

    for scene in ep.scenes:
        if not scene.beats:
            add("warn", "W_OUTLINE_ONLY", f"scene {scene.num}", "no beats yet — run `filmpipe draft` for this scene")
            continue
        if scene.location and scene.location not in bible.locations:
            add("error", "E_REF", f"scene {scene.num}", f"unknown location `{scene.location}`")
        if not scene.key_light and any(b.kind == "ai" for b in scene.beats):
            add("warn", "W_NO_LIGHT", f"scene {scene.num}",
                "no key_light set — consecutive shots may flip light direction (template §7A)")

    for s in shots:
        b = s.beat
        where = b.id
        if not SHOT_RE.match(b.id) or b.id in seen_ids:
            add("error", "E_SHOT_ID", where, "shot id malformed or duplicated")
        seen_ids.add(b.id)

        # references exist
        if b.kind == "ai":
            if not b.location:
                add("error", "E_REF", where, "ai beat has no location (set on scene or beat)")
            elif b.location not in bible.locations:
                add("error", "E_REF", where, f"unknown location `{b.location}`")
            for c in b.chars:
                if c not in bible.characters:
                    add("error", "E_REF", where, f"unknown character `{c}`")
            for p in b.props:
                if p not in bible.props:
                    add("error", "E_REF", where, f"unknown prop `{p}`")
            if not b.framing:
                add("warn", "W_FRAMING", where, "no framing — shot size/angle must lead the prompt (template §7A)")
            if not b.motion and not b.env_motion:
                add("warn", "W_NO_MOTION", where, "no motion/env_motion — video prompt needs ≥1 subtle moving element")
            elif not b.env_motion:
                add("warn", "W_NO_ENV", where, "no env_motion — add one background motion (template §7B)")
            if re.search(r"\band\b|\+|,", b.camera or ""):
                add("warn", "W_CAMERA_COMBO", where, f"camera `{b.camera}` looks like two moves — use one (template §7B)")
            if b.light and b.scene and b.light != s.scene.key_light and s.scene.key_light:
                add("warn", "W_LIGHT_SHIFT", where, "per-beat light differs from the scene key light — keep direction consistent")
        elif not (b.action or b.note):
            add("warn", "W_STILL", where, "still beat has no action/note describing the asset to supply")

        # language / VO hygiene
        for lang, text in b.vo.items():
            if lang not in langs:
                add("error", "E_LANG", where, f"vo language `{lang}` not in series languages {sorted(langs)}")
            low = text.lower()
            for ph in banned:
                if ph in low:
                    add("error", "E_BANNED", where, f"cliché phrase `{ph}` in {lang} VO (template §3B)")
            if re.search(r"\d", text):
                add("warn", "W_DIGITS", where, f"digits in {lang} VO — spell numbers out for natural TTS (template §5)")
            if "[VERIFY" in text.upper():
                add("error" if strict else "warn", "W_VERIFY", where, f"unverified placeholder in {lang} VO — resolve before locking")
        if b.vo and langs - set(b.vo) and len(langs) > 1:
            add("warn", "W_VO_MISSING", where, f"VO missing for {sorted(langs - set(b.vo))}")
        if not b.vo and b.duration is None:
            add("warn", "W_SILENT_DUR", where, f"silent beat without `duration` — defaulting to {cfg['timing']['silent_default']}s")

        # clip-length rule
        limit = max_clip(b, cfg)
        if s.dur > limit + 1e-6:
            hints = ", ".join(f"{l}≤{word_budget(l, cfg, b.establishing)} words" for l in b.vo) or "shorten duration"
            add("error", "E_CLIP_LONG", where,
                f"shot is {s.dur:.2f}s > {limit:.1f}s clip limit — split the beat ({hints})")

    # revelation → breathing room (template §3A)
    for i, s in enumerate(shots):
        if s.beat.revelation:
            nxt = shots[i + 1] if i + 1 < len(shots) else None
            if nxt is None or nxt.beat.vo or nxt.dur < 2.0:
                add("warn", "W_NO_PAUSE", s.id, "revelation should be followed by a silent beat of ≥2 s")

    # AI visual fatigue (template §3A)
    run = 0.0
    limit_s = float(cfg["timing"]["visual_fatigue_seconds"])
    flagged = False
    for s in shots:
        if s.beat.kind == "still":
            run, flagged = 0.0, False
        else:
            run += s.dur
            if run > limit_s and not flagged:
                add("warn", "W_FATIGUE", s.id,
                    f">{limit_s:.0f}s of pure AI footage — cut in a map, archival still or typography card")
                flagged = True
    return out


def lint_jobs(series: Series, jobs: list[dict]) -> list[Issue]:
    """Prompts must carry locks verbatim; video prompts must not re-describe statics."""
    bible = series.bible
    out: list[Issue] = []
    static = [(n, bible.lock(n)) for n in [*bible.characters, *bible.locations]]
    for j in jobs:
        if j["stage"] == "keyframes" and j.get("kind") == "ai":
            for r in j["refs"]:
                name = r.rsplit("/", 1)[-1]
                if name in bible.names() and bible.lock(name) not in j["prompt"]:
                    out.append(Issue("error", "E_LOCK_VERBATIM", j["id"], f"{name} lock text not found verbatim in prompt"))
            if bible.style not in j["prompt"]:
                out.append(Issue("error", "E_LOCK_VERBATIM", j["id"], "[STYLE_LOCK] not found verbatim in prompt"))
        if j["stage"] == "clips":
            for name, text in static:
                if text[:40] and text[:40] in j["prompt"]:
                    out.append(Issue("error", "E_VIDEO_STATIC", j["id"], f"video prompt re-describes {name} (template §0.3)"))
    return out
