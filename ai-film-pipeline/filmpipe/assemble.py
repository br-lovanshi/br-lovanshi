"""ffmpeg assembly: animatic (stills + VO) and final (clips + 4-layer mix + de-AI finish).

Template §5 four layers: VO / ambience / foley-SFX / music (ducked under VO).
Template §9 finish: unified grade (optional LUT), subtle grain, -14 LUFS / -1 dBTP, captions.
"""
from __future__ import annotations

import os
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .config import Episode, Series
from .plan import Shot
from .state import AUDIO_EXTS, Store, find_file
from .util import PipelineError, file_sig, probe_duration, run, sha, write_json, write_text

SR = 48000
ISO3 = {"hi": "hin", "en": "eng", "sa": "san", "gu": "guj", "mr": "mar", "bn": "ben", "ta": "tam", "te": "tel"}


@dataclass
class Placed:
    shot: Shot
    start: float


def place_shots(shots: list[Shot]) -> list[Placed]:
    t, out = 0.0, []
    for s in shots:
        out.append(Placed(s, round(t, 4)))
        t += s.dur
    return out


def total_len(shots: list[Shot]) -> float:
    return round(sum(s.dur for s in shots), 4)


# ---------- video segments ------------------------------------------------------------------

def _segment(series: Series, work: Path, p: Placed, src: Path, is_video: bool, kenburns: bool) -> Path:
    cfg = series.cfg
    W, H, F = int(cfg["export"]["width"]), int(cfg["export"]["height"]), int(cfg["fps"])
    dur = p.shot.dur
    clip = cfg["timing"]["clip"]
    head = 0.0
    if is_video:
        clip_len = probe_duration(src)
        if clip_len - clip["trim_head"] - clip["trim_tail"] >= dur:  # trim AI ease-in / warp-out (template §8)
            head = float(clip["trim_head"])
    sig = sha(file_sig(src), dur, W, H, F, head, kenburns, is_video)
    out = work / "segments" / f"{p.shot.id}_{sig}.mp4"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    fit = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    enc = ["-an", "-r", str(F), "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p"]
    if is_video:
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{head}", "-i", str(src),
               "-vf", f"tpad=stop_mode=clone:stop_duration={dur},{fit},fps={F},format=yuv420p", "-t", f"{dur}", *enc, str(out)]
    elif kenburns:  # slow push-in on archival / map / typography stills (template §3A)
        big = f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2}"
        zp = f"zoompan=z='min(zoom+0.0006,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={F}"
        cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(F), "-i", str(src),
               "-vf", f"{big},{zp},format=yuv420p", "-t", f"{dur}", *enc, str(out)]
    else:
        cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(F), "-i", str(src),
               "-vf", f"{fit},fps={F},format=yuv420p", "-t", f"{dur}", *enc, str(out)]
    tmp = out.with_suffix(".part.mp4")
    cmd[-1] = str(tmp)
    run(cmd, what=f"segment {p.shot.id}")
    os.replace(tmp, out)
    return out


def _concat(segments: list[Path], out: Path) -> None:
    lst = out.with_suffix(".txt")
    write_text(lst, "".join(f"file '{p.as_posix()}'\n" for p in segments))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)],
        what="concat")


# ---------- audio ---------------------------------------------------------------------------

def _to_wav(src: Path, work: Path) -> Path:
    dst = work / "wav" / f"{src.stem}_{sha(file_sig(src))}.wav"
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(dst)],
            what=f"decode {src.name}")
    return dst


def _vo_track(placed: list[Placed], lang: str, store: Store, series: Series, work: Path, total: float, out: Path):
    """Place each VO line at shot start + lead-in on one mono track; return (cues, last_end)."""
    lead = float(series.cfg["timing"]["lead_in"])
    buf = bytearray(int(total * SR) * 2)
    cues: list[tuple[float, float, str]] = []
    for p in placed:
        text = p.shot.beat.vo.get(lang)
        if not text:
            continue
        job = store.get(f"vo:{lang}:{p.shot.id}")
        f = store.find_out(job)
        if f is None:
            raise PipelineError(f"missing VO file for {job['id']}")
        with wave.open(str(_to_wav(f, work)), "rb") as w:
            data = w.readframes(w.getnframes())
        off = int((p.start + lead) * SR) * 2
        end = min(len(buf), off + len(data))
        buf[off:end] = data[: end - off]
        cues.append((p.start + lead, p.start + lead + len(data) / 2 / SR, text))
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(bytes(buf))
    return cues


def _srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def write_srt(path: Path, cues: list[tuple[float, float, str]]) -> None:
    write_text(path, "".join(f"{i}\n{_srt_time(a)} --> {_srt_time(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(cues, 1)))


def _beds(ep: Episode) -> tuple[Path | None, Path | None, list[tuple[float, Path]]]:
    a = ep.dir / "03_audio"
    amb = find_file(a / "sfx_ambience", "ambience", AUDIO_EXTS)
    mus = find_file(a / "music", "score", AUDIO_EXTS)
    return amb, mus, []


def _mix(series: Series, ep: Episode, placed: list[Placed], vo_wav: Path, total: float, out: Path) -> list[str]:
    """4-layer mix → loudness-normalised wav. Returns notes about missing layers."""
    m = series.cfg["mix"]
    amb, mus, _ = _beds(ep)
    sfx_dir = ep.dir / "03_audio" / "sfx_ambience"
    sfx: list[tuple[float, Path]] = []
    for p in placed:
        for ext in AUDIO_EXTS:
            sfx += [(p.start, f) for f in sorted(sfx_dir.glob(f"{p.shot.id}*{ext}"))]
    notes: list[str] = []
    if amb is None:
        notes.append("no ambience bed (03_audio/sfx_ambience/ambience.*) — glue layer missing")
    if mus is None:
        notes.append("no score (03_audio/music/score.*)")
    if not sfx:
        notes.append("no SFX files (03_audio/sfx_ambience/<ShotID>*.wav)")

    inputs = ["-i", str(vo_wav)]
    parts = ["[0:a]asplit=2[v0][vokey]", f"[v0]volume={m['vo_db']}dB[vo]"]
    labels = ["[vo]"]
    idx = 1
    if amb:
        inputs += ["-stream_loop", "-1", "-i", str(amb)]
        parts.append(f"[{idx}:a]volume={m['ambience_db']}dB,atrim=0:{total}[amb]")
        labels.append("[amb]")
        idx += 1
    if mus:
        inputs += ["-stream_loop", "-1", "-i", str(mus)]
        parts.append(f"[{idx}:a]volume={m['music_db']}dB,atrim=0:{total}[m0]")
        if m["duck_music"]:
            parts.append("[m0][vokey]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400[mus]")
        else:
            parts.append("[m0]anull[mus]")
        labels.append("[mus]")
        idx += 1
    for k, (start, f) in enumerate(sfx):
        ms = int(start * 1000)
        inputs += ["-i", str(f)]
        parts.append(f"[{idx}:a]volume={m['sfx_db']}dB,adelay={ms}|{ms}[sfx{k}]")
        labels.append(f"[sfx{k}]")
        idx += 1
    parts.append(
        f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,"
        f"loudnorm=I={m['lufs']}:TP={m['true_peak']}:LRA=11,atrim=0:{total}[aout]"
    )
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(parts), "-map", "[aout]",
         "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(out)], what="audio mix")
    return notes


# ---------- renders -------------------------------------------------------------------------

def _timeline_json(ep: Episode, placed: list[Placed]) -> None:
    write_json(ep.dir / "05_edit" / "timeline.json",
               [{"shot": p.shot.id, "start": p.start, "dur": p.shot.dur, "kind": p.shot.beat.kind} for p in placed])


def render(series: Series, ep: Episode, shots: list[Shot], store: Store, lang: str, *, mode: str) -> tuple[Path, list[str]]:
    """mode = 'animatic' (keyframe stills + VO) or 'final' (clips + full mix + finish)."""
    if mode not in ("animatic", "final"):
        raise ValueError(mode)
    if lang not in series.languages:
        raise PipelineError(f"language `{lang}` not in series languages")
    work = ep.dir / "05_edit" / "_work"
    work.mkdir(parents=True, exist_ok=True)
    placed = place_shots(shots)
    total = total_len(shots)
    _timeline_json(ep, placed)

    def source(p: Placed) -> tuple[Path, bool, bool]:
        kf = store.find_out(store.get(f"kf:{p.shot.id}"))
        if mode == "animatic" or p.shot.beat.kind == "still":
            if kf is None:
                raise PipelineError(f"missing keyframe for {p.shot.id}")
            return kf, False, mode == "final"
        clip = store.find_out(store.get(f"clip:{p.shot.id}"))
        if clip is None:
            raise PipelineError(f"missing video clip for {p.shot.id}")
        return clip, True, False

    srcs = [source(p) for p in placed]
    workers = max(1, min(4, os.cpu_count() or 1))
    with ThreadPoolExecutor(workers) as ex:
        segs = list(ex.map(lambda a: _segment(series, work, a[0], a[1][0], a[1][1], a[1][2]), zip(placed, srcs)))
    silent = work / f"{mode}_{lang}_silent.mp4"
    _concat(segs, silent)

    vo_wav = work / f"vo_{lang}.wav"
    cues = _vo_track(placed, lang, store, series, work, total, vo_wav)

    if mode == "animatic":
        outdir = ep.dir / "05_edit" / "animatic"
        outdir.mkdir(parents=True, exist_ok=True)
        out = outdir / f"{ep.code}_animatic_{lang}.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(vo_wav), "-map", "0:v", "-map", "1:a",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{total}", str(out)], what="animatic mux")
        return out, []

    mix_wav = work / f"mix_{lang}.wav"
    notes = _mix(series, ep, placed, vo_wav, total, mix_wav)
    outdir = ep.dir / "05_edit" / "final_export"
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / f"{ep.code}_{lang}.mp4"
    srt = outdir / f"{ep.code}_{lang}.srt"
    write_srt(srt, cues)
    ex_cfg = series.cfg["export"]
    vf = [f"noise=alls={int(ex_cfg['grain'])}:allf=t+u"] if ex_cfg.get("grain") else []
    if ex_cfg.get("lut"):
        lut = Path(str(ex_cfg["lut"]))
        lut = lut if lut.is_absolute() else series.root / lut
        if not lut.is_file():
            raise PipelineError(f"export.lut not found: {lut}")
        vf.insert(0, f"lut3d=file='{lut.as_posix()}'")
    vf.append("format=yuv420p")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(mix_wav), "-i", str(srt),
         "-map", "0:v", "-map", "1:a", "-map", "2:s", "-vf", ",".join(vf),
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-c:a", "aac", "-b:a", "192k",
         "-c:s", "mov_text", "-metadata:s:s:0", f"language={ISO3.get(lang, lang)}", "-t", f"{total}", str(out)],
        what="final mux")
    return out, notes
