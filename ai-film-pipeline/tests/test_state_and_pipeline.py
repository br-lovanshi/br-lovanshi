import json

import pytest
from conftest import beat, scene, write_script

from filmpipe.pipeline import Pipeline
from filmpipe.providers.mock import Mock, write_png
from filmpipe.util import PipelineError, have, probe_duration, probe_streams

needs_ffmpeg = pytest.mark.skipif(not (have("ffmpeg") and have("ffprobe")), reason="ffmpeg not installed")


def test_manual_flow_blocks_with_queue_then_resumes(series_dir):
    p = Pipeline(series_dir, "S01E01")
    rep = p.run()
    assert not rep.ok and "refs:" in rep.blocked and "manual hand-off" in rep.blocked
    q = p.write_queue()
    text = q.read_text(encoding="utf-8")
    assert "ref:CHAR_Barbarika" in text and "02_visual_bible/refs/CHAR_Barbarika.png" in text
    # user drops every reference image in by hand
    for j in p.refs.jobs.values():
        write_png(series_dir / f"{j['out_stem']}.png", 64, 36, j["id"])
    p2 = Pipeline(series_dir, "S01E01")
    p2.plan()
    assert {j["status"] for j in p2.refs.jobs.values()} == {"done"}
    rep = p2.run()
    assert "approve refs" in rep.blocked  # human gate
    assert p2.approve("refs", [], all_=True) == len(p2.refs.jobs)


def test_paid_provider_requires_locked_script(series_dir):
    import yaml
    cfg = yaml.safe_load((series_dir / "series.yaml").read_text(encoding="utf-8"))
    cfg["providers"]["voice"] = "elevenlabs"  # a real (credit-spending) provider
    (series_dir / "series.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    p = Pipeline(series_dir, "S01E01")
    p.plan()
    assert p._spends_credits("vo") and not p._spends_credits("refs")
    msg = p._stage_report("vo")
    assert msg and "not locked" in msg
    assert not Pipeline(series_dir, "S01E01", mock=True)._spends_credits("vo")


def test_lock_requires_research_ticks(series_dir):
    p = Pipeline(series_dir, "S01E01")
    problems = p.lock()
    assert any("open item" in x for x in problems)
    rv = series_dir / "episodes/S01E01/01_script/research_verified.md"
    rv.write_text("- [x] everything checked\n", encoding="utf-8")
    assert Pipeline(series_dir, "S01E01").lock() == []
    assert "status: locked" in (series_dir / "episodes/S01E01/script.yaml").read_text(encoding="utf-8")


def test_stale_when_prompt_changes_and_reject_archives(series_dir):
    p = Pipeline(series_dir, "S01E01", mock=True, auto_approve=True)
    p.plan()
    for st in (p.refs,):
        for j in st.by_stage("refs"):
            Mock().generate(j, series_dir / st.stem(j), p.ctx)
            st.mark_done(j["id"])
            st.approve(j["id"])
    kf = p.store.get("kf:S01C")
    Mock().generate(kf, series_dir / p.store.stem(kf), p.ctx)
    p.store.mark_done("kf:S01C")
    p.store.approve("kf:S01C")
    p.store.save()
    # edit the script: change the action of S01C
    sp = series_dir / "episodes/S01E01/script.yaml"
    sp.write_text(sp.read_text(encoding="utf-8").replace("calm and upright", "calm and very upright"), encoding="utf-8")
    p2 = Pipeline(series_dir, "S01E01", mock=True)
    p2.plan()
    assert p2.store.get("kf:S01C")["status"] == "stale"
    assert p2.store.get("kf:S01D")["status"] != "stale"
    img = series_dir / "episodes/S01E01/04_shots/keyframes/S01C.png"
    assert img.exists()
    p2.reject("keyframes", ["S01C"])
    j = p2.store.get("kf:S01C")
    assert j["status"] == "planned" and j["attempt"] == 2
    assert not img.exists()
    assert (img.parent / "_rejected" / "S01C_a1.png").exists()


def test_unknown_approve_target_errors(series_dir):
    with pytest.raises(PipelineError):
        Pipeline(series_dir, "S01E01").approve("keyframes", ["S99Z"])


@needs_ffmpeg
def test_mock_end_to_end_two_languages(series_dir):
    p = Pipeline(series_dir, "S01E01", mock=True, auto_approve=True)
    rep = p.run()
    assert rep.ok, rep.blocked
    ep = series_dir / "episodes/S01E01"
    timeline = json.loads((ep / "05_edit/timeline.json").read_text())
    total = sum(x["dur"] for x in timeline)
    assert [x["shot"] for x in timeline][:2] == ["S01A", "S01B"]
    for lang in ("hi", "en"):
        final = ep / f"05_edit/final_export/S01E01_{lang}.mp4"
        assert abs(probe_duration(final) - total) < 0.1
        assert {"video", "audio", "subtitle"} <= set(probe_streams(final))
        assert (ep / f"05_edit/final_export/S01E01_{lang}.srt").read_text(encoding="utf-8").startswith("1\n")
        assert abs(probe_duration(ep / f"05_edit/animatic/S01E01_animatic_{lang}.mp4") - total) < 0.1
    assert (ep / "04_shots/shot_list.csv").read_text(encoding="utf-8").count("\n") == len(timeline) + 1
    # measured audio replaced estimates
    assert p.status()["duration_source"]["measured"] > 0
    # second run is a no-op (idempotent) and fast: nothing regenerated
    before = {f: f.stat().st_mtime_ns for f in (ep / "04_shots/video_clips").glob("*.mp4")}
    assert Pipeline(series_dir, "S01E01", mock=True, auto_approve=True).run().ok
    assert before == {f: f.stat().st_mtime_ns for f in (ep / "04_shots/video_clips").glob("*.mp4")}


@needs_ffmpeg
def test_long_vo_breaks_run_after_measurement(series_dir):
    write_script(series_dir, [scene([beat(vo={"hi": "एक।", "en": "Ok."})])])
    p = Pipeline(series_dir, "S01E01", mock=True, auto_approve=True)
    assert p.run(until="vo").ok
    # simulate a real TTS take that is far longer than the estimate
    from filmpipe.providers.mock import write_tone
    write_tone(series_dir / "episodes/S01E01/03_audio/vo_raw/en/S01A.wav", 9.0, 180)
    p2 = Pipeline(series_dir, "S01E01", mock=True, auto_approve=True)
    rep = p2.run(until="vo")
    assert not rep.ok and "E_CLIP_LONG" in rep.blocked
