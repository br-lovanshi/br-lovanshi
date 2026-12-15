"""Compile locked bible + script into shots, prompts and generation jobs.

Rules enforced here (template §0):
  * lock text is copied VERBATIM into every prompt that needs it (no synonyms)
  * image prompts = static composition; video prompts = ONLY motion
  * shot IDs S<scene><letter>; audio-first durations
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .config import Beat, Episode, Scene, Series
from .timing import beat_duration, estimate_vo, gen_duration
from .util import file_sig, sha, write_text

REF_DIR = "02_visual_bible/refs"


@dataclass
class Shot:
    id: str
    beat: Beat
    scene: Scene
    dur: float
    dur_source: str  # measured | estimated | fixed
    gen_dur: int
    vo_durs: dict[str, float]

    @property
    def ref_names(self) -> list[str]:
        b = self.beat
        if b.kind == "still":
            return []
        return [*b.chars, b.location, *b.props] if b.location else [*b.chars, *b.props]


# ---------- prompts -------------------------------------------------------------------------

def _dialect(prompt: str, series: Series) -> str:
    if series.cfg["prompt_dialect"] == "midjourney":
        return f"{prompt} --ar {series.cfg['aspect_ratio']}"
    return prompt


def keyframe_prompt(series: Series, scene: Scene, beat: Beat) -> str:
    """Template §7A: [SHOT SIZE & ANGLE] of [CHAR_LOCK], [POSE/ACTION], positioned [..] inside [LOC_LOCK]. [LIGHT]. [STYLE_LOCK]."""
    bible = series.bible
    framing = beat.framing or "Medium shot, eye-level"
    loc = bible.lock(beat.location) if beat.location else ""
    chars = " and ".join(bible.lock(c) for c in beat.chars)
    props = " and ".join(bible.lock(p) for p in beat.props)
    key = beat.light or scene.key_light
    light = f"Key light {key}." if key else ""

    if chars:
        head = f"{framing} of {chars}"
        if props:
            head += f", with {props}"
        if beat.action:
            head += f", {beat.action.rstrip('.')}"
        if loc:
            head += f", positioned {beat.placement or 'centre frame'} inside {loc}"
        body = head + "."
    elif props:  # insert shot on an object
        body = f"{framing} of {props}"
        if beat.action:
            body += f", {beat.action.rstrip('.')}"
        body += f". Setting: {loc}." if loc else "."
    elif beat.action:  # detail / atmosphere shot, no named character
        body = f"{framing}: {beat.action.rstrip('.')}." + (f" Setting: {loc}." if loc else "")
    else:
        body = f"{framing} of {loc or 'the scene'}."
    parts = [body, light, bible.style]
    return _dialect(" ".join(p for p in parts if p), series)


def video_prompt(beat: Beat) -> str:
    """Template §7B: ONLY camera + subject motion + environmental motion. No static re-description."""
    bits = [beat.camera or "Locked-off tripod shot", beat.motion, beat.env_motion]
    text = ". ".join(b.rstrip(".") for b in bits if b) + "."
    keep = ("Maintain exact character likeness, wardrobe, and lighting from the starting frame."
            if beat.chars else "Maintain exact composition and lighting from the starting frame.")
    return f"{text} {keep} Natural, measured motion, no sudden jumps."


def ref_prompt(series: Series, name: str) -> str:
    style = series.bible.style
    text = series.bible.lock(name)
    if name.startswith("CHAR_"):  # template §4 character sheet prompt
        p = (f"Character design turnaround sheet of {text}. Three full-body views side-by-side: front view, 3/4 view, "
             "and side profile, plus two close-up headshots (neutral expression and concerned expression). "
             f"Neutral flat gray studio background, even soft lighting, consistent proportions and wardrobe across all views. {style}")
    elif name.startswith("LOC_"):  # template §4 location reference prompt
        p = (f"Wide establishing photograph of {text}, empty scene with no people. "
             f"Clear spatial layout showing foreground, midground, and background elements. {style}")
    else:
        p = (f"Object reference sheet of {text}. Single object shown from three angles (front, 3/4, side) "
             f"on a neutral flat gray studio background, even soft lighting. {style}")
    return _dialect(p, series)


# ---------- shots ---------------------------------------------------------------------------

def build_shots(series: Series, ep: Episode, measured: dict[tuple[str, str], float]) -> list[Shot]:
    cfg = series.cfg
    shots: list[Shot] = []
    for scene in ep.scenes:
        for beat in scene.beats:
            vo_durs: dict[str, float] = {}
            src = "fixed"
            for lang, text in beat.vo.items():
                m = measured.get((beat.id, lang))
                vo_durs[lang] = m if m is not None else estimate_vo(text, lang, cfg)
                src = "measured" if (m is not None and src != "estimated") else "estimated"
            dur = beat_duration(beat, vo_durs, cfg)
            shots.append(Shot(beat.id, beat, scene, dur, src, gen_duration(dur, cfg), vo_durs))
    return shots


# ---------- jobs ----------------------------------------------------------------------------

def ref_jobs(series: Series) -> list[dict]:
    jobs = []
    for name in series.bible.names():
        jobs.append({
            "id": f"ref:{name}", "stage": "refs", "key": name,
            "prompt": ref_prompt(series, name), "negative": series.bible.negative, "refs": [],
            "out_stem": f"{REF_DIR}/{name}", "aspect": series.cfg["aspect_ratio"], "mock_label": name,
        })
    return jobs


def _ep_rel(ep: Episode, series: Series, *parts: str) -> str:
    return "/".join([ep.dir.relative_to(series.root).as_posix(), *parts])


def vo_jobs(series: Series, ep: Episode, shots: list[Shot]) -> list[dict]:
    """Voiceover jobs only — independent of any lock, so they can be planned before refs resolve."""
    return [{
        "id": f"vo:{lang}:{s.id}", "stage": "vo", "key": s.id, "lang": lang, "text": text,
        "voice": series.cfg["voices"].get(lang, {}), "est_dur": s.vo_durs[lang],
        "out_stem": _ep_rel(ep, series, "03_audio", "vo_raw", lang, s.id),
    } for s in shots for lang, text in s.beat.vo.items()]


def shot_jobs(series: Series, ep: Episode, shots: list[Shot]) -> list[dict]:
    """vo + keyframe + clip jobs for every shot."""
    cfg = series.cfg
    root = series.root
    jobs = vo_jobs(series, ep, shots)
    for s in shots:
        b = s.beat
        ref_files = [f"{REF_DIR}/{n}" for n in s.ref_names]
        # reference images are attached by *stem*; actual extension is discovered at run time
        refs_sig = sha([file_sig(p) for r in ref_files for p in sorted(root.glob(r + ".*"))])
        kf_stem = _ep_rel(ep, series, "04_shots", "keyframes", s.id)
        if b.kind == "still":
            prompt = f"[USER-SUPPLIED STILL — map / archival / typography] {b.action or b.note}".strip()
        else:
            prompt = keyframe_prompt(series, s.scene, b)
        jobs.append({
            "id": f"kf:{s.id}", "stage": "keyframes", "key": s.id, "kind": b.kind, "prompt": prompt,
            "negative": series.bible.negative, "refs": ref_files if b.kind == "ai" else [], "refs_sig": refs_sig,
            "out_stem": kf_stem, "aspect": cfg["aspect_ratio"], "mock_label": s.id,
        })
        if b.kind == "ai":
            start_sig = sha([file_sig(p) for p in sorted(root.glob(kf_stem + ".*"))])
            jobs.append({
                "id": f"clip:{s.id}", "stage": "clips", "key": s.id, "prompt": video_prompt(b),
                "start_frame": kf_stem, "start_sig": start_sig, "dur": s.dur, "gen_dur": s.gen_dur,
                "out_stem": _ep_rel(ep, series, "04_shots", "video_clips", s.id), "versioned": True,
                "aspect": cfg["aspect_ratio"],
            })
    return jobs


# ---------- outputs -------------------------------------------------------------------------

def write_shot_list(path: Path, series: Series, shots: list[Shot], status: dict[str, str]) -> None:
    """Template §6 table (+ extras), one row per shot."""
    langs = series.languages
    cols = ["shot_id", "vo_line", "framing_angle", "subject_action", "refs_attached", "camera_move",
            "dur_s", "audio_sfx_notes", "gen_dur_s", "dur_source", "kind", "keyframe_status", "clip_status",
            *[f"vo_{lang}" for lang in langs]]
    import io

    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for s in shots:
        b = s.beat
        primary = next((b.vo[l] for l in langs if l in b.vo), "(silent — VO pause)" if not b.vo else "")
        w.writerow([s.id, primary, b.framing, b.action, " ".join(s.ref_names), b.camera, f"{s.dur:.2f}",
                    b.sfx, s.gen_dur, s.dur_source, b.kind,
                    status.get(f"kf:{s.id}", ""), status.get(f"clip:{s.id}", "n/a" if b.kind == "still" else ""),
                    *[b.vo.get(l, "") for l in langs]])
    write_text(path, buf.getvalue())
