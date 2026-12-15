from filmpipe.config import DEFAULTS, Beat
from filmpipe.timing import beat_duration, estimate_vo, gen_duration, snap, word_budget

CFG = DEFAULTS


def test_estimate_scales_with_words_and_pauses():
    a = estimate_vo("one two three four", "en", CFG)
    b = estimate_vo("one two three four five six seven eight", "en", CFG)
    assert b > a > 1.0
    assert estimate_vo("one, two. three...", "en", CFG) > estimate_vo("one two three", "en", CFG)


def test_lone_dash_is_not_a_word():
    assert estimate_vo("three — four", "en", CFG) < estimate_vo("three x four", "en", CFG)


def test_hindi_slower_than_english_per_word():
    assert estimate_vo("एक दो तीन चार पाँच", "hi", CFG) > estimate_vo("one two three four five", "en", CFG)


def test_snap_rounds_up_to_frame_grid():
    assert snap(1.01, 24) == round(25 / 24, 4)
    assert snap(1.0, 24) == 1.0


def test_beat_duration_uses_longest_language_plus_lead_and_pad():
    b = Beat(id="S01A", scene=1, vo={"hi": "x", "en": "y"})
    d = beat_duration(b, {"hi": 3.0, "en": 4.0}, CFG)
    assert d >= 4.5 - 1e-6 and d < 4.55


def test_silent_beat_uses_duration_or_default():
    assert beat_duration(Beat(id="S01A", scene=1, duration=2.5), {}, CFG) == 2.5
    assert beat_duration(Beat(id="S01A", scene=1), {}, CFG) == 3.0


def test_gen_duration_picks_smallest_supported():
    assert gen_duration(4.2, CFG) == 5
    assert gen_duration(5.1, CFG) == 6
    assert gen_duration(99, CFG) == 10


def test_word_budget_larger_for_establishing():
    assert word_budget("en", CFG, True) > word_budget("en", CFG)
