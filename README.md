# For-modifying-feedback

Tools and notes for editing [feedBack](https://github.com/got-feedBack/feedBack) `.feedpak`
tabs. The main job is adding sections, and the parts inside each section that Section
Practice loops, so a song can be learned riff by riff.

| path | what |
|---|---|
| `docs/feedpak-editing-guide.md` | how sections and parts work in feedBack and the Song Editor, plus conventions |
| `reference/feedpak-spec/` | copy of the official feedpak spec and JSON schemas (CC0 / MIT, upstream commit `52548b7`) |
| `tools/feedpak_bars.py` | print an arrangement bar by bar (notes, chords, section and part markers) |
| `tools/feedpak_extract_structure.py` | dump a pack's sections and parts as an editable YAML plan |
| `tools/feedpak_structure.py` | apply a YAML plan to a pack and write a new `.feedpak` |
| `songs/*/structure.yaml` | the section and part plan for each song |

Songs:

- **Two Fish and an Elephant**: the reference layout, extracted from the user's `home_fix_v5` pack.
- **Dern Kala**: 11 descriptively named sections (Main Riff, 7th Fret Riff, Double Stop Sixths, ...)
  and 39 parts per chart (lead and bass). See the comments in `songs/dern-kala/structure.yaml`.

- **La Campanella (Liszt, arranged for guitar)**: generated from a piano MIDI by
  `songs/la-campanella/arrange.py` (reduction, fingering with tapping, FluidSynth nylon-guitar
  audio), then sectioned with `songs/la-campanella/structure.yaml`.

- **Diagonals Exercise (Matt Wright)**: a finger/picking warm-up, built by `songs/diagonals/build.py`
  from the PDF printout (the Guitar Pro file is locked). Five packs, picked with `--preset`
  (`--preset all` builds them all): `full` (the printed routine, 19.5 min), `quick-loops`
  (each variation's cell 4 times, 2.4 min), `reversed-routine` (climbing from fret 1 to 12),
  `reversed-diagonals` (each cell starts on the other slope) and `wide-skips` (every move skips
  a string). One section per variation, one part per 2-bar cell, guitar and click stems.
  Plans: `songs/diagonals/structure.yaml` (full) and `songs/diagonals/plans/*.yaml`.
  Tests: `python3 -I -m pytest songs/diagonals/test_build.py -q`.

`.feedpak` and `.mid` files are git-ignored (song audio / third-party sequencing).
