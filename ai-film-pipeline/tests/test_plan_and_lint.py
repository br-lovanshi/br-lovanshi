import pytest
from conftest import beat, scene, write_script

from filmpipe.config import ConfigError, load_episode, load_series
from filmpipe.lint import lint_jobs, lint_script
from filmpipe.plan import build_shots, keyframe_prompt, ref_jobs, shot_jobs, video_prompt
from filmpipe.util import shot_letters


def _load(series_dir):
    s = load_series(series_dir)
    return s, load_episode(s, "S01E01")


def test_shot_ids_continue_past_z():
    g = shot_letters()
    seq = [next(g) for _ in range(28)]
    assert seq[0] == "A" and seq[25] == "Z" and seq[26] == "AA" and seq[27] == "AB"


def test_example_has_expected_ids_and_no_errors(series_dir):
    s, ep = _load(series_dir)
    shots = build_shots(s, ep, {})
    assert [x.id for x in shots][:3] == ["S01A", "S01B", "S01C"]
    assert not [i for i in lint_script(s, ep, shots) if i.level == "error"]


def test_locks_are_copied_verbatim_into_keyframe_prompts(series_dir):
    s, ep = _load(series_dir)
    b = next(b for b in ep.beats if b.chars and b.props == [] and b.id == "S01C")
    p = keyframe_prompt(s, ep.scene_of(b), b)
    for name in (*b.chars, b.location):
        assert s.bible.lock(name) in p
    assert p.endswith(s.bible.style)
    assert p.startswith(b.framing)  # framing is front-loaded (template §7A)
    assert "Key light from screen left" in p


def test_video_prompt_is_motion_only(series_dir):
    s, ep = _load(series_dir)
    b = next(b for b in ep.beats if b.id == "S01C")
    vp = video_prompt(b)
    assert "Slow dolly-in" in vp and "Maintain exact character likeness" in vp
    for name in s.bible.characters:
        assert s.bible.characters[name][:40] not in vp
    assert not lint_jobs(s, [{"id": "clip:S01C", "stage": "clips", "prompt": vp}])


def test_lint_jobs_catches_missing_lock(series_dir):
    s, ep = _load(series_dir)
    shots = build_shots(s, ep, {})
    jobs = [j for j in shot_jobs(s, ep, shots) if j["id"] == "kf:S01C"]
    jobs[0]["prompt"] = jobs[0]["prompt"].replace(s.bible.characters["CHAR_Barbarika"], "a warrior")
    assert any(i.code == "E_LOCK_VERBATIM" for i in lint_jobs(s, jobs))


def test_ref_jobs_cover_every_lock(series_dir):
    s, _ = _load(series_dir)
    ids = {j["key"] for j in ref_jobs(s)}
    assert ids == set(s.bible.names())
    char = next(j for j in ref_jobs(s) if j["key"] == "CHAR_Barbarika")
    assert "turnaround sheet" in char["prompt"] and s.bible.characters["CHAR_Barbarika"] in char["prompt"]


@pytest.mark.parametrize("override,code", [
    ({"vo": {"hi": "एक।", "en": "In a world where heroes rise."}}, "E_BANNED"),
    ({"chars": ["CHAR_Nobody"]}, "E_REF"),
    ({"vo": {"hi": "एक।", "en": "There were 300 of them."}}, "W_DIGITS"),
    ({"vo": {"hi": "एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह।", "en": "Short."}}, "E_CLIP_LONG"),
    ({"vo": {"hi": "एक।", "en": "Ok."}, "motion": "", "env_motion": ""}, "W_NO_MOTION"),
    ({"camera": "Pan left and dolly in"}, "W_CAMERA_COMBO"),
    ({"vo": {"hi": "एक।"}}, "W_VO_MISSING"),
    ({"vo": {"hi": "[VERIFY: shloka]", "en": "x"}}, "W_VERIFY"),
])
def test_lint_rules(series_dir, override, code):
    write_script(series_dir, [scene([beat(**override)])])
    s, ep = _load(series_dir)
    codes = {i.code for i in lint_script(s, ep, build_shots(s, ep, {}))}
    assert code in codes


def test_verify_marker_is_error_when_strict(series_dir):
    write_script(series_dir, [scene([beat(vo={"hi": "[VERIFY: shloka]", "en": "x"})])])
    s, ep = _load(series_dir)
    assert any(i.level == "error" and i.code == "W_VERIFY" for i in lint_script(s, ep, build_shots(s, ep, {}), strict=True))


def test_revelation_needs_silent_pause(series_dir):
    write_script(series_dir, [scene([beat(revelation=True), beat()])])
    s, ep = _load(series_dir)
    assert "W_NO_PAUSE" in {i.code for i in lint_script(s, ep, build_shots(s, ep, {}))}
    write_script(series_dir, [scene([beat(revelation=True), beat(vo={}, duration=2.5)])])
    s, ep = _load(series_dir)
    assert "W_NO_PAUSE" not in {i.code for i in lint_script(s, ep, build_shots(s, ep, {}))}


def test_visual_fatigue_warning_and_still_resets(series_dir):
    long_beats = [beat(vo={}, duration=5.0) for _ in range(70)]  # 350 s of pure AI
    write_script(series_dir, [scene(long_beats)])
    s, ep = _load(series_dir)
    assert "W_FATIGUE" in {i.code for i in lint_script(s, ep, build_shots(s, ep, {}))}
    mixed = long_beats[:30] + [{"kind": "still", "action": "map", "duration": 3}] + long_beats[30:]
    write_script(series_dir, [scene(mixed)])
    s, ep = _load(series_dir)
    assert "W_FATIGUE" not in {i.code for i in lint_script(s, ep, build_shots(s, ep, {}))}


@pytest.mark.parametrize("bad", [
    [scene([{"kind": "video"}])],
    [scene([{"vo": "not a mapping"}])],
    [scene([{"surprise": 1}])],
    [{"id": 1, "beats": []}, {"id": 1, "beats": []}],
])
def test_bad_script_structure_raises(series_dir, bad):
    write_script(series_dir, bad)
    with pytest.raises(ConfigError):
        _load(series_dir)


def test_bad_bible_name_rejected(series_dir):
    p = series_dir / "bible.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("CHAR_NeelaGhoda", "Neela Ghoda"), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_series(series_dir)
