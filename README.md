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
| `tools/feedpak_structure.py` | apply a YAML plan (sections, parts, chord names, beat grid) to a pack and write a new `.feedpak` |
| `tools/feedpak_beat_track.py` | find the recording's beats and bar lines for a plan's `beat_grid` (needs numpy, scipy, ffmpeg) |
| `songs/*/structure.yaml` | the section and part plan for each song |

Songs:

- **Two Fish and an Elephant**: the reference layout, extracted from the user's `home_fix_v5` pack.
- **Dern Kala**: 11 descriptively named sections (Main Riff, 7th Fret Riff, Double Stop Sixths, ...)
  and 39 parts per chart (lead and bass). See the comments in `songs/dern-kala/structure.yaml`.
- **Maria También**: 10 sections (Main Riff, Low Trill Riff, Descending Melody, B String Solo,
  Bm Chord Stabs) and 37 parts per chart (lead and bass). See `songs/maria-tambien/structure.yaml`.
- **August Twelve**: lead only. 19 sections (Main Melody, Trill Melody, G String Solo, G Bm A Strum,
  Strum And Bend/Run Licks, Double Stop Melody, Slide Riff, Long Slide Riff, Riff Outro) and 58 parts,
  mostly 4 chart bars long because the chart's grid runs at ~170 BPM. See `songs/august-twelve/structure.yaml`.
- **August 10**: lead only. 21 sections (A D G Chord Riff, Main Melody, Rising Melody, Solo,
  Arpeggios, Arpeggios With High A, Answer Lick, Low String Melody) and 46 parts, most sections split
  into a melody half and a chord half. See `songs/august-10/structure.yaml`.
- **Hey Nineteen (Steely Dan)**: the user's own chart, in progress (0:00-0:39). Chord names for all
  shapes (checked against the recording's bass), 4 sections and a beat grid from the recording
  (152 bars at ~120.5 BPM, four 6/4 bars); no parts yet. See `songs/hey-nineteen/structure.yaml`.

- **La Campanella (Liszt, arranged for guitar)**: generated from a piano MIDI by
  `songs/la-campanella/arrange.py` (reduction, fingering with tapping, FluidSynth nylon-guitar
  audio), then sectioned with `songs/la-campanella/structure.yaml`.

`.feedpak` and `.mid` files are git-ignored (song audio / third-party sequencing).
