#!/usr/bin/env python3
"""Build Matt Wright's "Diagonals Exercise" as a loopable .feedpak.

The source is a locked Guitar Pro file, so the notes come from its PDF printout
(transcribed below, and checked against it by `check_against_pdf`).

The exercise is a 2-bar cell of eighth notes at 120 bpm: one note per string across
4 strings, with the four fingers on four frets in a diagonal (frets 12-13-14-15,
then 12-14-13-15, and the same shapes reversed in bar 2). Eight variations change
the string order (up, down, up with string skips, down with string skips) and
whether the alternate picking starts on a downstroke or an upstroke.

As the PDF says, each variation is played on the top 4 strings (D G B e), then the
next set down (A D G B), then the lowest set (E A D G), and the whole thing is
shifted down one fret at a time until it reaches fret 1.

Presets (one pack each, see PRESETS):
  full                the whole printed routine (19.5 min)
  quick-loops         each printed variation at frets 12-15 on the top strings, cell x4
  reversed-routine    the full routine climbing from frets 1-4 on the low strings to 12-15
  reversed-diagonals  every cell starts on the opposite slope (printed bar 2 first)
  wide-skips          new string orders where every move skips at least one string

Pack layout (all presets):
  - one section per variation, starting with a 1-bar click count-in,
  - one part (phrase) per 2-bar cell, so Section Practice can loop a single cell,
  - stems: guitar (synthesized clean guitar), click (metronome), full (both).

Usage:
    python3 songs/diagonals/build.py OUT_DIR [--preset NAME|all] [--bpm 120]
                                             [--high-fret N] [--low-fret N]

Writes OUT_DIR/Matt_Wright_-_Diagonals_Exercise[_-_<Preset>].feedpak and refreshes the
preset's section/part plan (songs/diagonals/structure.yaml for `full`,
songs/diagonals/plans/<preset>.yaml for the others). With --high-fret/--low-fret the
plan goes to the build folder instead, so committed plans are never overwritten.
Needs numpy, pyyaml, Pillow and ffmpeg (with libvorbis).
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OPEN = [40, 45, 50, 55, 59, 64]          # E2 A2 D3 G3 B3 E4, string 0 = low E
STRING_NAMES = "EADGBe"
SR = 44100

# Fret offset (0..3 above the position) for each string of a 4-string group,
# lowest string first. Four half-bars make the 2-bar cell.
SHAPES = ([0, 1, 2, 3], [0, 2, 1, 3], [3, 2, 1, 0], [3, 1, 2, 0])
# Order the 4 strings of the group are picked in.
ORDERS = {"up": [0, 1, 2, 3], "down": [3, 2, 1, 0],
          "up_skips": [0, 2, 1, 3], "down_skips": [3, 1, 2, 0],
          "up_wide": [1, 3, 0, 2], "down_wide": [2, 0, 3, 1]}   # every move skips a string
# (section name, string order, first pick stroke: 0 = down, 1 = up)
VARIATIONS = [
    ("v1_downstroke_up", "up", 0),
    ("v2_upstroke_up", "up", 1),
    ("v3_downstroke_down", "down", 0),
    ("v4_upstroke_down", "down", 1),
    ("v5_downstroke_up_string_skips", "up_skips", 0),
    ("v6_upstroke_up_string_skips", "up_skips", 1),
    ("v7_downstroke_down_string_skips", "down_skips", 0),
    ("v8_upstroke_down_string_skips", "down_skips", 1),
]
WIDE_VARIATIONS = [
    ("w1_downstroke_up_wide_skips", "up_wide", 0),
    ("w2_upstroke_up_wide_skips", "up_wide", 1),
    ("w3_downstroke_down_wide_skips", "down_wide", 0),
    ("w4_upstroke_down_wide_skips", "down_wide", 1),
]
GROUPS = [2, 1, 0]                       # lowest string of each group: D-G-B-e, A-D-G-B, E-A-D-G

# One pack per preset. bases = position (fret of finger 1) in play order; groups = string
# sets in play order; reps = times each cell is played in a row; swap_bars = start each
# cell with the printed bar 2. `about` goes into the plan header.
PRESETS = {
    "full": {
        "title": "Diagonals Exercise", "slug": "", "subtitle": "Exercise · Matt Wright",
        "about": ["Cells go D-G-B-e, A-D-G-B, E-A-D-G, then shift down a fret,",
                  "from frets 12-15 to frets 1-4."],
        "variations": VARIATIONS, "bases": list(range(12, 0, -1)), "groups": GROUPS,
        "reps": 1, "swap_bars": False, "plan": "structure.yaml"},
    "quick-loops": {
        "title": "Diagonals Exercise - Quick Loops", "slug": "Quick_Loops",
        "subtitle": "Quick Loops · Matt Wright",
        "about": ["Each printed variation on D-G-B-e at frets 12-15,",
                  "its cell played 4 times in a row."],
        "variations": VARIATIONS, "bases": [12], "groups": [2],
        "reps": 4, "swap_bars": False, "plan": "plans/quick-loops.yaml"},
    "reversed-routine": {
        "title": "Diagonals Exercise - Reversed Routine", "slug": "Reversed_Routine",
        "subtitle": "Reversed Routine · Matt Wright",
        "about": ["Cells go E-A-D-G, A-D-G-B, D-G-B-e, then shift up a fret,",
                  "from frets 1-4 to frets 12-15."],
        "variations": VARIATIONS, "bases": list(range(1, 13)), "groups": GROUPS[::-1],
        "reps": 1, "swap_bars": False, "plan": "plans/reversed-routine.yaml"},
    "reversed-diagonals": {
        "title": "Diagonals Exercise - Reversed Diagonals", "slug": "Reversed_Diagonals",
        "subtitle": "Reversed Diagonals · Matt Wright",
        "about": ["Every cell starts on the opposite slope (printed bar 2 first).",
                  "Frets 12-15 on D-G-B-e, A-D-G-B, E-A-D-G, each cell twice."],
        "variations": VARIATIONS, "bases": [12], "groups": GROUPS,
        "reps": 2, "swap_bars": True, "plan": "plans/reversed-diagonals.yaml"},
    "wide-skips": {
        "title": "Diagonals Exercise - Wide String Skips", "slug": "Wide_String_Skips",
        "subtitle": "Wide String Skips · Matt Wright",
        "about": ["Every move skips a string (set strings 2-4-1-3 up, 3-1-4-2 down).",
                  "Frets 12-15 on D-G-B-e, A-D-G-B, E-A-D-G, each cell twice."],
        "variations": WIDE_VARIATIONS, "bases": [12], "groups": GROUPS,
        "reps": 2, "swap_bars": False, "plan": "plans/wide-skips.yaml"},
}

# The tab as printed in the PDF (frets 12-15), one 2-bar system per line:
# Variation 1 on all three string groups, then the first cell of variations 2-8.
PDF_TAB = [
    (1, 2, "D12 G13 B14 e15 D12 G14 B13 e15 D15 G14 B13 e12 D15 G13 B14 e12"),
    (1, 1, "A12 D13 G14 B15 A12 D14 G13 B15 A15 D14 G13 B12 A15 D13 G14 B12"),
    (1, 0, "E12 A13 D14 G15 E12 A14 D13 G15 E15 A14 D13 G12 E15 A13 D14 G12"),
    (2, 2, "D12 G13 B14 e15 D12 G14 B13 e15 D15 G14 B13 e12 D15 G13 B14 e12"),
    (3, 2, "e15 B14 G13 D12 e15 B13 G14 D12 e12 B13 G14 D15 e12 B14 G13 D15"),
    (4, 2, "e15 B14 G13 D12 e15 B13 G14 D12 e12 B13 G14 D15 e12 B14 G13 D15"),
    (5, 2, "D12 B14 G13 e15 D12 B13 G14 e15 D15 B13 G14 e12 D15 B14 G13 e12"),
    (6, 2, "D12 B14 G13 e15 D12 B13 G14 e15 D15 B13 G14 e12 D15 B14 G13 e12"),
    (7, 2, "e15 G13 B14 D12 e15 G14 B13 D12 e12 G14 B13 D15 e12 G13 B14 D15"),
    (8, 2, "e15 G13 B14 D12 e15 G14 B13 D12 e12 G14 B13 D15 e12 G13 B14 D15"),
]

NOTE_DEFAULTS = {"sus": 0.0, "sl": -1, "slu": -1, "bn": 0.0, "ho": False, "po": False, "hm": False,
                 "hp": False, "pm": False, "mt": False, "tr": False, "ac": False, "tp": False,
                 "ln": False, "vb": False, "fhm": False, "plk": False, "slp": False, "rh": -1,
                 "pkd": -1, "fg": -1, "ig": False}


# ---------------------------------------------------------------- the exercise
def cell(order: str, low_string: int, base: int, first_stroke: int, swap_bars: bool = False):
    """The 16 notes of one 2-bar cell as (index, string, fret, pick, finger)."""
    shapes = SHAPES[2:] + SHAPES[:2] if swap_bars else SHAPES
    out = []
    for h, shape in enumerate(shapes):
        for i, k in enumerate(ORDERS[order]):
            idx = h * 4 + i
            out.append((idx, low_string + k, base + shape[k], (first_stroke + idx) % 2, shape[k] + 1))
    return out


def check_against_pdf():
    for var, low, expected in PDF_TAB:
        _, order, stroke = VARIATIONS[var - 1]
        got = " ".join(f"{STRING_NAMES[s]}{f}" for _, s, f, _, _ in cell(order, low, 12, stroke))
        assert got == expected, f"variation {var}: generated {got!r}, PDF has {expected!r}"


def layout(preset: dict, bpm: float):
    """Place every note. Returns notes, anchors, sections (bar numbers), end bar, beat length."""
    beat = 60.0 / bpm
    bar = 4 * beat
    eighth = beat / 2
    notes, anchors, sections = [], [], []
    m = 1                                    # current bar number (1-based)
    for name, order, stroke in preset["variations"]:
        sec = {"name": name, "bar": m, "parts": [], "cells": []}
        m += 1                               # count-in bar
        for base in preset["bases"]:
            for low_string in preset["groups"]:
                for _ in range(preset["reps"]):
                    t0 = (m - 1) * bar
                    sec["cells"].append((m, base, low_string))
                    if sec["cells"][1:]:
                        sec["parts"].append(m)
                    if not anchors or anchors[-1]["fret"] != base:
                        anchors.append({"time": round(t0, 3), "fret": base, "width": 4})
                    for idx, s, f, pick, finger in cell(order, low_string, base, stroke,
                                                        preset["swap_bars"]):
                        notes.append({"t": round(t0 + idx * eighth, 3), "s": s, "f": f,
                                      "pkd": pick, "fg": finger})
                    m += 2
        sections.append(sec)
    end_bar = m                              # one bar after the last cell for the ring-out
    return notes, anchors, sections, end_bar, beat


# ---------------------------------------------------------------- audio
def pluck(midi: int, n: int) -> np.ndarray:
    """A clean electric-guitar-ish pluck: decaying harmonics plus a little pick noise."""
    f0 = 440.0 * 2 ** ((midi - 69) / 12)
    t = np.arange(n) / SR
    y = np.zeros(n)
    tau1 = 0.9 * (196.0 / f0) ** 0.35
    k = 1
    while k <= 40:
        fk = k * f0 * math.sqrt(1 + 1e-4 * k * k)      # slight string stiffness
        if fk > 9000:
            break
        amp = abs(math.sin(math.pi * k * 0.18)) / k ** 1.1  # plucked ~1/5 of the way from the bridge
        tau = tau1 / (1 + 0.35 * (k - 1) ** 1.3)
        y += amp * np.exp(-t / tau) * np.sin(2 * np.pi * fk * t)
        k += 1
    rng = np.random.default_rng(midi)
    m = min(n, int(0.004 * SR))
    y[:m] += np.diff(rng.standard_normal(m + 1)) * 0.04 * np.linspace(1, 0, m)
    y[: int(0.002 * SR)] *= np.linspace(0, 1, int(0.002 * SR))
    return y / np.abs(y).max()


def click(freq: float) -> np.ndarray:
    t = np.arange(int(0.03 * SR)) / SR
    return np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.006)


def render(notes, n_bars: int, beat: float, song_end: float):
    n = int(math.ceil(song_end * SR))
    guitar = np.zeros(n, dtype=np.float32)
    clicks = np.zeros(n, dtype=np.float32)
    eighth = beat / 2
    ring = int(eighth * 1.25 * SR)
    rel = int(0.04 * SR)
    fade = np.concatenate([np.ones(ring), 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, rel))])
    cache = {}
    rng = np.random.default_rng(7)
    for nt in notes:
        midi = OPEN[nt["s"]] + nt["f"]
        if midi not in cache:
            cache[midi] = (pluck(midi, ring + rel) * fade).astype(np.float32)
        w = cache[midi]
        vel = (0.9 if nt["pkd"] == 0 else 0.8) * (1 + 0.05 * rng.standard_normal())
        i = int(round(nt["t"] * SR))
        j = min(n, i + len(w))
        guitar[i:j] += vel * w[: j - i]
    hi, lo = click(1760.0).astype(np.float32), click(1320.0).astype(np.float32)
    for b in range(n_bars * 4):
        i = int(round(b * beat * SR))
        w = hi if b % 4 == 0 else lo
        j = min(n, i + len(w))
        clicks[i:j] += w[: j - i]
    clicks *= 0.35
    full = guitar + clicks
    g = 0.89 / max(np.abs(full).max(), 1e-9)          # same gain on all three, so guitar + click = full
    return guitar * g, clicks * g, full * g


def encode(samples: np.ndarray, path: Path, quality: int = 4):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1",
                    "-i", "pipe:0", "-c:a", "libvorbis", "-q:a", str(quality), str(path)],
                   input=samples.astype("<f4").tobytes(), check=True)


def cover(path: Path, subtitle: str):
    from PIL import Image, ImageDraw, ImageFont
    W = 512
    im = Image.new("RGB", (W, W), (18, 22, 34))
    d = ImageDraw.Draw(im)
    x0, x1, y0 = 56, 456, 70
    gap = 30
    for s in range(6):                                  # strings
        y = y0 + s * gap
        d.line((x0, y, x1, y), fill=(150, 160, 180), width=1 + (s // 2))
    for f in range(6):                                  # frets
        x = x0 + f * 80
        d.line((x, y0 - 8, x, y0 + 5 * gap + 8), fill=(90, 100, 120), width=3)
    colours = [(242, 92, 84), (247, 178, 103), (124, 199, 132), (92, 170, 242)]
    for k in range(4):                                  # one diagonal, fingers 1-4
        cx, cy = x0 + 40 + k * 80, y0 + (5 - k) * gap
        d.ellipse((cx - 13, cy - 13, cx + 13, cy + 13), fill=colours[k])
    try:
        f1 = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", 60)
        f2 = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
    except OSError:
        f1 = f2 = ImageFont.load_default()
    d.text((W / 2, 340), "Diagonals", font=f1, fill=(236, 238, 245), anchor="mm")
    d.text((W / 2, 398), subtitle, font=f2, fill=(180, 188, 205), anchor="mm")
    d.text((W / 2, 432), "daily calibration for both hands", font=f2, fill=(130, 140, 160), anchor="mm")
    im.save(path)


# ---------------------------------------------------------------- plan + pack
def write_plan(path: Path, sections, end_bar: int, name: str, preset: dict, bpm: float):
    flag = "" if name == "full" else f" --preset {name}"
    about = preset["about"]
    lines = [
        f"# {preset['title']} (Matt Wright) - section and part plan",
        "# Generated by songs/diagonals/build.py, which also applies it. Rebuild with",
        f"#   python3 songs/diagonals/build.py out/{flag}",
        "#",
        f"# 4/4 at {bpm:g} bpm. Each section is one variation and starts with a 1-bar click count-in.",
        f"# Each part is one 2-bar cell. {about[0]}",
        *[f"# {line}" for line in about[1:]],
        "",
        "phrase_arrangements: [lead]",
        "",
        "sections:",
    ]
    for s in sections:
        lines.append(f"  - name: {s['name']}")
        lines.append(f"    at: \"{s['bar']}\"")
        lines.append("    parts: [" + ", ".join(f'"{p}"' for p in s["parts"]) + "]")
        lines.append("")
    lines += ["  - name: noguitar", f"    at: \"{end_bar}\"", "    phrase: false", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--preset", default="full", choices=[*PRESETS, "all"])
    ap.add_argument("--bpm", type=float, default=120.0)
    ap.add_argument("--high-fret", type=int, help="override: first position (fret of finger 1)")
    ap.add_argument("--low-fret", type=int, help="override: last position")
    args = ap.parse_args()
    for f in (args.high_fret, args.low_fret):
        if f is not None and not 1 <= f <= 21:
            ap.error("positions must be frets 1-21")

    check_against_pdf()
    names = list(PRESETS) if args.preset == "all" else [args.preset]
    for name in names:
        preset = dict(PRESETS[name])
        override = args.high_fret is not None or args.low_fret is not None
        if override:
            hi = args.high_fret if args.high_fret is not None else preset["bases"][0]
            lo = args.low_fret if args.low_fret is not None else preset["bases"][-1]
            preset["bases"] = list(range(hi, lo - 1, -1)) if hi >= lo else list(range(hi, lo + 1))
        build_pack(name, preset, args.bpm, args.out_dir, override)
    return 0


def build_pack(name: str, preset: dict, bpm: float, out_dir: Path, override: bool):
    work = out_dir / "diagonals-build" / name
    work.mkdir(parents=True, exist_ok=True)

    notes, anchors, sections, end_bar, beat = layout(preset, bpm)
    bar = 4 * beat
    n_bars = end_bar
    song_end = n_bars * bar

    beats = [{"time": round(b * beat, 3), "measure": b // 4 + 1 if b % 4 == 0 else -1}
             for b in range(n_bars * 4)]
    timeline = {"version": 1, "beats": beats,
                "sections": [{"name": "noguitar", "number": 1, "time": round((end_bar - 1) * bar, 3)}],
                "tempos": [{"time": 0.0, "bpm": bpm}],
                "time_signatures": [{"time": 0.0, "ts": [4, 4]}]}

    def note_obj(n):
        o = {"t": n["t"], "s": n["s"], "f": n["f"]}
        o.update(NOTE_DEFAULTS)
        o["pkd"], o["fg"] = n["pkd"], n["fg"]
        return o

    lead = {"name": "Lead", "tuning": [0] * 6, "capo": 0, "notes": [note_obj(n) for n in notes],
            "chords": [], "anchors": anchors, "handshapes": [], "templates": [],
            "tones": {"base": "Clean", "changes": [], "definitions": []},
            "beats": beats, "sections": timeline["sections"]}

    guitar, clicks, full = render(notes, n_bars, beat, song_end)
    encode(guitar, work / "guitar.ogg")
    encode(clicks, work / "click.ogg", quality=2)
    encode(full, work / "full.ogg")
    preview = full[: int(30 * SR)].copy()
    preview[-3 * SR:] *= np.linspace(1, 0, 3 * SR, dtype=np.float32)
    encode(preview, work / "preview.ogg", quality=3)
    cover(work / "cover.png", preset["subtitle"])

    manifest = f"""feedpak_version: 1.16.0
title: {preset['title']}
artist: Matt Wright
duration: {song_end:.3f}
genres: [exercise]
arrangements:
- id: lead
  name: Lead
  file: arrangements/lead.json
  tuning: [0, 0, 0, 0, 0, 0]
  capo: 0
  type: guitar
stems:
- id: full
  file: stems/full.ogg
  name: Guitar + click
  default: false
- id: guitar
  file: stems/guitar.ogg
  name: Guitar
  description: Synthesized clean guitar playing the chart.
  default: true
- id: click
  file: stems/click.ogg
  name: Click
  description: Metronome at {bpm:g} bpm, accent on beat 1, with a 1-bar count-in before every variation.
  default: true
song_timeline: song_timeline.json
preview: preview.ogg
cover: cover.png
"""
    base_pak = work / "Diagonals_nostructure.feedpak"
    dumps = lambda o: json.dumps(o, separators=(",", ":"))  # noqa: E731
    with zipfile.ZipFile(base_pak, "w") as z:
        z.write(work / "cover.png", "cover.png")
        z.writestr("manifest.yaml", manifest, compress_type=zipfile.ZIP_DEFLATED)
        z.write(work / "preview.ogg", "preview.ogg")
        z.writestr("song_timeline.json", dumps(timeline), compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("arrangements/lead.json", dumps(lead), compress_type=zipfile.ZIP_DEFLATED)
        for stem in ("full", "guitar", "click"):
            z.write(work / f"{stem}.ogg", f"stems/{stem}.ogg")

    plan = work / "structure.yaml" if override else HERE / preset["plan"]
    write_plan(plan, sections, end_bar, name, preset, bpm)

    suffix = f"_-_{preset['slug']}" if preset["slug"] else ""
    pak = out_dir / f"Matt_Wright_-_Diagonals_Exercise{suffix}.feedpak"
    subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "feedpak_structure.py"),
                    str(base_pak), str(plan), str(pak)], check=True, stdout=subprocess.DEVNULL)

    cells = sum(len(s["cells"]) for s in sections)
    print(f"[{name}] {len(notes)} notes, {cells} cells in {len(sections)} variations, {len(anchors)} position shifts")
    print(f"length {song_end / 60:.1f} min ({n_bars} bars at {bpm:g} bpm)")
    print(f"plan  {plan}")
    print(f"wrote {pak} ({pak.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    sys.exit(main())
