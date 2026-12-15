"""filmpipe command line."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .draft import draft_scene
from .pipeline import STAGES, Pipeline
from .providers.llm import AnthropicLLM
from .util import PipelineError

TEMPLATES = Path(__file__).parent / "templates"
SKELETON = [
    "02_visual_bible/refs",
    "episodes/{ep}/01_script",
    "episodes/{ep}/03_audio/vo_raw",
    "episodes/{ep}/03_audio/sfx_ambience",
    "episodes/{ep}/03_audio/music",
    "episodes/{ep}/04_shots/keyframes",
    "episodes/{ep}/04_shots/video_clips",
    "episodes/{ep}/05_edit/animatic",
    "episodes/{ep}/05_edit/final_export",
]


def _pipe(a: argparse.Namespace, **kw) -> Pipeline:
    series = Path(a.series)
    ep = a.episode
    if not ep:
        from .config import load_series

        eps = load_series(series).episodes()
        if len(eps) != 1:
            raise PipelineError(f"pass -e <episode>; found: {', '.join(eps) or 'none'}")
        ep = eps[0]
    return Pipeline(series, ep, log=print, **kw)


def cmd_init(a: argparse.Namespace) -> int:
    root = Path(a.dir)
    if (root / "series.yaml").exists():
        raise PipelineError(f"{root}/series.yaml already exists — refusing to overwrite")
    ep = a.episode
    for d in SKELETON:
        (root / d.format(ep=ep)).mkdir(parents=True, exist_ok=True)
    for name, dest in (("series.yaml", "series.yaml"), ("bible.yaml", "bible.yaml"), ("CLAUDE.md", "CLAUDE.md"),
                       ("script.yaml", f"episodes/{ep}/script.yaml"),
                       ("research_verified.md", f"episodes/{ep}/01_script/research_verified.md")):
        text = (TEMPLATES / name).read_text(encoding="utf-8").replace("{{title}}", a.title).replace("{{episode}}", ep)
        (root / dest).write_text(text, encoding="utf-8")
    print(f"created {root} — edit series.yaml, bible.yaml, episodes/{ep}/script.yaml, then `filmpipe check -s {root}`")
    return 0


def _print_issues(issues) -> int:
    for i in issues:
        print(i)
    errs = sum(1 for i in issues if i.level == "error")
    print(f"{errs} error(s), {len(issues) - errs} warning(s)")
    return 1 if errs else 0


def cmd_check(a: argparse.Namespace) -> int:
    return _print_issues(_pipe(a, mock=a.mock).lint())


def cmd_plan(a: argparse.Namespace) -> int:
    p = _pipe(a, mock=a.mock)
    shots = p.plan()
    if p.plan_errors:
        return _print_issues(p.plan_errors)
    print(f"{len(shots)} shots, runtime {sum(s.dur for s in shots):.1f}s → "
          f"{p.ep.dir.relative_to(p.root)}/04_shots/shot_list.csv")
    return 0


def cmd_draft(a: argparse.Namespace) -> int:
    p = _pipe(a)
    llm = AnthropicLLM(p.series.cfg["llm"]) if a.api else None
    path, notes = draft_scene(p.series, p.ep, a.scene, llm=llm, log=print)
    print(f"wrote {path.relative_to(p.root)}")
    for n in notes:
        print("  " + n)
    if llm is None:
        print("no --api: paste that prompt into Claude (or re-run with --api and ANTHROPIC_API_KEY / `ant auth login`)")
    else:
        print("review it, then paste the beats into the scene in script.yaml")
    return 0


def cmd_run(a: argparse.Namespace) -> int:
    p = _pipe(a, mock=a.mock, auto_approve=a.auto_approve)
    rep = p.run(until=a.until)
    for n in rep.notes:
        print("  note:", n)
    if rep.blocked:
        print(f"\nSTOPPED — {rep.blocked}")
        p.write_queue()
        print(f"queue: {p.ep.dir.relative_to(p.root)}/generation_queue.md")
        return 1
    print("\nDONE" + ("".join(f"\n  {o.relative_to(p.root)}" for o in rep.outputs)))
    return 0


def cmd_status(a: argparse.Namespace) -> int:
    st = _pipe(a, mock=a.mock).status()
    print(json.dumps(st, indent=2, ensure_ascii=False))
    return 0


def cmd_approve(a: argparse.Namespace) -> int:
    n = _pipe(a).approve(a.stage, a.ids, all_=a.all)
    print(f"approved {n}")
    return 0


def cmd_reject(a: argparse.Namespace) -> int:
    n = _pipe(a).reject(a.stage, a.ids)
    print(f"rejected {n} — re-run `filmpipe run` to regenerate")
    return 0


def cmd_queue(a: argparse.Namespace) -> int:
    p = _pipe(a)
    print(p.write_queue())
    return 0


def cmd_collect(a: argparse.Namespace) -> int:
    p = _pipe(a)
    p.plan()
    print(f"refs: {p.refs.collect()} · episode: {p.store.collect()} new file(s) found")
    p.refs.save()
    p.store.save()
    return 0


def cmd_lock(a: argparse.Namespace) -> int:
    problems = _pipe(a).lock()
    if problems:
        print("cannot lock:\n  " + "\n  ".join(problems))
        return 1
    print("script locked")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="filmpipe", description="Audio-first AI documentary / short-film pipeline")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser, mock: bool = False) -> None:
        sp.add_argument("-s", "--series", default=".", help="series root (has series.yaml)")
        sp.add_argument("-e", "--episode", help="episode code, e.g. S01E01 (optional if only one)")
        if mock:
            sp.add_argument("--mock", action="store_true", help="placeholder media, zero credits")

    sp = sub.add_parser("init", help="scaffold a new series")
    sp.add_argument("dir")
    sp.add_argument("--title", default="Untitled Series")
    sp.add_argument("--episode", default="S01E01")
    sp.set_defaults(fn=cmd_init)

    for name, fn, h in (("check", cmd_check, "lint script + bible + compiled prompts"),
                        ("plan", cmd_plan, "compile shots, prompts, jobs, shot_list.csv"),
                        ("status", cmd_status, "job counts per stage")):
        sp = sub.add_parser(name, help=h)
        common(sp, mock=True)
        sp.set_defaults(fn=fn)

    sp = sub.add_parser("draft", help="draft a scene's beats (prompt packet, or --api)")
    common(sp)
    sp.add_argument("--scene", type=int, required=True)
    sp.add_argument("--api", action="store_true", help="call Claude via the anthropic SDK")
    sp.set_defaults(fn=cmd_draft)

    sp = sub.add_parser("run", help="run every stage up to the next human gate / hand-off")
    common(sp, mock=True)
    sp.add_argument("--until", default="final", choices=STAGES)
    sp.add_argument("--auto-approve", action="store_true", help="skip human gates (mock/dev only)")
    sp.set_defaults(fn=cmd_run)

    for name, fn in (("approve", cmd_approve), ("reject", cmd_reject)):
        sp = sub.add_parser(name, help=f"{name} generated outputs")
        common(sp)
        sp.add_argument("stage", choices=["refs", "vo", "keyframes", "clips"])
        sp.add_argument("ids", nargs="*", help="shot ids / ref names")
        if name == "approve":
            sp.add_argument("--all", action="store_true")
        else:
            sp.set_defaults(all=False)
        sp.set_defaults(fn=fn)

    for name, fn, h in (("queue", cmd_queue, "write generation_queue.md/json"),
                        ("collect", cmd_collect, "pick up files you dropped in by hand"),
                        ("lock", cmd_lock, "lock the script (lint + research gate)")):
        sp = sub.add_parser(name, help=h)
        common(sp)
        sp.set_defaults(fn=fn)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except PipelineError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
