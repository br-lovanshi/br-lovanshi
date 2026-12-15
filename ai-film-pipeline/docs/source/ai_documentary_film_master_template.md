# AI Documentary & Short Film — Master Production Template

> **Purpose:** This document is the single source of truth for planning, prompting, and producing an AI documentary or short film. It is structured to be easily parsed and executed by AI coding/workflow agents (such as **Claude Code**) as well as human creators.

---

## 0. Instructions for AI Agents (Claude Code)

When using this template to generate scripts, shot lists, or prompts for a new project, follow these strict rules:
1. **Never deviate from locked blocks:** Once `[CHAR_LOCK]`, `[LOC_LOCK]`, `[PROP_LOCK]`, and `[STYLE_LOCK]` are defined in Section 3, copy them **verbatim** into every relevant image prompt. Do not use synonyms.
2. **Enforce strict naming conventions:**
   - Characters: `CHAR_<Name>` (e.g., `CHAR_Rao`)
   - Locations: `LOC_<Name>` (e.g., `LOC_Observatory`)
   - Props: `PROP_<Name>` (e.g., `PROP_Oscilloscope`)
   - Shots: `S<SceneNumber><ShotLetter>` (e.g., `S01A`, `S01B`, `S02A`)
3. **Separate Image Prompts from Video Prompts:**
   - **Image prompts** describe static composition, subject, wardrobe, location, and lighting.
   - **Video prompts** describe *only* camera movement, subject action, and environmental motion. Never re-describe static backgrounds in video prompts.
4. **Audio-First Rule:** Always calculate estimated voiceover duration *before* finalizing shot durations in the shot list.

### Recommended Project Directory Structure
```text
project_root/
├── CLAUDE.md                 # Copy of this template filled for the current project
├── 01_script/
│   ├── research_verified.md  # Fact-checked dates, quotes, and sources (Documentaries)
│   └── script_locked.md      # Final VO and dialogue script
├── 02_visual_bible/
│   ├── locks.md              # Finalized [CHAR_LOCK], [LOC_LOCK], [STYLE_LOCK]
│   └── refs/                 # Approved PNG reference sheets (CHAR_, LOC_, PROP_)
├── 03_audio/
│   ├── vo_raw/               # Generated voiceover takes (ElevenLabs, etc.)
│   ├── sfx_ambience/         # Room tone, foley, transitions
│   └── music/                # Background score
├── 04_shots/
│   ├── shot_list.csv         # Master shot table
│   ├── keyframes/            # Approved still images (S01A.png, S01B.png...)
│   └── video_clips/          # Generated video takes (S01A_v1.mp4, S01A_v2.mp4...)
└── 05_edit/
    ├── animatic/             # Still images cut to VO to verify pacing
    └── final_export/         # Graded, upscaled, finished film
```

---

## 1. Project Metadata (Fill Before Starting)

```yaml
project_title: "[Insert Title]"
format: "AI Documentary | AI Narrative Short Film"
target_duration: "[e.g., 3 minutes 30 seconds]"
aspect_ratio: "16:9 (YouTube/Doc) | 2.39:1 (Cinematic) | 9:16 (Vertical)"
frame_rate: "24fps"
visual_style: "[e.g., 1970s 35mm archival documentary, grounded realism]"
tone_and_pacing: "[e.g., Suspenseful, investigative, measured pauses]"
target_audience: "[e.g., History & science enthusiasts on YouTube]"
```

---

## 2. End-to-End Production Pipeline

Follow this exact sequence to avoid wasting generation credits and to guarantee visual and audio continuity:

1. **Phase 1 — Story, Research & Script Lock:** Write the narrative arc, verify all facts (for documentaries), and lock the spoken script.
2. **Phase 2 — Visual Bible & Reference Sheets:** Lock text descriptions and generate reference images for characters, locations, props, and style.
3. **Phase 3 — Voiceover & Animatic (Audio-First):** Generate the voiceover *before* generating video. Cut still keyframes to the voiceover to lock exact clip durations.
4. **Phase 4 — Shot List & Keyframe Generation:** Generate static images for every shot using your visual bible references. Fix all visual errors here.
5. **Phase 5 — Video Clip & Dialogue Generation:** Animate only approved keyframes for the exact durations needed by the animatic.
6. **Phase 6 — Sound Design & Music:** Layer ambience, foley/SFX, and score beneath the voiceover.
7. **Phase 7 — Post-Production & "De-AI" Finishing:** Edit aggressively, upscale, color grade with a unified LUT, and add subtle film grain.

---

## 3. Phase 1: Best Practices for Documentaries vs. AI Films

### A. AI Documentary Best Practices
* **Mandatory Fact-Checking:** AI-generated scripts frequently hallucinate dates, names, quotes, and statistics. Independently verify every factual claim before locking the script.
* **Prevent "AI Visual Fatigue":** Watching 100% AI-generated cinematic shots for 5+ minutes feels repetitive and synthetic. Break up AI footage by mixing in:
  * Animated maps, timelines, and location callouts.
  * Kinetic typography for key dates, quotes, and statistics.
  * Real archival photos, public-domain footage, or newspaper clippings (subtle Ken Burns pan/zoom).
* **Show, Don't Over-Narrate:** Leave 2–4 seconds of breathing room (no voiceover) after major revelations so visuals, ambient sound, and music carry the emotion.
* **Visual Metaphors & B-Roll:** For abstract concepts (e.g., economic collapse, radio silence, memory), use concrete macro B-roll (e.g., a flatlining oscilloscope, rain on a window, a ticking clock) rather than literal AI clichés.

### B. AI Narrative Film Best Practices
* **Micro-Story Structure:** Keep AI short films focused on 1–2 characters, 1–2 primary locations, and a single clear conflict (Goal $\rightarrow$ Obstacle $\rightarrow$ Turn $\rightarrow$ Resolution).
* **Write for Visual Action:** Replace long exposition with physical micro-actions (e.g., instead of *"He felt nervous,"* write *"His thumb taps rapidly against the ceramic mug"*).
* **Read Aloud:** Read every line of dialogue out loud. Cut overly dramatic or cliché AI phrasing ("In a world where...", "Little did they know...", "A symphony of shadows").

---

## 4. Phase 2: The Visual Bible (Master Consistency Locks)

Define these four text blocks once per project (or per scene if time/location changes).

### Master Lock Templates
```text
[CHAR_LOCK: CHAR_<Name>]
<Age, ethnicity, gender>, <hair style and color>, <distinctive facial features/glasses/beard>, wearing <exact top garment, color, fabric> over <inner layer>, <accessories>.

[LOC_LOCK: LOC_<Name>]
<Era/architectural style> <interior/exterior location>, <key foreground objects>, <midground elements>, <background details and weather/time of day>.

[PROP_LOCK: PROP_<Name>]
<Exact object name, material, color, wear-and-tear/age, distinctive markings>.

[STYLE_LOCK]
Shot on <camera/film stock, e.g., 35mm Kodak Vision3 500T>, <lens, e.g., 50mm anamorphic>, <depth of field>. <Primary lighting setup and direction, e.g., warm amber key light from screen left, cool cyan practicals in background>. <Color palette>, natural skin texture, subtle film grain, realistic shadows, <aspect ratio>.
```

### Prompts for Generating Clean Reference Sheets
Generate these *before* starting your scenes so you can feed them as image references into your image/video models:

* **Character Sheet Prompt:**
  ```text
  Character design turnaround sheet of [CHAR_LOCK]. Three full-body views side-by-side: front view, 3/4 view, and side profile, plus two close-up headshots (neutral expression and concerned expression). Neutral flat gray studio background, even soft lighting, consistent proportions and wardrobe across all views. [STYLE_LOCK].
  ```
* **Location Reference Prompt:**
  ```text
  Wide establishing architectural photograph of [LOC_LOCK], empty room with no people. Clear spatial layout showing foreground, midground, and background elements. [STYLE_LOCK].
  ```

---

## 5. Phase 3: Voice Generation & Audio Best Practices

### Voiceover (ElevenLabs / TTS) Best Practices
1. **Generate Audio Before Video:** Always finalize your voiceover tracks before animating video clips. Audio dictates pacing, cut points, and exact clip length.
2. **Script Formatting for Natural Delivery:**
   - Use **commas** for brief breaths and **em-dashes (`—`)** or **ellipses (`...`)** for dramatic pauses.
   - Spell out acronyms, numbers, and tricky proper nouns phonetically (e.g., write *"nineteen seventy-four"* instead of *"1974"*, or *"N-A-S-A"* vs *"NASA"*).
   - Break long paragraphs into 1–2 sentence chunks so you can regenerate a single line's emotional delivery without re-rolling an entire page.
3. **Voice Settings & Consistency:**
   - Lock a single Voice ID and keep stability/similarity settings consistent across the entire project.
   - For documentaries, aim for a calm, authoritative, slightly conversational tone—avoid overly booming "movie trailer" voices unless stylistically required.
4. **Dialogue & Lip-Sync:**
   - Avoid putting flat voiceover on top of a character whose mouth isn't moving (or is moving randomly).
   - Use dedicated lip-sync tools or native-audio video models for on-screen speaking shots, or cut to an over-the-shoulder / reaction / B-roll shot during dialogue.

### The 4-Layer Audio Mix (Mandatory for Realism)
Raw AI video is silent; voiceover alone feels hollow. Every scene must have 4 distinct audio layers in your editor:
1. **Dialogue / Voiceover:** Clean, compressed, EQ'd, sitting at `-6dB` to `-12dB`.
2. **Ambience (Room Tone):** Continuous low-level background sound (wind, rain, city hum, fluorescent buzz) at `-28dB` to `-35dB`. *Crucial for gluing cuts together.*
3. **Foley & SFX:** Synced sound effects (footsteps, dial clicks, paper rustling, subtle whooshes on transitions) at `-18dB` to `-24dB`.
4. **Music / Score:** Ducks under voiceover (`-22dB` to `-30dB`) and swells slightly during silent visual beats.

---

## 6. Phase 4: Reusable Shot List Template

Build this table directly from your locked voiceover. Every row equals **1 Keyframe Image $\rightarrow$ 1 Video Clip**.

| Shot ID | VO Line / Script Beat | Framing & Angle | Subject & Action | Refs Attached | Camera Move (Video) | Dur (s) | Audio / SFX Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `S01A` | *"In 1974, the radio went dead..."* | Wide shot, eye-level | `CHAR_Rao` stands alone in dim observatory looking at silent console | `CHAR_Rao`, `LOC_Obs` | Slow dolly-in | 3.5s | Low room hum, static crackle |
| `S01B` | *"...for forty-eight hours."* | Close-up, slight low angle | `CHAR_Rao`'s fingers hover over brass dial; eyes narrow | `CHAR_Rao`, `LOC_Obs` | Subtle handheld drift | 2.5s | Heavy breath, faint clock tick |
| `S01C` | *(2s VO pause)* | Extreme close-up, top-down | `PROP_Scope` needle flatlines on dusty green CRT screen | `LOC_Obs`, `PROP_Scope` | Subtle push-in | 2.0s | High electronic whine cuts out |

---

## 7. Phase 5: Keyframe & Video Prompt Templates

### A. Still-Image (Keyframe) Prompt Formula
*Attach the corresponding `CHAR_`, `LOC_`, and `PROP_` reference images when running this prompt.*

```text
[SHOT SIZE & CAMERA ANGLE] of [CHAR_LOCK], [SPECIFIC POSE, ACTION, AND FACIAL EXPRESSION], positioned [FOREGROUND / MIDGROUND / LEFT / RIGHT] inside [LOC_LOCK]. [SHOT-SPECIFIC LIGHTING OR FOCUS DETAIL]. [STYLE_LOCK].
```

**Keyframe Rules:**
* **Front-load framing:** Always place shot size and angle in the first 5 words (`Close-up, low angle...`).
* **Fix light direction:** Keep the key light on the same side (`from screen left`) across consecutive shots in the same scene.
* **Fix errors here:** Never animate a flawed image hoping the video model will fix it. Regenerate or inpaint the still frame first.

### B. Image-to-Video (Motion) Prompt Formula
*Use the approved Keyframe as the Start Frame. Describe ONLY what moves.*

```text
[CAMERA MOVEMENT AND SPEED]. [SUBJECT PRIMARY ACTION AND MICRO-EXPRESSION]. [SECONDARY ENVIRONMENTAL MOTION]. [LIGHTING / ATMOSPHERE REACTION]. Maintain exact character likeness, wardrobe, and lighting from the starting frame. Natural, measured motion, no sudden jumps.
```

**Motion Cheat Sheet:**
* **Safe Camera Moves:** `Locked-off tripod shot`, `Slow dolly-in`, `Gentle handheld drift`, `Subtle pan left/right`. *(Avoid combining two complex moves in one clip.)*
* **Safe Subject Actions:** `Blinks slowly`, `Exhales`, `Shifts gaze to the right`, `Slowly turns the dial`, `Nods slightly`. *(Avoid multi-step choreography like walking across a room and picking up an object.)*
* **Environmental Life:** Always add one subtle background motion (`raindrops sliding down glass`, `dust motes drifting in lamp light`, `subtle screen flicker`, `steam rising from cup`).

---

## 8. Phase 6: Video Clip Generation Best Practices

* **Keep Clips Short (2–5 Seconds):** AI physics and facial consistency degrade after 4–5 seconds. Plan your edit around crisp 2–4 second cuts rather than long 10-second takes.
* **Route Shots to the Right Tool:**
  * Use **Reference-to-Video models** when strict character/location continuity is required.
  * Use **Cinematic Motion models** for sweeping landscapes, complex lighting, or atmospheric B-roll.
  * Use **Lip-Sync / Native-Audio models** for talking-head or dialogue close-ups.
* **Curate Like a Film Editor:** Generate 2–3 takes for hero shots. Trim the first and last 0.5 seconds if the AI eases in awkwardly or warps at the end. Cut *on movement* to hide minor glitches.
* **Fix Small Glitches in Post:** If a clip has great acting but a minor background artifact, crop in 10%, mask it, or cover it with a quick B-roll cutaway rather than regenerating from scratch.

---

## 9. Phase 7: Post-Production & "De-AI" Finishing Checklist

Raw AI clips often look overly smooth, overly sharp, or color-mismatched between cuts. Run this finishing pass in your NLE (DaVinci Resolve, Premiere Pro, CapCut):

- [ ] **Pacing Cut:** Trim dead air and AI "wind-up" frames. Every shot should justify its screen time.
- [ ] **Upscale:** Upscale any 720p/1080p AI clips to crisp 1080p or 4K before final export.
- [ ] **Exposure & Color Match:** Balance shadows and skin tones across adjacent cuts so the lighting doesn't jump.
- [ ] **Unified Color Grade:** Apply a single subtle LUT across the entire timeline to bind different AI models and archival assets into one visual world.
- [ ] **De-AI Texture Pass:** Add subtle **35mm film grain (10–15% opacity)** and slight halation/softening to remove the plastic digital sheen.
- [ ] **Audio Mastering:** Normalize final mix to `-14 LUFS` (YouTube/web standard) with a true peak limiter at `-1.0 dBTP`.
- [ ] **Subtitles / Captions:** Add clean, readable captions (especially important for documentaries and social platforms).