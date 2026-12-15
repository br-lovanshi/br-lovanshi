# filmpipe — audio-first AI documentary / short-film pipeline

Turns the two documents in [`docs/source/`](docs/source) into one executable workflow:

* **Sanatan Superhero AI Filmmaking Bible** — story (Khatushyam Ji / Barbarika, Season 1), look-dev, Hindi + English narration plan.
* **AI Documentary Master Template** — locks, naming, audio-first, 4-layer mix, de-AI finishing.

You write **structured beats** (`script.yaml`) and **locks** (`bible.yaml`). `filmpipe` does the rest: lint, prompt
compilation, voiceover, timing from *real* audio, job queue, approval gates, animatic, final mix, captions.

```
 script.yaml + bible.yaml + series.yaml
        │  check ──► lint (clichés, locks, clip length, light direction, AI-fatigue…)
        │  lock  ──► research_verified.md fully ticked ──► status: locked        (gate: no paid spend before this)
        ▼
  refs ─(approve)─► vo (per language) ─► re-plan on MEASURED audio ─► keyframes ─► animatic (stills + VO)
                                                                          │ (approve keyframes)
                                                                          ▼
                                                      clips ─► final: 4-layer mix, grain/LUT, -14 LUFS, captions (per language)
```

## Quickstart

```bash
cd ai-film-pipeline
pip install -e ".[dev]"            # + ".[claude]" for `draft --api`, ".[voice]" for edge-tts
cd examples/khatushyam

python -m filmpipe check                              # lint the sample (scene 1 scripted, scenes 2-4 outline-only)
python -m filmpipe run --mock --auto-approve          # FREE dry run of everything → placeholder media, real timing/mix/captions
python -m filmpipe run                                # real run: stops and tells you what to do next
```

A real run with the default config stops at the first hand-off:

```
STOPPED — refs: waiting on 8 file(s) from the manual hand-off — see generation_queue.md
```

Open `episodes/S01E01/generation_queue.md`: every pending job with its exact prompt, negative prompt, reference files to
attach, and the path to save the result. Generate in any tool (Midjourney, Flux, Imagen, Kling, Runway, Veo, Hailuo,
Higgsfield… — or ask Claude to run the queue through a media connector it has), drop files at those paths, then:

```bash
python -m filmpipe collect            # pick up what you dropped in
python -m filmpipe approve refs --all # human gate (or: reject refs CHAR_Barbarika)
python -m filmpipe run                # continues: voiceover → keyframes → animatic …
```

New series: `python -m filmpipe init my_doc --title "My Doc"`.

## What lives where

| File | Purpose |
|---|---|
| `series.yaml` | template §1 metadata, languages, voices, providers, clip-length limits, mix levels, export |
| `bible.yaml` | `[CHAR_LOCK]` `[LOC_LOCK]` `[PROP_LOCK]` `[STYLE_LOCK]` + negative prompts — **only** place looks are defined |
| `episodes/<ep>/script.yaml` | scenes → beats (VO per language, framing, action, motion, camera…); `status: draft\|locked` |
| `episodes/<ep>/01_script/research_verified.md` | fact-check checklist; `lock` refuses while any `[ ]`/TODO remains |
| `episodes/<ep>/04_shots/shot_list.csv` | template §6 table, regenerated on every plan |
| `episodes/<ep>/generation_queue.md` | hand-off sheet for anything a provider can't generate |
| `episodes/<ep>/.filmpipe/state.json` | job status/attempts — resume-safe, edit nothing by hand |
| `episodes/<ep>/05_edit/final_export/` | `<ep>_<lang>.mp4` + `.srt` (soft subtitle track) |

Folder skeleton follows the template's `01_script … 05_edit` tree, one per episode; the visual bible and refs are shared per series.

## How the two documents were merged

| Rule (source) | Where it's enforced |
|---|---|
| Locks copied verbatim, never synonyms (template §0.1) | prompts compiled from `bible.yaml`; `E_LOCK_VERBATIM` re-checks every job |
| `CHAR_/LOC_/PROP_` + `S01A` naming (§0.2) | validated on load; shot IDs assigned by the tool (A–Z, then AA…) |
| Image prompt = static, video prompt = motion only (§0.3) | separate compilers; `E_VIDEO_STATIC` |
| Audio-first (§0.4, Phase 3) | VO jobs run before keyframes/clips; shot length = measured audio; estimates only until audio exists |
| Front-load framing, fixed key-light side (§7A) | prompt starts with framing; scene `key_light` injected; `W_LIGHT_SHIFT` |
| One camera move, one env. motion, 2–5 s clips (§7B, §8) | `W_CAMERA_COMBO`, `W_NO_ENV`, `E_CLIP_LONG` |
| Fix errors at keyframe stage (§7A) | clips never start from an unapproved keyframe |
| Fact-check before script lock (§3A) | `filmpipe lock`; paid providers refuse to run on an unlocked script |
| Breathing room after revelations; avoid AI fatigue (§3A) | `W_NO_PAUSE`, `W_FATIGUE`, `kind: still` beats (map/archival/typography) |
| Cut cliché phrasing; spell numbers (§3B, §5) | `E_BANNED`, `W_DIGITS` |
| 4-layer mix, −14 LUFS / −1 dBTP, grain, LUT, captions (§5, §9) | `assemble.py`; tune levels in `series.yaml: mix` |
| Hindi + English tracks, 75% VO-led (Bible Stage 1) | `languages: [hi, en]`; one picture cut, one final per language |
| Character/steed/arrows/Krishna anchors, saffron-gold-indigo look (Bible Stage 2) | `examples/khatushyam/bible.yaml` |
| Respect for scripture, no invented shlokas (Bible header) | drafting prompt forbids shlokas from memory (`[VERIFY: shloka]`), negative prompts, `lock` gate |

### Conflicts resolved (change in `series.yaml` if you disagree)

* **Shot length:** Bible says 6–8 s (120–150 shots per episode); template says 2–5 s because AI faces/physics degrade. Default is
  the template's 5 s cap, with `establishing: true` beats allowed 8 s. Expect ~150–250 shots per 14-min episode.
* **Prompt syntax:** Bible uses Midjourney `--cref/--ar`; template is tool-agnostic. Default `prompt_dialect: generic`;
  `midjourney` appends `--ar`. Reference images are listed as files to attach.
* **Video prompts:** Bible's sample motion prompt re-describes the scene; template forbids it. Template wins.
* **Two languages, one picture:** Hindi and English VO differ in length; shot length follows the longer one, so both finals share one cut.

## Providers

| Stage | Built in |
|---|---|
| refs / keyframes | `gemini` (`GEMINI_API_KEY`), `openai` (`OPENAI_API_KEY`), `manual`, `mock` — approved ref sheets are sent with every keyframe prompt |
| clips | `manual` (queue hand-off), `mock` (placeholders) |
| voice | `edge_tts` (free; Hindi + English), `elevenlabs` (`ELEVENLABS_API_KEY`), `manual`, `mock` |
| script drafting | `draft` writes a prompt packet; `draft --api` calls Claude (`claude-opus-5-5`, adaptive thinking, refusal fallbacks on) |

Add a provider: subclass `Provider` in `filmpipe/providers/`, implement `generate(job, out_base, ctx)`, register it in
`providers/__init__.py`. Image/video model APIs vary a lot, so none are baked in — tell me which you have keys for.

## Status — what is and isn't verified

* **Tested (50 tests, `pytest`):** config/lock validation, prompt compilation, every lint rule, state/stale/reject logic, manual hand-off,
  and a **full mock run through real ffmpeg** (two languages, durations match the timeline, audio/video/subtitle streams present, −14 LUFS,
  re-run is a no-op).
* **Written but only unit-tested against fakes** (no network access for them in the build sandbox): the `edge_tts`, `elevenlabs`, `gemini`, `openai` and
  Anthropic adapters (a live Gemini call authenticated but hit a quota error — image models need a billing-enabled key). Try one beat first (`run --until vo` on a one-beat script) before a big run.
* **Not built:** image/video generation APIs (hand-off only), real upscaling (Topaz is external — export just sets the target size),
  burned-in captions (soft `mov_text` track + `.srt` instead, to avoid font problems with Devanagari), sound-effect generation
  (drop files named `<ShotID>*.wav` into `03_audio/sfx_ambience/`; ambience = `ambience.*`, score = `music/score.*`).
* The sample Hindi narration and the research checklist are drafts for human review — `lock` is deliberately blocked until you tick them.
