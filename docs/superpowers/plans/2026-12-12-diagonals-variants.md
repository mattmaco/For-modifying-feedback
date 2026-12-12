# Diagonals Practice Packs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build five Diagonals `.feedpak` packs (Full Routine, Quick Loops, Reversed Routine, Reversed Diagonals, Wide String Skips) from one generator.

**Architecture:** `songs/diagonals/build.py` gets a `PRESETS` table; `layout()` reads a preset instead of fixed globals. Audio, cover and pack code stay shared. Each preset writes its own plan and pack.

**Tech Stack:** Python 3, numpy, Pillow, pyyaml, ffmpeg (libvorbis), pytest; `tools/feedpak_structure.py` applies plans.

**Spec:** `docs/superpowers/specs/2026-12-12-diagonals-variants-design.md`

## Global Constraints

- 120 bpm default, 4/4, eighth notes; each section starts with a 1-bar click count-in; one part per 2-bar cell.
- Stems: guitar + click + full, mono Vorbis; finger (`fg`) and pick (`pkd`) marks on every note.
- Section names: plain words, `_` separated, no trailing digits.
- The Full Routine pack and `songs/diagonals/structure.yaml` stay unchanged.
- Never emit `"phrases": []`; every note and anchor in exactly one phrase (the structure tool asserts this).
- `.feedpak` files stay out of git.

## Review Focus

- Two packs with the same title would look like duplicates in the library: every preset has a unique title and file name.
- Overriding `--high-fret/--low-fret` on a preset must not overwrite a committed plan: overrides write the plan to the work dir.
- Building one preset must not clobber another's build files: each preset gets its own work dir.
- The printed patterns must stay exactly as the PDF has them after the refactor: the PDF check still runs on every build.
- `--preset all` must build all five in one run.

---

### Task 1: Presets in the generator, with tests

**Files:**
- Modify: `songs/diagonals/build.py`
- Create: `songs/diagonals/test_build.py`

**Interfaces:**
- Produces: `PRESETS: dict[str, dict]` with keys `full`, `quick-loops`, `reversed-routine`, `reversed-diagonals`, `wide-skips`; each value has `title`, `slug` (file-name suffix, `""` for full), `subtitle`, `variations` (list of `(name, order, first_stroke)`), `bases` (fret list in play order), `groups` (lowest string of each set, in play order), `reps` (int), `swap_bars` (bool), `plan` (path relative to `songs/diagonals/`).
- Produces: `cell(order, low_string, base, first_stroke, swap_bars=False) -> list[tuple[int, int, int, int, int]]` (index, string, fret, pick, finger).
- Produces: `layout(preset: dict, bpm: float) -> tuple[notes, anchors, sections, end_bar, beat]` (same shapes as today).
- Preset values from the spec:
  - full: printed 8 variations, bases 12..1, groups [2, 1, 0], reps 1, plan `structure.yaml`, title "Diagonals Exercise".
  - quick-loops: printed 8, bases [12], groups [2], reps 4, plan `plans/quick-loops.yaml`.
  - reversed-routine: printed 8, bases 1..12, groups [0, 1, 2], reps 1.
  - reversed-diagonals: printed 8, bases [12], groups [2, 1, 0], reps 2, swap_bars True.
  - wide-skips: 4 variations `w1_downstroke_up_wide_skips` (order [1,3,0,2], stroke 0), `w2_upstroke_up_wide_skips` ([1,3,0,2], 1), `w3_downstroke_down_wide_skips` ([2,0,3,1], 0), `w4_upstroke_down_wide_skips` ([2,0,3,1], 1); bases [12], groups [2, 1, 0], reps 2.

- [ ] **Step 1: Write the failing tests** in `songs/diagonals/test_build.py`:
  - `test_printed_cells_match_pdf`: `check_against_pdf()` does not raise.
  - `test_full_unchanged`: full layout has 4608 notes, 288 cells, end_bar 585; first cell starts at bar 2.
  - `test_quick_loops`: 8 sections × 4 cells, every cell `(base 12, group 2)`, 512 notes, end_bar 8*9 + 1 = 73.
  - `test_reversed_routine`: first cell `(base 1, group 0)`, last cell `(base 12, group 2)`, 4608 notes.
  - `test_reversed_diagonals_first_cell`: first 16 notes as `"D15 G14 B13 e12 D15 G13 B14 e12 D12 G13 B14 e15 D12 G14 B13 e15"`.
  - `test_wide_skips_every_move_skips`: within each 4-note diagonal, `abs(s[i+1]-s[i]) >= 2`; 4 sections.
  - `test_parts_one_per_cell`: in every preset each section has `len(cells) - 1` parts and its bar is one before its first cell.
- [ ] **Step 2: Run** `python3 -I -m pytest songs/diagonals/test_build.py -q`. Expected: FAIL (`PRESETS` / new `layout` signature missing).
- [ ] **Step 3: Implement** `PRESETS`, `cell(..., swap_bars)`, `layout(preset, bpm)`; CLI `--preset {name|all}` (default `full`), keep `--bpm`, `--high-fret/--low-fret` as overrides of `bases` (keep direction; plan then goes to the work dir). Work dir `OUT/diagonals-build/<preset>/`; pack name `Matt_Wright_-_Diagonals_Exercise{_-_slug}.feedpak`; title, cover subtitle and plan header come from the preset.
- [ ] **Step 4: Run** the tests. Expected: all pass.
- [ ] **Step 5: Commit** build.py and test_build.py.

### Task 2: Build and check all five packs

**Files:**
- Create: `songs/diagonals/plans/{quick-loops,reversed-routine,reversed-diagonals,wide-skips}.yaml` (generated)
- Modify: `README.md`, `songs/diagonals/structure.yaml` (must come out unchanged)

- [ ] **Step 1: Run** `python3 -I songs/diagonals/build.py out/ --preset all`. Expected: five packs written, no errors.
- [ ] **Step 2: Check** `git diff --stat songs/diagonals/structure.yaml` is empty; `tools/feedpak_bars.py` on each pack shows the expected first cells; manifest schema passes; titles are unique; sample pitches match the chart (same check as the first build).
- [ ] **Step 3: Update** README's Diagonals entry to list the five packs and `--preset`.
- [ ] **Step 4: Commit** plans + README, push the branch, send the five packs.
