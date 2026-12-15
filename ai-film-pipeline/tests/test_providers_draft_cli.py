import io
import types
import urllib.error
from pathlib import Path

import pytest
from conftest import beat, scene, write_script

from filmpipe import cli
from filmpipe.config import load_episode, load_series
from filmpipe.draft import build_prompt, draft_scene, extract_beats
from filmpipe.providers import Ctx, get_provider
from filmpipe.providers.llm import AnthropicLLM
from filmpipe.providers.voice import EdgeTTS, ElevenLabs
from filmpipe.util import PipelineError


def _job(lang="hi"):
    return {"id": f"vo:{lang}:S01A", "stage": "vo", "lang": lang, "text": "नमस्ते", "voice": {}}


def test_registry_rejects_unknown_and_wrong_kind():
    with pytest.raises(PipelineError):
        get_provider("nope", "image")
    with pytest.raises(PipelineError):
        get_provider("elevenlabs", "video")
    assert get_provider("manual", "video").name == "manual"


def test_elevenlabs_request_shape_and_errors(tmp_path):
    seen = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout):
        seen["url"], seen["headers"], seen["body"] = req.full_url, dict(req.header_items()), req.data
        return Resp(b"ID3-audio")

    job = _job("en")
    job["voice"] = {"voice_id": "V123", "stability": 0.4}
    out = ElevenLabs(opener=opener, api_key="k").generate(job, tmp_path / "S01A", Ctx(None))
    assert out.read_bytes() == b"ID3-audio" and out.suffix == ".mp3"
    assert "text-to-speech/V123" in seen["url"] and seen["headers"]["Xi-api-key"] == "k"
    assert b'"stability": 0.4' in seen["body"]

    def boom(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b"bad key"))

    with pytest.raises(PipelineError, match="401"):
        ElevenLabs(opener=boom, api_key="k").generate(job, tmp_path / "x", Ctx(None))
    with pytest.raises(PipelineError, match="voice_id"):
        ElevenLabs(opener=opener, api_key="k").generate(_job(), tmp_path / "y", Ctx(None))
    with pytest.raises(PipelineError, match="ELEVENLABS_API_KEY"):
        ElevenLabs(opener=opener).generate(job, tmp_path / "z", Ctx(None))


def test_edge_tts_uses_default_voice_and_saves(tmp_path):
    calls = {}

    class Comm:
        def __init__(self, text, voice, rate, pitch):
            calls.update(text=text, voice=voice, rate=rate)

        async def save(self, path):
            Path(path).write_bytes(b"mp3")

    out = EdgeTTS(module=types.SimpleNamespace(Communicate=Comm)).generate(_job(), tmp_path / "S01A", Ctx(None))
    assert out.exists() and calls["voice"] == "hi-IN-MadhurNeural" and calls["text"] == "नमस्ते"
    with pytest.raises(PipelineError, match="no edge voice"):
        EdgeTTS(module=types.SimpleNamespace(Communicate=Comm)).generate(_job("xx"), tmp_path / "q", Ctx(None))


class FakeClient:
    def __init__(self, text, stop="end_turn"):
        self.kw = None
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self._create))
        self._resp = types.SimpleNamespace(stop_reason=stop, content=[types.SimpleNamespace(type="text", text=text)])

    def _create(self, **kw):
        self.kw = kw
        return self._resp


def test_anthropic_llm_params_and_stop_reasons():
    c = FakeClient("hello")
    assert AnthropicLLM({"model": "claude-opus-5-5"}, client=c).complete("sys", "usr") == "hello"
    kw = c.kw
    assert kw["model"] == "claude-opus-5-5" and kw["thinking"] == {"type": "adaptive"} and kw["fallbacks"] == "default"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["output_config"] == {"effort": "high"}
    assert "temperature" not in kw  # removed on current models
    with pytest.raises(PipelineError, match="declined"):
        AnthropicLLM({}, client=FakeClient("x", "refusal")).complete("s", "u")
    with pytest.raises(PipelineError, match="cut off"):
        AnthropicLLM({}, client=FakeClient("x", "max_tokens")).complete("s", "u")


def test_draft_prompt_packet_contains_budgets_locks_and_rules(series_dir):
    s = load_series(series_dir)
    ep = load_episode(s, "S01E01")
    system, user = build_prompt(s, ep, ep.scenes[1])
    assert "[VERIFY: shloka]" in system
    assert "CHAR_Barbarika" in user and "LOC_BorderRidge" in user and "words" in user and "Bloodline of Titans" in user
    path, notes = draft_scene(s, ep, 2)  # no llm → prompt packet
    assert path.name == "draft_prompt_scene2.md" and notes == []


GOOD = """Here you go:
```yaml
beats:
  - kind: ai
    vo: {hi: "एक।", en: "One."}
    framing: "Wide shot, eye-level"
    chars: [CHAR_Barbarika]
    action: "stands"
    motion: "blinks"
    env_motion: "dust drifts"
    camera: "Slow dolly-in"
```"""


def test_draft_with_llm_writes_validated_file_and_never_touches_script(series_dir):
    s = load_series(series_dir)
    ep = load_episode(s, "S01E01")
    script_before = (series_dir / "episodes/S01E01/script.yaml").read_text(encoding="utf-8")
    llm = AnthropicLLM({}, client=FakeClient(GOOD))
    path, notes = draft_scene(s, ep, 2, llm=llm)
    assert path.name == "draft_scene2.yaml" and "beats:" in path.read_text(encoding="utf-8")
    assert (series_dir / "episodes/S01E01/script.yaml").read_text(encoding="utf-8") == script_before
    with pytest.raises(PipelineError):
        extract_beats("no yaml here: [")
    with pytest.raises(PipelineError):
        draft_scene(s, ep, 9)


def test_cli_init_check_and_refuses_overwrite(tmp_path, capsys):
    d = tmp_path / "proj"
    assert cli.main(["init", str(d), "--title", "My Doc"]) == 0
    assert (d / "episodes/S01E01/script.yaml").exists() and (d / "CLAUDE.md").exists()
    assert "My Doc" in (d / "series.yaml").read_text(encoding="utf-8")
    assert cli.main(["init", str(d)]) == 2  # refuses to overwrite
    assert cli.main(["check", "-s", str(d)]) == 0


def test_cli_check_exit_code_on_lint_error(series_dir, capsys):
    write_script(series_dir, [scene([beat(chars=["CHAR_Nobody"])])])
    assert cli.main(["check", "-s", str(series_dir), "-e", "S01E01"]) == 1
    assert "E_REF" in capsys.readouterr().out
    assert cli.main(["plan", "-s", str(series_dir), "-e", "S01E01"]) == 1  # plan reports instead of crashing


def test_cli_needs_episode_when_ambiguous(series_dir, capsys):
    import shutil
    shutil.copytree(series_dir / "episodes/S01E01", series_dir / "episodes/S01E02")
    assert cli.main(["check", "-s", str(series_dir)]) == 2
