"""Script drafting (Bible §4 Stage 1): outline → structured beats, via a prompt packet or the Claude API.

Never overwrites script.yaml: the draft lands in 01_script/ for a human to review and paste in.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

import yaml

from .config import Episode, Scene, Series, parse_beats
from .lint import lint_script
from .plan import build_shots
from .timing import word_budget
from .util import PipelineError, write_text

SYSTEM = """You are the showrunner, screenwriter and AI-prompt engineer for a high-retention AI cinematic series \
rooted in Sanatan Dharma. Be deeply respectful of the scriptures and folk traditions: no mockery, no sexualised or \
distorted depictions of deities, no invented doctrine. Where a Sanskrit shloka would help, DO NOT write one from memory — \
put the literal marker [VERIFY: shloka] in the VO instead so a human can source it. Where traditions differ \
(regional variants), pick the version the outline gives and never blend variants.

You write ONLY structured beats in the YAML schema you are given. Each beat becomes one AI image + one 2-5 s video clip. \
Write for visual action, not exposition. Read every VO line aloud: short, concrete, no cliché."""

SCHEMA = """```yaml
beats:
  - kind: ai                      # ai | still  (still = map / archival / typography card the human supplies)
    vo:                           # omit for a silent beat
      hi: "…"                     # one entry per series language
      en: "…"
    framing: "Wide shot, low angle"          # shot size + angle, always first
    chars: [CHAR_Name]                        # only names from AVAILABLE LOCKS
    props: [PROP_Name]
    location: LOC_Name                        # optional; defaults to the scene location
    action: "static pose + expression for the KEYFRAME image (what is visible in a still)"
    motion: "what the subject does over the clip (one simple action)"
    env_motion: "one subtle background motion"
    camera: "Slow dolly-in"                   # ONE move only
    placement: "centre-left foreground"       # optional
    duration: 2.5                             # REQUIRED for silent beats, otherwise omit
    revelation: true                          # optional; follow with a silent beat >= 2 s
    establishing: true                        # optional; allows an 8 s shot instead of 5 s
    sfx: "conch shell, distant dundubhi"      # optional note for sound design
```"""


def build_prompt(series: Series, ep: Episode, scene: Scene) -> tuple[str, str]:
    cfg = series.cfg
    langs = series.languages
    budgets = ", ".join(f"{l}: ≤{word_budget(l, cfg)} words ({word_budget(l, cfg, True)} for an establishing beat)" for l in langs)
    b = series.bible
    names = (f"characters: {', '.join(b.characters) or '-'}\nlocations: {', '.join(b.locations) or '-'}\n"
             f"props: {', '.join(b.props) or '-'}")
    user = f"""SERIES: {cfg.get('title', '')}
LOGLINE: {cfg.get('logline', '')}
EPISODE: {ep.code} — {ep.title}
SCENE {scene.num}: {scene.title}
SCENE LOCATION: {scene.location or '(set per beat)'}
KEY LIGHT (keep consistent): {scene.key_light or '(none set — choose one direction and keep it)'}

OUTLINE
{scene.outline or '(no outline given)'}

AVAILABLE LOCKS (use these exact names; never invent new ones)
{names}

LANGUAGES: {', '.join(langs)} (first = primary; every spoken beat needs all of them)
VO WORD BUDGET PER BEAT — {budgets}. Spell numbers out as words. Hindi in Devanagari.

RULES
- 75% voiceover-led: lip-sync dialogue only for short, powerful one-liners.
- Vary shot sizes; open on a wide, use close-ups for emotion, insert detail shots for objects.
- After any beat flagged `revelation: true`, add a silent beat (duration 2-4) with its own visual.
- Mix in at least one `still` beat per ~5 minutes of runtime (map, archival image, kinetic-type card).
- One camera move per beat; every ai beat needs motion AND env_motion; no morphing-prone choreography.

OUTPUT FORMAT — reply with exactly one fenced yaml block, nothing else:
{SCHEMA}"""
    return SYSTEM, user


def extract_beats(text: str) -> list:
    m = re.search(r"```(?:yaml|yml)?\s*\n(.*?)```", text, re.S)
    body = m.group(1) if m else text
    try:
        data = yaml.safe_load(body)
    except yaml.YAMLError as e:
        raise PipelineError(f"model output is not valid YAML: {e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("beats"), list):
        raise PipelineError("model output has no `beats:` list")
    return data["beats"]


def draft_scene(series: Series, ep: Episode, scene_num: int, *, llm: object | None = None,
                log: Callable[[str], None] = lambda _m: None) -> tuple[Path, list[str]]:
    """Write a prompt packet (llm=None) or call the model, validate, and write the draft. Returns (path, lint lines)."""
    scene = next((s for s in ep.scenes if s.num == scene_num), None)
    if scene is None:
        raise PipelineError(f"no scene {scene_num} in {ep.code}")
    system, user = build_prompt(series, ep, scene)
    out_dir = ep.dir / "01_script"
    if llm is None:
        path = out_dir / f"draft_prompt_scene{scene_num}.md"
        write_text(path, f"# System\n\n{system}\n\n# User\n\n{user}\n")
        return path, []
    log(f"asking the model to draft scene {scene_num}…")
    text = llm.complete(system, user)  # type: ignore[attr-defined]
    raw = extract_beats(text)
    beats = parse_beats(raw, scene_num, scene.location, f"draft scene {scene_num}")
    trial = Scene(scene.num, scene.title, scene.location, scene.key_light, scene.outline, beats)
    shots = build_shots(series, Episode(ep.code, ep.title, ep.status, ep.dir, [trial]), {})
    notes = [str(i) for i in lint_script(series, Episode(ep.code, ep.title, ep.status, ep.dir, [trial]), shots)]
    header = "".join(f"# lint: {n}\n" for n in notes) or "# lint: clean\n"
    path = out_dir / f"draft_scene{scene_num}.yaml"
    write_text(path, header + yaml.safe_dump({"beats": raw}, allow_unicode=True, sort_keys=False, width=100))
    return path, notes
