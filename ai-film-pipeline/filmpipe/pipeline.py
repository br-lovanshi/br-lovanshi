"""Orchestrator: lint → plan → refs → VO → (re-plan on measured audio) → keyframes → animatic → clips → final.

Idempotent and resumable: `run` skips finished work, stops at human gates and at anything a
provider cannot produce yet (manual hand-off), and tells you exactly what blocks it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import assemble
from .config import Episode, Series, load_episode, load_series
from .lint import Issue, lint_jobs, lint_script
from .plan import Shot, build_shots, ref_jobs, shot_jobs, vo_jobs, write_shot_list
from .providers import STAGE_KIND, Ctx, Provider, get_provider
from .providers.manual import Manual
from .providers.mock import Mock, make_beds
from .state import Store
from .util import PipelineError, file_sig, probe_duration, read_json, write_json, write_text

STAGES = ["refs", "vo", "keyframes", "animatic", "clips", "final"]
GATED = ("refs", "keyframes")  # human approval required before downstream spend (template Phase 2/4)


@dataclass
class Report:
    outputs: list[Path] = field(default_factory=list)
    blocked: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.blocked is None


class Pipeline:
    def __init__(self, series_root: Path | str, episode: str, *, mock: bool = False, auto_approve: bool = False,
                 log: Callable[[str], None] = lambda _m: None):
        self.series: Series = load_series(series_root)
        self.ep: Episode = load_episode(self.series, episode)
        self.root = self.series.root
        self.mock = mock
        self.auto = auto_approve
        self.log = log
        self.ctx = Ctx(self.series)
        meta = self.root / ".filmpipe"
        self.refs = Store(meta / "refs.json", self.root)
        self.store = Store(self.ep.dir / ".filmpipe" / "state.json", self.root)
        self._dur_cache_path = self.ep.dir / ".filmpipe" / "durations.json"
        self.shots: list[Shot] = []
        self.plan_errors: list[Issue] = []

    # ------------------------------------------------------------------ providers
    def provider(self, job: dict) -> Provider:
        if self.mock:
            return Mock()
        if job.get("kind") == "still":
            return Manual()  # archival / map / typography: always user-supplied
        kind = STAGE_KIND[job["stage"]]
        return get_provider(self.series.cfg["providers"][kind], kind)

    def _spends_credits(self, stage: str) -> bool:
        if self.mock or stage in ("animatic", "final"):
            return False
        kind = STAGE_KIND[stage]
        return self.series.cfg["providers"][kind] not in ("manual", "mock")

    # ------------------------------------------------------------------ measuring / planning
    def _measure(self) -> dict[tuple[str, str], float]:
        cache = read_json(self._dur_cache_path, {}) or {}
        out: dict[tuple[str, str], float] = {}
        for j in self.store.by_stage("vo"):
            if j["status"] not in ("done", "approved"):
                continue  # stale/planned audio must not drive timing
            f = self.store.find_out(j)
            if f is None:
                continue
            key, sig = str(f.relative_to(self.root)), file_sig(f)
            if cache.get(key, {}).get("sig") != sig:
                cache[key] = {"sig": sig, "dur": probe_duration(f)}
            out[(j["key"], j["lang"])] = float(cache[key]["dur"])
        write_json(self._dur_cache_path, cache)
        return out

    def plan(self) -> list[Shot]:
        # audio-first: sync + collect VO jobs, measure real audio, THEN derive shot lengths
        est = build_shots(self.series, self.ep, {})
        self.store.sync(vo_jobs(self.series, self.ep, est), prune=False)
        self.store.collect()
        measured = self._measure()
        self.shots = build_shots(self.series, self.ep, measured)
        # unknown names can't be compiled into prompts: stop here and let lint report them
        self.plan_errors = [i for i in lint_script(self.series, self.ep, self.shots)
                            if i.level == "error" and i.code in ("E_REF", "E_LANG")]
        if self.plan_errors:
            return self.shots
        self.refs.sync(ref_jobs(self.series))
        self.store.sync(shot_jobs(self.series, self.ep, self.shots))
        self.refs.collect()
        self.store.collect()
        self.refs.save()
        self.store.save()
        write_shot_list(self.ep.dir / "04_shots" / "shot_list.csv", self.series, self.shots, self.store.status_map())
        return self.shots

    def lint(self, *, strict: bool | None = None) -> list[Issue]:
        shots = self.plan()
        strict = (not self.mock) if strict is None else strict
        issues = lint_script(self.series, self.ep, shots, strict=strict)
        if not self.plan_errors:  # prompts were compiled
            issues += lint_jobs(self.series, [*self.refs.jobs.values(), *self.store.jobs.values()])
        return issues

    # ------------------------------------------------------------------ generation
    def _store_of(self, stage: str) -> Store:
        return self.refs if stage == "refs" else self.store

    def _generate(self, stage: str) -> tuple[list[dict], list[dict]]:
        """Run the provider for every job still needing output. Returns (pending, failed)."""
        store = self._store_of(stage)
        pending: list[dict] = []
        failed: list[dict] = []
        for job in store.by_stage(stage):
            if job["status"] not in ("planned", "failed"):
                continue
            if stage == "clips" and self.store.jobs[f"kf:{job['key']}"]["status"] != "approved":
                continue  # never animate an unapproved keyframe (template §7A)
            try:
                path = self.provider(job).generate(job, self.root / store.stem(job), self.ctx)
            except PipelineError as e:
                store.mark_failed(job["id"], str(e))
                failed.append(job)
                self.log(f"  ✗ {job['id']}: {e}")
                continue
            if path is None:
                pending.append(job)
            else:
                store.mark_done(job["id"])
                self.log(f"  ✓ {job['id']} → {path.relative_to(self.root)}")
        store.save()
        return pending, failed

    def _unfinished(self, stage: str, *, need_approved: bool) -> list[dict]:
        ok = ("approved",) if need_approved else ("done", "approved")
        return [j for j in self._store_of(stage).by_stage(stage) if j["status"] not in ok]

    def _stage_report(self, stage: str) -> str | None:
        """Generate, then say what (if anything) is still outstanding for the stage."""
        if self._spends_credits(stage) and self.ep.status != "locked":
            return f"{stage}: script is not locked and `{stage}` uses a paid provider — run `filmpipe lock` first"
        pending, failed = self._generate(stage)
        if failed:
            errs = "; ".join(f"{j['id']}: {j['error']}" for j in failed[:3])
            return f"{stage}: {len(failed)} job(s) failed — {errs}"
        stale = [j for j in self._store_of(stage).by_stage(stage) if j["status"] == "stale"]
        if stale:
            return (f"{stage}: {len(stale)} stale job(s) (inputs changed after generation): "
                    f"`approve {stage}` to keep or `reject {stage} <ids>` to regenerate")
        if pending:
            return f"{stage}: waiting on {len(pending)} file(s) from the manual hand-off — see generation_queue.md"
        return None

    def _gate(self, stage: str) -> str | None:
        store = self._store_of(stage)
        if self.auto:
            for j in store.by_stage(stage):
                if j["status"] in ("done", "stale"):
                    store.approve(j["id"])
            store.save()
        todo = self._unfinished(stage, need_approved=True)
        if todo:
            ids = ", ".join(j["key"] for j in todo[:6]) + (" …" if len(todo) > 6 else "")
            return f"{stage}: review {len(todo)} output(s) then `filmpipe approve {stage} --all` (or `reject {stage} <ids>`): {ids}"
        return None

    def run(self, until: str = "final") -> Report:
        if until not in STAGES:
            raise PipelineError(f"--until must be one of {STAGES}")
        rep = Report()
        issues = self.lint()
        errors = [i for i in issues if i.level == "error"]
        for i in issues:
            if i.level == "warn":
                rep.notes.append(str(i))
        if errors:
            rep.blocked = "lint errors — fix, then re-run:\n  " + "\n  ".join(str(i) for i in errors[:12])
            return rep

        def stop(msg: str | None) -> bool:
            if msg:
                rep.blocked = msg
            return msg is not None

        def done(stage: str) -> bool:
            return until == stage

        self.log("[refs] reference sheets")
        if stop(self._stage_report("refs")) or stop(self._gate("refs")) or done("refs"):
            return rep

        self.log("[vo] voiceover (audio-first)")
        if stop(self._stage_report("vo")):
            return rep
        self.plan()  # durations now come from real audio
        again = [i for i in lint_script(self.series, self.ep, self.shots, strict=not self.mock) if i.level == "error"]
        if again:
            rep.blocked = ("measured VO is longer than the clip limit — shorten/split these beats:\n  "
                           + "\n  ".join(str(i) for i in again[:12]))
            return rep
        if done("vo"):
            return rep

        self.log("[keyframes] still images")
        if stop(self._stage_report("keyframes")):
            return rep
        self.plan()

        self.log("[animatic] stills cut to voiceover")
        for lang in self.series.languages:
            out, _ = assemble.render(self.series, self.ep, self.shots, self.store, lang, mode="animatic")
            rep.outputs.append(out)
            self.log(f"  ✓ {out.relative_to(self.root)}")
        if done("animatic"):
            return rep
        if stop(self._gate("keyframes")):
            return rep

        self.log("[clips] image-to-video")
        if stop(self._stage_report("clips")):
            return rep
        if done("clips"):
            return rep

        self.log("[final] assemble + mix + finish")
        total = assemble.total_len(self.shots)
        if self.mock:
            make_beds(self.ep.dir / "03_audio", total)
        for lang in self.series.languages:
            out, notes = assemble.render(self.series, self.ep, self.shots, self.store, lang, mode="final")
            rep.outputs.append(out)
            rep.notes += [f"final[{lang}]: {n}" for n in notes]
            self.log(f"  ✓ {out.relative_to(self.root)}")
        return rep

    # ------------------------------------------------------------------ approvals
    def _resolve(self, stage: str, tokens: list[str]) -> list[tuple[Store, str]]:
        store = self._store_of(stage)
        pre = {"refs": "ref:", "keyframes": "kf:", "clips": "clip:"}
        out = []
        for t in tokens:
            if stage == "vo":
                ids = [j["id"] for j in store.by_stage("vo")
                       if j["key"] == t or j["id"] == f"vo:{t}" or j["id"] == t]
            else:
                ids = [pre[stage] + t] if pre[stage] + t in store.jobs else []
            if not ids:
                raise PipelineError(f"no {stage} job matches `{t}`")
            out += [(store, i) for i in ids]
        return out

    def approve(self, stage: str, tokens: list[str], *, all_: bool = False) -> int:
        store = self._store_of(stage)
        if all_:
            tokens = [j["key"] for j in store.by_stage(stage) if j["status"] in ("done", "stale")]
        n = 0
        for s, jid in self._resolve(stage, tokens):
            s.approve(jid)
            n += 1
        store.save()
        return n

    def reject(self, stage: str, tokens: list[str]) -> int:
        n = 0
        for s, jid in self._resolve(stage, tokens):
            s.reject(jid)
            n += 1
        self._store_of(stage).save()
        return n

    # ------------------------------------------------------------------ reporting
    def status(self) -> dict:
        self.plan()
        out: dict = {"episode": self.ep.code, "script": self.ep.status, "shots": len(self.shots),
                     "runtime_s": round(sum(s.dur for s in self.shots), 1), "stages": {}}
        for st in ("refs", "vo", "keyframes", "clips"):
            counts: dict[str, int] = {}
            for j in self._store_of(st).by_stage(st):
                counts[j["status"]] = counts.get(j["status"], 0) + 1
            out["stages"][st] = counts
        out["duration_source"] = {k: sum(1 for s in self.shots if s.dur_source == k)
                                  for k in ("measured", "estimated", "fixed")}
        return out

    def write_queue(self) -> Path:
        """generation_queue.md/.json — hand to any tool (or to Claude with a media connector)."""
        self.plan()
        order = {"refs": 0, "vo": 1, "keyframes": 2, "clips": 3}
        jobs = []
        for st in ("refs", "vo", "keyframes", "clips"):
            store = self._store_of(st)
            for j in store.by_stage(st):
                if j["status"] in ("planned", "failed", "stale"):
                    jobs.append({**j, "expected_out": store.stem(j) + {"refs": ".png", "keyframes": ".png",
                                                                        "clips": ".mp4", "vo": ".wav|.mp3"}[st]})
        jobs.sort(key=lambda j: (order[j["stage"]], j["id"]))
        md = [f"# Generation queue — {self.ep.code} {self.ep.title}", "",
              "Drop each result at `expected_out` (any listed extension). Then run `filmpipe collect`.",
              "Order matters: approve refs → keyframes before clips.", ""]
        for j in jobs:
            md += [f"## `{j['id']}`  ({j['stage']}, {j['status']})", f"- save as: `{j['expected_out']}`"]
            if j.get("refs"):
                md.append("- attach refs: " + ", ".join(f"`{r}`" for r in j["refs"]))
            if j.get("start_frame"):
                md.append(f"- start frame: `{j['start_frame']}` · generate {j['gen_dur']}s (trimmed to {j['dur']}s in edit)")
            if j["stage"] == "vo":
                md.append(f"- voice: `{j.get('voice') or 'default'}` · language `{j['lang']}`")
                md += ["", "```text", j["text"], "```", ""]
            else:
                md += ["", "```text", j["prompt"], "```"]
                if j.get("negative"):
                    md += ["negative: " + "; ".join(j["negative"])]
                md.append("")
        path = self.ep.dir / "generation_queue.md"
        write_text(path, "\n".join(md) + "\n")
        write_json(self.ep.dir / "generation_queue.json", jobs)
        return path

    def lock(self) -> list[str]:
        """Phase-1 gate: lint clean + fact-check file present with no open markers → status: locked."""
        problems = [str(i) for i in self.lint(strict=True) if i.level == "error"]
        rv = self.ep.dir / "01_script" / "research_verified.md"
        if not rv.is_file():
            problems.append(f"missing {rv.relative_to(self.root)} (fact-checked dates/quotes/sources — template Phase 1)")
        else:
            for n, line in enumerate(rv.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"UNVERIFIED|TODO|\[ \]", line):
                    problems.append(f"{rv.name}:{n} open item: {line.strip()[:80]}")
        if problems:
            return problems
        path = self.ep.dir / "script.yaml"
        text = path.read_text(encoding="utf-8")
        if re.search(r"^status:\s*\w+", text, re.M):
            text = re.sub(r"^status:\s*\w+", "status: locked", text, count=1, flags=re.M)
        else:
            text = "status: locked\n" + text
        write_text(path, text)
        return []
