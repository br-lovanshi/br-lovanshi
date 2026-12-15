"""Load + validate series.yaml, bible.yaml and an episode's script.yaml."""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .util import PipelineError, shot_letters

NAME_RE = {
    "CHAR": re.compile(r"^CHAR_[A-Za-z0-9]+$"),
    "LOC": re.compile(r"^LOC_[A-Za-z0-9]+$"),
    "PROP": re.compile(r"^PROP_[A-Za-z0-9]+$"),
}
SHOT_RE = re.compile(r"^S\d{2}[A-Z]{1,2}$")
EPISODE_RE = re.compile(r"^S\d{2}E\d{2}$")
BEAT_KINDS = ("ai", "still")

# Template §3B: cut cliché AI phrasing. Extend per project in series.yaml.
DEFAULT_BANNED = [
    "in a world where",
    "little did they know",
    "a symphony of",
    "tapestry of",
    "since the dawn of time",
]

DEFAULTS: dict[str, Any] = {
    "title": "",
    "format": "AI Documentary",
    "aspect_ratio": "16:9",
    "fps": 24,
    "languages": ["en"],  # first = primary
    "prompt_dialect": "generic",  # generic | midjourney
    "banned_phrases": DEFAULT_BANNED,
    "timing": {
        "wps": {"en": 2.5, "hi": 2.3},
        "default_wps": 2.4,
        "lead_in": 0.3,
        "pad": 0.2,
        "silent_default": 3.0,
        "pause": {"comma": 0.2, "sentence": 0.35, "ellipsis": 0.6},
        # Template §8: AI facial/physics consistency degrades after ~5 s.
        # Bible's 6-8 s shots are allowed only for beats flagged `establishing`.
        "clip": {"min": 2.0, "max": 5.0, "establishing_max": 8.0, "trim_head": 0.25, "trim_tail": 0.25},
        "generator_durations": [3, 4, 5, 6, 8, 10],
        "visual_fatigue_seconds": 300,
    },
    "providers": {"image": "manual", "video": "manual", "voice": "manual", "llm": "anthropic"},
    "voices": {},
    "llm": {"model": "claude-opus-5-5", "effort": "high", "max_tokens": 16000},
    "mix": {  # Template §5: 4-layer mix, relative gains in dB
        "vo_db": -9.0,
        "ambience_db": -31.0,
        "sfx_db": -21.0,
        "music_db": -26.0,
        "duck_music": True,
        "lufs": -14.0,
        "true_peak": -1.0,
    },
    "image": {"gemini_model": "gemini-2.5-flash-image", "openai_model": "gpt-image-1"},
    "export": {"width": 1920, "height": 1080, "grain": 6, "lut": None},
}


class ConfigError(PipelineError):
    pass


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _load_yaml(path: Path) -> Any:
    if not path.is_file():
        raise ConfigError(f"missing file: {path}")
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"{path}: invalid YAML: {e}") from e


@dataclass
class Bible:
    characters: dict[str, str]
    locations: dict[str, str]
    props: dict[str, str]
    style: str
    negative: list[str] = field(default_factory=list)

    def lock(self, name: str) -> str:
        for group in (self.characters, self.locations, self.props):
            if name in group:
                return group[name]
        raise ConfigError(f"unknown lock name: {name}")

    def names(self) -> list[str]:
        return [*self.characters, *self.locations, *self.props]


def _load_bible(path: Path) -> Bible:
    raw = _load_yaml(path)
    groups = {}
    for key, kind in (("characters", "CHAR"), ("locations", "LOC"), ("props", "PROP")):
        d = raw.get(key) or {}
        if not isinstance(d, dict):
            raise ConfigError(f"{path}: `{key}` must be a mapping name -> lock text")
        for name, text in d.items():
            if not NAME_RE[kind].match(str(name)):
                raise ConfigError(f"{path}: bad {kind} name `{name}` (want {kind}_<Name>, alphanumeric)")
            if not isinstance(text, str) or not text.strip():
                raise ConfigError(f"{path}: lock `{name}` must be non-empty text")
        groups[key] = {str(k): v.strip() for k, v in d.items()}
    style = raw.get("style")
    if not isinstance(style, str) or not style.strip():
        raise ConfigError(f"{path}: `style` ([STYLE_LOCK]) is required")
    neg = raw.get("negative") or []
    return Bible(groups["characters"], groups["locations"], groups["props"], style.strip(), list(neg))


@dataclass
class Series:
    root: Path
    cfg: dict
    bible: Bible

    @property
    def languages(self) -> list[str]:
        return list(self.cfg["languages"])

    def episode_dir(self, code: str) -> Path:
        return self.root / "episodes" / code

    def episodes(self) -> list[str]:
        d = self.root / "episodes"
        return sorted(p.name for p in d.iterdir() if p.is_dir() and EPISODE_RE.match(p.name)) if d.is_dir() else []


def load_series(root: Path | str) -> Series:
    root = Path(root).resolve()
    cfg = deep_merge(DEFAULTS, _load_yaml(root / "series.yaml"))
    if not cfg.get("languages"):
        raise ConfigError("series.yaml: `languages` must list at least one language code")
    ar = str(cfg["aspect_ratio"])
    if not re.match(r"^\d+:\d+$", ar):
        raise ConfigError(f"series.yaml: aspect_ratio `{ar}` must look like 16:9")
    return Series(root, cfg, _load_bible(root / "bible.yaml"))


@dataclass
class Beat:
    id: str
    scene: int
    kind: str = "ai"
    location: str = ""
    vo: dict[str, str] = field(default_factory=dict)
    framing: str = ""
    chars: list[str] = field(default_factory=list)
    props: list[str] = field(default_factory=list)
    action: str = ""  # static pose / expression → keyframe
    motion: str = ""  # what moves → video prompt
    env_motion: str = ""  # background life → video prompt
    camera: str = ""  # one camera move → video prompt
    placement: str = ""
    light: str = ""  # per-beat key-light override
    duration: float | None = None  # required for silent beats, else derived from VO
    revelation: bool = False
    establishing: bool = False
    sfx: str = ""
    note: str = ""


@dataclass
class Scene:
    num: int
    title: str
    location: str
    key_light: str
    outline: str
    beats: list[Beat]


@dataclass
class Episode:
    code: str
    title: str
    status: str  # draft | locked
    dir: Path
    scenes: list[Scene]

    @property
    def beats(self) -> list[Beat]:
        return [b for s in self.scenes for b in s.beats]

    def scene_of(self, beat: Beat) -> Scene:
        return next(s for s in self.scenes if s.num == beat.scene)


_LIST_FIELDS = ("chars", "props")
_STR_FIELDS = ("framing", "action", "motion", "env_motion", "camera", "placement", "light", "sfx", "note", "location")


def parse_beats(raw: Any, scene_num: int, scene_location: str, where: str) -> list[Beat]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigError(f"{where}: `beats` must be a list")
    letters = shot_letters()
    beats: list[Beat] = []
    for i, rb in enumerate(raw, 1):
        loc_where = f"{where} beat #{i}"
        if not isinstance(rb, dict):
            raise ConfigError(f"{loc_where}: must be a mapping")
        unknown = set(rb) - {*_LIST_FIELDS, *_STR_FIELDS, "kind", "vo", "duration", "revelation", "establishing"}
        if unknown:
            raise ConfigError(f"{loc_where}: unknown field(s) {sorted(unknown)}")
        b = Beat(id=f"S{scene_num:02d}{next(letters)}", scene=scene_num)
        b.kind = str(rb.get("kind", "ai"))
        if b.kind not in BEAT_KINDS:
            raise ConfigError(f"{loc_where}: kind `{b.kind}` not in {BEAT_KINDS}")
        for f in _STR_FIELDS:
            v = rb.get(f, "")
            if not isinstance(v, str):
                raise ConfigError(f"{loc_where}: `{f}` must be text")
            setattr(b, f, v.strip())
        b.location = b.location or scene_location
        for f in _LIST_FIELDS:
            v = rb.get(f) or []
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise ConfigError(f"{loc_where}: `{f}` must be a list of names")
            setattr(b, f, list(v))
        vo = rb.get("vo") or {}
        if not isinstance(vo, dict) or not all(isinstance(t, str) for t in vo.values()):
            raise ConfigError(f"{loc_where}: `vo` must map language code -> text")
        b.vo = {str(k): v.strip() for k, v in vo.items() if v and v.strip()}
        d = rb.get("duration")
        if d is not None:
            try:
                b.duration = float(d)
            except (TypeError, ValueError) as e:
                raise ConfigError(f"{loc_where}: duration must be a number of seconds") from e
        b.revelation = bool(rb.get("revelation", False))
        b.establishing = bool(rb.get("establishing", False))
        beats.append(b)
    return beats


def load_episode(series: Series, code: str) -> Episode:
    if not EPISODE_RE.match(code):
        raise ConfigError(f"episode code `{code}` must look like S01E01")
    d = series.episode_dir(code)
    path = d / "script.yaml"
    raw = _load_yaml(path)
    status = str(raw.get("status", "draft"))
    if status not in ("draft", "locked"):
        raise ConfigError(f"{path}: status must be draft|locked")
    scenes: list[Scene] = []
    seen: set[int] = set()
    for rs in raw.get("scenes") or []:
        try:
            num = int(rs["id"])
        except (KeyError, TypeError, ValueError) as e:
            raise ConfigError(f"{path}: every scene needs an integer `id`") from e
        if num in seen or not 1 <= num <= 99:
            raise ConfigError(f"{path}: scene id {num} duplicated or out of range 1-99")
        seen.add(num)
        loc = str(rs.get("location", ""))
        beats = parse_beats(rs.get("beats"), num, loc, f"{path} scene {num}")
        scenes.append(
            Scene(num, str(rs.get("title", f"Scene {num}")), loc, str(rs.get("key_light", "")).strip(),
                  str(rs.get("outline", "")).strip(), beats)
        )
    return Episode(code, str(raw.get("title", code)), status, d, scenes)
