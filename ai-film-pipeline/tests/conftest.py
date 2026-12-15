import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EXAMPLE = ROOT / "examples" / "khatushyam"


@pytest.fixture
def series_dir(tmp_path: Path) -> Path:
    """Fresh copy of the example series with a tiny export size so ffmpeg tests stay fast."""
    dst = tmp_path / "series"
    shutil.copytree(EXAMPLE, dst, ignore=shutil.ignore_patterns(".filmpipe", "shot_list.csv", "generation_queue.*"))
    cfg = yaml.safe_load((dst / "series.yaml").read_text(encoding="utf-8"))
    cfg["providers"]["image"] = "manual"  # tests must never hit a paid API
    cfg["export"] = {"width": 320, "height": 180, "grain": 0, "lut": None}
    (dst / "series.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return dst


def write_script(series_dir: Path, scenes: list, status: str = "draft", ep: str = "S01E01") -> None:
    p = series_dir / "episodes" / ep / "script.yaml"
    p.write_text(yaml.safe_dump({"episode": ep, "title": "T", "status": status, "scenes": scenes},
                                allow_unicode=True, sort_keys=False), encoding="utf-8")


def beat(**kw):
    base = {"kind": "ai", "framing": "Wide shot, eye-level", "chars": ["CHAR_Barbarika"], "action": "stands",
            "motion": "blinks", "env_motion": "dust drifts", "camera": "Slow dolly-in",
            "vo": {"hi": "एक दो तीन।", "en": "One two three."}}
    base.update(kw)
    return base


def scene(beats, num=1, **kw):
    s = {"id": num, "title": "S", "location": "LOC_BorderRidge", "key_light": "from screen left", "beats": beats}
    s.update(kw)
    return s
