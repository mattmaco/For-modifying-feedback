# Diagonals Exercise: five practice packs (short design)

## Intent

Matt Wright's Diagonals Exercise (PDF; the Guitar Pro file is locked) is already built as one
19.5-minute `.feedpak`. The user wants a set of packs to pick from day to day: the long routine
when there's time, short focused loops when there isn't, plus versions with the changes the
teacher suggested (string skipping, reversing the exercise, reversing the diagonals).

## Goals

Five separate packs, each its own song in the feedBack library:

1. **Full Routine**: the existing pack, unchanged (8 variations, three string sets, frets 12 down to 1).
2. **Quick Loops**: each of the 8 printed variations on the top strings (D-G-B-e) at frets 12-15,
   its cell played 4 times in a row, then the next variation. About 2.5 min.
3. **Reversed Routine**: the full routine climbing instead of descending: start at frets 1-4 on
   the low strings (E-A-D-G), then A-D-G-B, then D-G-B-e, then up a fret, ending at frets 12-15.
   19.5 min.
4. **Reversed Diagonals**: every cell starts on the opposite slope (the printed bar 2 first, then
   bar 1). Frets 12-15, all three string sets, each cell twice. About 3.5 min.
5. **Wide String Skips**: new string orders where every move skips at least one string
   (group strings 1-3-0-2 up and 2-0-3-1 down, e.g. A-G-E-D on the low set), each with a downstroke
   start and an upstroke start (4 variations). Frets 12-15, all three string sets, each cell twice.
   About 2 min.

All packs keep the current layout: one section per variation starting with a 1-bar click count-in,
one loopable part per 2-bar cell, guitar + click + full stems, 120 bpm, finger and pick-direction marks.

## Non-goals

- No tempo ladders or new rhythms (not asked).
- No Virtuoso integration (no documented way to load custom notes).

## Approaches

- **One generator with named presets (chosen).** `songs/diagonals/build.py` gains a preset option;
  every pack shares the same note, audio and pack code, and the existing PDF check keeps guarding
  the printed patterns. Cheapest and keeps the packs consistent.
- One pack holding all five as sections: rejected, the user asked for separate packs, and a single
  45-minute pack is unwieldy.
- A separate script per pack: rejected, duplicates the audio/pack code five times.

## Left to the builder

- Section names follow the repo rules (plain words, no trailing digits); prefixes keep variations
  in order.
- Each preset writes its own plan to `songs/diagonals/plans/<preset>.yaml`; the Full Routine plan
  stays identical to the committed `songs/diagonals/structure.yaml` behaviour.
