#!/usr/bin/env python3
"""Find the real beats in a .feedpak's audio and lay bars over them.

Charts started in the feedBack editor sit on a placeholder grid (120 BPM from 0:00),
so measure numbers, the metronome and grid snapping do not match the recording.
This tool:

1. decodes the pack's full-mix stem with ffmpeg (mono, 22050 Hz),
2. finds the tempo and every beat: spectral-flux onsets, a constant-tempo fit, then a
   per-beat phase correction (a 16th-note comb over the 17 beats around each beat,
   median- and confidence-smoothed), repeated so slow drift is followed,
3. replaces beats in a fade-out or silent intro, where the onsets are too weak to trust,
   by extending the tempo of the nearest confident stretch,
4. with --plan, lays bars over the beats from the plan's `beat_grid.start` (time of the
   first downbeat, snapped to the nearest beat) and `beat_grid.meter`, prints the
   `downbeats:` list to paste into the plan, and checks the bar layout: for each 8-bar
   block, how well the drum groove at the planned bar lines matches the song's average
   groove, compared with the same block shifted by 1, 2 or 3 beats. A missing or extra
   beat (a 6/4 bar in the wrong place) shows up as blocks that fit better shifted.
   The check cannot tell beat 1 from beat 3 if the whole song is shifted by two beats:
   pick the downbeat by ear or from a transcription, then let the check confirm it.

tools/feedpak_structure.py then writes beats, tempos and time signatures from the plan:

    beat_grid:
      start: 0.19                  # bar 1 downbeat (seconds), from this tool's beat list
      meter: {1: 4, 8: 6, 9: 4}    # beats per bar (quarter notes), from that bar on
      downbeats: [0.19, 2.181, ...]  # printed by this tool, one per bar

Needs numpy, scipy and ffmpeg.

Usage:
    python3 tools/feedpak_beat_track.py SONG.feedpak                 # tempo and beat list
    python3 tools/feedpak_beat_track.py SONG.feedpak --plan PLAN.yaml
    python3 tools/feedpak_beat_track.py SONG.feedpak --bpm 120       # tempo hint (octave)
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import yaml

SR = 22050
HOP = 128
FR = SR / HOP


def decode(pack: str) -> tuple[np.ndarray, float]:
    """Mono float32 audio of the full mix, and the song duration from the manifest."""
    z = zipfile.ZipFile(pack)
    man = yaml.safe_load(z.read("manifest.yaml"))
    stems = man.get("stems") or []
    files = [s["file"] for s in stems if s.get("id") in ("full", "mix")] + [s["file"] for s in stems]
    files += [n for n in z.namelist() if n.startswith("stems/")]
    if not files:
        raise SystemExit("no audio stem in the pack")
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / Path(files[0]).name
        src.write_bytes(z.read(files[0]))
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-ac", "1", "-ar", str(SR),
                              "-f", "f32le", "-"], check=True, capture_output=True).stdout
    y = np.frombuffer(raw, dtype=np.float32)
    return y, float(man.get("duration") or len(y) / SR)


def flux(y: np.ndarray, n: int = 1024, bands=None) -> np.ndarray | list[np.ndarray]:
    """Spectral-flux onset strength at HOP, trend removed and normalised."""
    w = np.hanning(n).astype(np.float32)
    f = np.fft.rfftfreq(n, 1 / SR)
    frames = 1 + (len(y) - n) // HOP
    out = np.zeros((frames, 1 if bands is None else len(bands)), dtype=np.float32)
    prev = None
    for s in range(0, frames, 4096):
        idx = np.arange(s, min(frames, s + 4096))
        X = np.log1p(10 * np.abs(np.fft.rfft(np.stack([y[i * HOP:i * HOP + n] for i in idx]) * w, axis=1)))
        d = np.maximum(0, np.diff(np.vstack([X[:1] if prev is None else prev[None], X]), axis=0))
        if bands is None:
            out[idx, 0] = d.sum(1)
        else:
            for j, (lo, hi) in enumerate(bands):
                out[idx, j] = d[:, (f >= lo) & (f < hi)].sum(1)
        prev = X[-1]
    res = []
    for j in range(out.shape[1]):
        e = out[:, j].astype(float)
        e = np.maximum(e - np.convolve(e, np.ones(int(FR)) / int(FR), "same"), 0)
        res.append(e / (e.std() + 1e-9))
    return res[0] if bands is None else res


def sample(env: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Peak onset strength within one frame of each time (0 outside the audio)."""
    i = np.round(np.asarray(t) * FR).astype(int)
    v = np.zeros(i.shape)
    ok = (i >= 1) & (i < len(env) - 1)
    ii = i[ok]
    v[ok] = np.maximum.reduce([env[ii - 1], env[ii], env[ii + 1]])
    return v


def global_tempo(env: np.ndarray, hint: float | None) -> tuple[float, float]:
    """Constant tempo (BPM) and phase (s) that best fit the 8th-note onsets of the whole song."""
    dur = len(env) / FR
    if hint is None:
        # autocorrelation over 70-180 BPM, mildly preferring ~120 to settle octave choices
        e = env - env.mean()
        spec = np.fft.rfft(e, 2 * len(e))
        ac = np.fft.irfft(spec * np.conj(spec))[: len(e)]
        lags = np.arange(int(FR * 60 / 180), int(FR * 60 / 70))
        bpm = 60 * FR / lags
        score = ac[lags] * np.exp(-0.5 * (np.log2(bpm / 120) / 0.9) ** 2)
        hint = float(bpm[int(np.argmax(score))])

    def comb(bpm: float) -> tuple[float, float]:
        per = 60 / bpm / 2
        best = (-1.0, 0.0)
        for off in np.arange(0, 2 * per, 0.004):
            v = sample(env, np.arange(off, dur, per)).mean()
            if v > best[0]:
                best = (v, off)
        return best

    coarse = max((comb(b)[0], b) for b in np.arange(hint * 0.97, hint * 1.03, 0.05))[1]
    fine = max((comb(b)[0], b) for b in np.arange(coarse - 0.06, coarse + 0.061, 0.005))[1]
    # the 8th-note comb cannot tell beats from off-beats: the beats are the stronger half
    P = 60 / fine
    off = comb(fine)[1] % P
    if sample(env, np.arange(off + P / 2, dur, P)).mean() > sample(env, np.arange(off, dur, P)).mean():
        off = (off + P / 2) % P
    return float(fine), off


def track(env: np.ndarray, bpm: float, phase: float, passes: int = 4) -> tuple[np.ndarray, np.ndarray]:
    """Beat times following the music's phase, and a confidence per beat."""
    P = 60 / bpm
    dur = len(env) / FR
    first = phase - np.floor(phase / P) * P
    ref = first + np.arange(int((dur - first) / P) + 1) * P
    K = len(ref)
    offs = np.arange(-0.07, 0.0701, 0.002)
    for _ in range(passes):
        delta = np.zeros(K)
        conf = np.zeros(K)
        for k in range(K):
            ks = np.arange(max(0, k - 8), min(K, k + 9))
            base = ref[ks]
            nxt = np.append(ref[ks[1:]], ref[ks[-1]] + P)
            step = (nxt - base) / 4
            ww = np.concatenate([np.full(len(ks), 2.0), np.ones(3 * len(ks))])  # beats count double
            sc = np.empty(len(offs))
            for j, o in enumerate(offs):
                tb = base + o
                pts = np.concatenate([tb, tb + step, tb + 2 * step, tb + 3 * step])
                sc[j] = (sample(env, pts) * ww).sum() / ww.sum()
            j = int(np.argmax(sc))
            delta[k] = offs[j]
            conf[k] = sc[j] - np.median(sc)
        med = np.array([np.median(delta[max(0, k - 4):k + 5]) for k in range(K)])
        wts = np.clip(conf, 0.05, None)
        sm = np.array([np.average(med[max(0, k - 4):k + 5], weights=wts[max(0, k - 4):k + 5]) for k in range(K)])
        ref = ref + sm
        if np.abs(sm).max() < 0.004:
            break
    return ref, conf


def fix_weak_ends(beats: np.ndarray, conf: np.ndarray, frac: float = 0.25) -> tuple[np.ndarray, int, int]:
    """Re-space beats before the first / after the last confident beat at the nearby tempo."""
    good = np.flatnonzero(conf >= frac * np.median(conf))
    a, b = int(good[0]), int(good[-1])
    out = beats.copy()
    if b < len(beats) - 1:
        ks = np.arange(max(a, b - 31), b + 1)
        slope, icpt = np.polyfit(ks, beats[ks], 1)
        out[b + 1:] = icpt + slope * np.arange(b + 1, len(beats))
    if a > 0:
        ks = np.arange(a, min(b, a + 31) + 1)
        slope, icpt = np.polyfit(ks, beats[ks], 1)
        out[:a] = icpt + slope * np.arange(a)
    return out, a, b


def lay_bars(beats: np.ndarray, start: float, meter: dict[int, int]) -> list[tuple[int, int, int]]:
    """(bar number, first beat index, beats in bar) for every bar that starts inside the beats."""
    k = int(np.argmin(np.abs(beats - start)))
    bars, bar, n = [], 1, meter.get(1, 4)
    while k < len(beats):
        n = meter.get(bar, n)
        bars.append((bar, k, n))
        k += n
        bar += 1
    return bars


def check_layout(y: np.ndarray, beats: np.ndarray, bars: list[tuple[int, int, int]]) -> None:
    """Groove fit of each 8-bar block at its planned bar lines vs shifted by 1-3 beats."""
    from scipy.ndimage import median_filter

    n, hop = 2048, 256
    fr = SR / hop
    fr_ = np.lib.stride_tricks.sliding_window_view(y, n)[::hop] * np.hanning(n).astype(np.float32)
    f = np.fft.rfftfreq(n, 1 / SR)
    sel = ((f >= 30) & (f < 90)) | ((f >= 1000) & (f < 4000))
    X = np.abs(np.fft.rfft(fr_, axis=1))[:, sel].astype(np.float32)
    fs = f[sel]
    H = median_filter(X, size=(31, 1))
    Pm = median_filter(X, size=(1, 9))
    perc = X * (Pm ** 2 / (Pm ** 2 + H ** 2 + 1e-12))
    envs = []
    for lo, hi in ((30, 90), (1000, 4000)):  # kick, snare/attack
        S = np.log1p(100 * perc[:, (fs >= lo) & (fs < hi)])
        e = np.maximum(np.diff(S, axis=0, prepend=S[:1]), 0).sum(1)
        e = np.maximum(e - np.convolve(e, np.ones(int(fr)) / int(fr), "same"), 0)
        envs.append(e / (e.std() + 1e-9))

    def at(e, t):
        i = int(round(t * fr))
        return e[max(i - 2, 0):i + 3].max() if 0 <= i < len(e) else 0.0

    K = len(beats) - 1
    slots = np.zeros((K * 4, 2))
    for k in range(K):
        for s in range(4):
            t = beats[k] + (beats[k + 1] - beats[k]) * s / 4
            slots[k * 4 + s] = [at(e, t) for e in envs]

    def bar_feat(k):  # first 4 beats from beat k, 16 slots x 2 bands, mean removed
        if k < 0 or k * 4 + 16 > len(slots):
            return None
        x = slots[k * 4:k * 4 + 16]
        return x - x.mean(0)

    feats = [bar_feat(k) for _, k, _ in bars]
    T = np.mean([x for x in feats if x is not None], axis=0)
    print("\nbar-layout check: groove fit at the planned bar lines (shift 0) and shifted by 1-3 beats")
    print("  bars       time      shift0  shift1  shift2  shift3")
    for i in range(0, len(bars), 8):
        blk = bars[i:i + 8]
        row = []
        for sh in range(4):
            xs = [bar_feat(k + sh) for _, k, _ in blk]
            xs = [x for x in xs if x is not None]
            row.append(np.mean([(x * T).sum() for x in xs]) if xs else float("nan"))
        flag = "" if np.nanargmax(row) == 0 else "   <-- fits better shifted"
        print(f"  {blk[0][0]:3d}-{blk[-1][0]:<3d}  {beats[blk[0][1]]:8.2f}  "
              + "  ".join(f"{v:6.1f}" for v in row) + flag)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pack")
    ap.add_argument("--plan", help="structure plan with beat_grid.start and beat_grid.meter")
    ap.add_argument("--bpm", type=float, help="approximate tempo, to pick the right octave")
    a = ap.parse_args()

    y, duration = decode(a.pack)
    env = flux(y)
    bpm, phase = global_tempo(env, a.bpm)
    beats, conf = track(env, bpm, phase)
    beats, first_ok, last_ok = fix_weak_ends(beats, conf)
    beats = beats[(beats >= 0) & (beats <= duration)]
    hit = sample(env, beats[first_ok:last_ok]).mean()
    miss = sample(env, beats[first_ok:last_ok] + 30 / bpm).mean()
    print(f"tempo {bpm:.3f} BPM (constant fit), {len(beats)} beats {beats[0]:.3f}-{beats[-1]:.3f} s")
    print(f"onset strength on beats {hit:.2f} vs half a beat later {miss:.2f}")
    if first_ok > 0 or last_ok < len(conf) - 1:
        print(f"weak onsets before beat {first_ok} / after beat {last_ok} "
              f"({beats[min(last_ok, len(beats) - 1)]:.2f} s): re-spaced at the nearby tempo")
    if not a.plan:
        print("\nbeat  time      local BPM")
        for k in range(0, len(beats) - 1, 4):
            print(f"{k:4d}  {beats[k]:8.3f}  {60 / np.mean(np.diff(beats[k:k + 5])):7.2f}")
        return 0

    grid = (yaml.safe_load(Path(a.plan).read_text()) or {}).get("beat_grid") or {}
    if "start" not in grid:
        print("the plan needs beat_grid.start (time of the first downbeat)", file=sys.stderr)
        return 1
    meter = {int(k): int(v) for k, v in (grid.get("meter") or {1: 4}).items()}
    bars = lay_bars(beats, float(grid["start"]), meter)
    check_layout(y, beats, bars)
    times = [round(float(beats[k]), 3) for _, k, _ in bars]
    print(f"\n{len(bars)} bars. Paste into the plan's beat_grid:\n")
    lines, line = [], "  downbeats: ["
    for i, t in enumerate(times):
        item = f"{t:.3f}" + (", " if i < len(times) - 1 else "]")
        if len(line) + len(item) > 100:
            lines.append(line.rstrip())
            line = "    "
        line += item
    lines.append(line)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
