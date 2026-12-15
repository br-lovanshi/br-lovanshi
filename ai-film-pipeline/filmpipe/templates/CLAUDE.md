# {{title}} — project rules for AI agents (Claude Code)

This repo is a `filmpipe` series. Follow these rules exactly.

## Locked blocks
- `bible.yaml` holds every `[CHAR_LOCK]`, `[LOC_LOCK]`, `[PROP_LOCK]` and `[STYLE_LOCK]`. Never paraphrase them: prompts are
  compiled from them verbatim. To change a look, edit `bible.yaml`; affected outputs turn `stale` on the next `filmpipe plan`.
- Names: `CHAR_<Name>`, `LOC_<Name>`, `PROP_<Name>`; shots `S<scene><letter>` (assigned by the tool, never by hand).

## Rules
1. Image prompts = static composition. Video prompts = camera + subject motion + environmental motion ONLY.
2. Audio-first: voiceover is generated and measured before any video clip; shot lengths come from real audio.
3. One camera move per clip. Clips are 2-5 s (an `establishing` beat may reach 8 s).
4. Never animate an unapproved keyframe. Fix flaws at the still-image stage.
5. Script work is structured beats in `episodes/<ep>/script.yaml`. Never write a shloka/quotation from memory — use `[VERIFY: …]`.
6. Spell numbers out in VO; cut cliché AI phrasing; leave a silent ≥2 s beat after a revelation.

## Commands (run from this folder, `python -m filmpipe …`)
| Do this | Command |
|---|---|
| lint everything | `check` |
| compile shots/prompts/shot_list.csv | `plan` |
| draft a scene's beats | `draft --scene N [--api]` |
| lock the script (needs research ticks) | `lock` |
| run until the next human gate or hand-off | `run` (add `--mock --auto-approve` for a free dry run) |
| see what to generate by hand | `queue` → `episodes/<ep>/generation_queue.md` |
| pick up files dropped in by hand | `collect` |
| gates | `approve refs\|keyframes --all`, `reject keyframes S01C` |
| progress | `status` |
