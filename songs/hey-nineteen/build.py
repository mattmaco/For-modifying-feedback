#!/usr/bin/env python3
"""Build a Hey Nineteen (Steely Dan) .feedpak from a Guitar Pro 3 transcription.

The source is a full-band GP3 file (2002 sequence by John Taylor): two guitars, piano,
harmonica, bass, two pad/horn tracks and drums, at a constant 118 bpm.

Pipeline:
  1. Read the GP3 with PyGuitarPro. Bar numbers in the pack match the GP file
     (bar 1 of the tab = measure 1 of the beat grid); one bar of count-in sits before it.
  2. Turn each fretted track into feedpak notes / chords / templates / anchors / handshapes:
     ties extend the previous note, Guitar Pro "hammer" marks become ho/po on the next note,
     shift slides become sl to the next fret, grace notes become a short note just before
     the beat, bends keep their curve (bn / bt / bnv), dead notes are string mutes.
  3. Drums become a song-level drum_tab.json.
  4. Render the whole arrangement with FluidSynth (FluidR3 GM) so the audio matches the
     chart exactly, plus per-instrument stems (guitar / bass / drums / keys & horns) so the
     guitar can be muted for play-along. A side-stick count-in plays in the lead-in bar.
  5. Write manifest, song_timeline, arrangements, drum tab, stems, preview and cover.
     Sections and parts are added afterwards with tools/feedpak_structure.py and
     songs/hey-nineteen/structure.yaml.

Usage:
    python3 songs/hey-nineteen/build.py HEY_NINETEEN.gp3 OUT_DIR
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import guitarpro as gp
import mido

SF2 = "/usr/share/sounds/sf2/FluidR3_GM.sf2"
TPQ = 960                     # Guitar Pro ticks per quarter note
COUNT_IN_BEATS = 4            # one 4/4 bar of side-stick before bar 1
GRACE_TICKS = TPQ // 8        # grace notes sound a 32nd before the beat
SUS_MIN = 0.37                # seconds; shorter notes get no sustain tail (~ a dotted 8th)
TAIL = 3.0                    # seconds of ring-out after the last bar
FADE_BARS = 4                 # the record fades out; fade the last bars of audio

# GP track number -> (arrangement id, display name, type). Others are audio only.
CHARTS = {2: ("lead", "Guitar", "guitar"),
          1: ("guitar2", "Guitar 2 (fills)", "guitar"),
          5: ("bass", "Bass", "bass")}
STEMS = {"guitar": ("Guitars", [1, 2]),
         "bass": ("Bass", [5]),
         "drums": ("Drums", [8]),
         "other": ("Keys and horns", [3, 4, 6, 7])}
# Mix trims in dB per GP track, on top of the file's own channel volumes. FluidR3's jazz and
# overdriven guitars swamp the rest of the band; the bass needs a lift to be learnable.
MIX_DB = {1: -4.0, 2: -4.0, 5: 6.0}

NOTE_DEFAULTS = {"sus": 0.0, "sl": -1, "slu": -1, "bn": 0.0, "ho": False, "po": False, "hm": False,
                 "hp": False, "pm": False, "mt": False, "tr": False, "ac": False, "tp": False,
                 "ln": False, "vb": False, "fhm": False, "plk": False, "slp": False, "rh": -1,
                 "pkd": -1, "ig": False}

# GM drum note -> feedpak drum piece id (spec §7.5)
DRUM_MAP = {35: "kick", 36: "kick", 38: "snare", 40: "snare", 37: "snare_xstick", 39: "snare",
            50: "tom_hi", 48: "tom_hi", 47: "tom_mid", 45: "tom_mid", 43: "tom_low", 41: "tom_floor",
            42: "hh_closed", 46: "hh_open", 44: "hh_pedal", 49: "crash_l", 57: "crash_r",
            55: "splash", 52: "china", 51: "ride", 59: "ride", 53: "ride_bell"}
DRUM_NAMES = {"kick": "Kick", "snare": "Snare", "snare_xstick": "Side stick", "tom_hi": "High tom",
              "tom_mid": "Mid tom", "tom_low": "Low tom", "tom_floor": "Floor tom",
              "hh_closed": "Hi-hat (closed)", "hh_open": "Hi-hat (open)", "hh_pedal": "Hi-hat (pedal)",
              "crash_l": "Crash", "crash_r": "Crash 2", "splash": "Splash", "china": "China",
              "ride": "Ride", "ride_bell": "Ride bell"}


# ---------------------------------------------------------------- timing
class Clock:
    def __init__(self, song: gp.Song):
        self.spq = 60.0 / song.tempo
        self.first = song.measureHeaders[0].start          # GP's bar 1 starts at tick 960
        self.offset = COUNT_IN_BEATS * self.spq

    def t(self, tick: float) -> float:
        return round(self.offset + (tick - self.first) / TPQ * self.spq, 3)

    def secs(self, ticks: float) -> float:
        return ticks / TPQ * self.spq

    def midi_tick(self, tick: int) -> int:
        return tick - self.first + COUNT_IN_BEATS * TPQ


def check_constant_tempo(song: gp.Song):
    for t in song.tracks:
        for m in t.measures:
            for v in m.voices:
                for b in v.beats:
                    mtc = b.effect.mixTableChange
                    if mtc and mtc.tempo and mtc.tempo.value != song.tempo:
                        sys.exit(f"tempo change in bar {m.number}: this builder assumes one tempo")


# ---------------------------------------------------------------- 1. read a track
def read_track(track: gp.Track) -> list[dict]:
    """Flatten a track to per-string note events (in GP ticks), ties merged, graces added."""
    ns = len(track.strings)
    tuning = {st.number: st.value for st in track.strings}
    evs, last = [], {}
    for m in track.measures:
        for v in m.voices:
            for b in v.beats:
                slap = b.effect.slapEffect.value if b.effect.slapEffect else 0
                for n in b.notes:
                    s = ns - n.string
                    if n.type == gp.NoteType.tie and s in last:
                        p = last[s]
                        p["dur"] = b.start + b.duration.time - p["tick"]
                        continue
                    e = n.effect
                    ev = {"tick": b.start, "dur": b.duration.time, "s": s, "f": n.value,
                          "pitch": tuning[n.string] + n.value + track.offset, "vel": n.velocity,
                          "dead": n.type == gp.NoteType.dead, "hammer": e.hammer,
                          "slides": [x.name for x in e.slides], "bend": e.bend, "vb": e.vibrato,
                          "pm": e.palmMute, "hm": bool(e.harmonic), "ring": e.letRing,
                          "tr": bool(e.tremoloPicking), "slp": slap == 2, "plk": slap == 3,
                          "tp": slap == 1, "beat_dur": b.duration.time}
                    g = e.grace
                    if g and not g.isOnBeat:
                        ge = dict(ev, tick=b.start - GRACE_TICKS, dur=GRACE_TICKS, f=g.fret,
                                  pitch=tuning[n.string] + g.fret + track.offset, vel=g.velocity,
                                  dead=g.isDead, hammer=False, slides=[], bend=None, vb=False,
                                  ring=False, tr=False, grace=True, beat_dur=GRACE_TICKS)
                        tr = g.transition.name
                        if tr == "slide" and g.fret != n.value:
                            ge["sl_to"] = n.value
                        elif tr == "hammer" and g.fret != n.value:
                            ev["legato"] = "ho" if n.value > g.fret else "po"
                        evs.append(ge)
                    evs.append(ev)
                    last[s] = ev
    evs.sort(key=lambda x: (x["tick"], x["s"]))
    return evs


def link_strings(evs: list[dict]):
    """Hammer/pull and slide targets, and cap each note at the next note on its string."""
    by_s: dict[int, list[dict]] = {}
    for e in evs:
        by_s.setdefault(e["s"], []).append(e)
    for seq in by_s.values():
        for a, b in zip(seq, seq[1:] + [None]):
            if b is None:
                continue
            gap = b["tick"] - (a["tick"] + a["dur"])
            close = gap <= TPQ // 2
            if a["hammer"] and close and a["f"] != b["f"] and not a["dead"] and not b["dead"]:
                b.setdefault("legato", "ho" if b["f"] > a["f"] else "po")
            if any(x in ("shiftSlideTo", "legatoSlideTo") for x in a["slides"]):
                if close and b["f"] != a["f"] and b["f"] > 0:
                    a["sl_to"] = b["f"]
                    a["dur"] = b["tick"] - a["tick"]          # the slide lasts until the target
            a["dur"] = min(a["dur"], b["tick"] - a["tick"])
            if a.get("ring"):
                a["ring_until"] = b["tick"]
        for a in seq:
            if any(x == "outDownwards" for x in a["slides"]):
                a["slu_to"] = max(1, a["f"] - 5)
            elif any(x == "outUpwards" for x in a["slides"]):
                a["slu_to"] = a["f"] + 5


# ---------------------------------------------------------------- 2. chart
def bend_fields(bend, dur_s: float) -> dict:
    if not bend or not bend.points:
        return {}
    pts = [(p.position / gp.BendEffect.maxPosition * dur_s, p.value / 2.0) for p in bend.points]
    peak = max(v for _, v in pts)
    if peak <= 0:
        return {}
    start, end = pts[0][1], pts[-1][1]
    if start > 0:
        bt = 3 if end < start else 2
    else:
        bt = 4 if end < peak else 0
    return {"bn": peak, "bt": bt, "bnv": [{"t": round(t, 3), "v": v} for t, v in pts]}


def note_obj(e: dict, clock: Clock, with_t: bool) -> dict:
    n = {"t": clock.t(e["tick"])} if with_t else {}
    n.update({"s": e["s"], "f": e["f"]})
    n.update(NOTE_DEFAULTS)
    dur_s = clock.secs(e["dur"])
    if e.get("sl_to") is not None:
        n["sl"] = e["sl_to"]
        n["sus"] = round(max(dur_s, 0.1), 3)
    elif e.get("slu_to") is not None:
        n["slu"] = e["slu_to"]
        n["sus"] = round(max(dur_s, 0.1), 3)
    elif dur_s >= SUS_MIN and not e["dead"]:
        n["sus"] = round(dur_s, 3)
    if e.get("legato") == "ho":
        n["ho"] = True
    elif e.get("legato") == "po":
        n["po"] = True
    for k in ("vb", "pm", "hm", "tr", "slp", "plk", "tp"):
        n[k] = bool(e[k])
    n["mt"] = bool(e["dead"])
    bf = bend_fields(e["bend"], dur_s)
    if bf:
        n.update(bf)
        n["sus"] = round(max(n["sus"], dur_s), 3)
    return n


def chart(evs: list[dict], clock: Clock, ns: int) -> dict:
    groups: dict[int, list[dict]] = {}
    for e in evs:
        groups.setdefault(e["tick"], []).append(e)
    notes, chords, templates, handshapes, tmpl_idx = [], [], [], [], {}
    for tick in sorted(groups):
        g = sorted(groups[tick], key=lambda e: e["s"])
        if len(g) == 1:
            notes.append(note_obj(g[0], clock, True))
            continue
        frets = [-1] * ns
        for e in g:
            frets[e["s"]] = e["f"]
        key = tuple(frets)
        if key not in tmpl_idx:
            tmpl_idx[key] = len(templates)
            templates.append({"name": "", "displayName": "", "arp": False,
                              "fingers": [-1] * ns, "frets": list(frets)})
        cid = tmpl_idx[key]
        t = clock.t(tick)
        chords.append({"t": t, "id": cid, "hd": False,
                       "notes": [note_obj(e, clock, False) for e in g]})
        end = t + clock.secs(max(max(e["dur"] for e in g), g[0]["beat_dur"]))
        if all(e["dead"] for e in g):
            continue
        if handshapes and handshapes[-1]["chord_id"] == cid and handshapes[-1]["end_time"] >= t - 0.02:
            handshapes[-1]["end_time"] = round(end, 3)       # same shape restruck: one long hold
        else:
            handshapes.append({"chord_id": cid, "start_time": t, "end_time": round(end, 3), "arp": False})
    starts = sorted(c["t"] for c in chords)
    for h in handshapes:                       # a held shape ends when the next chord starts
        nxt = next((t for t in starts if t > h["start_time"] + 1e-6), None)
        if nxt is not None:
            h["end_time"] = min(h["end_time"], nxt)
    # anchors: keep the hand where it is until a note falls outside the box
    anchors, cur = [], None
    for tick in sorted(groups):
        fr = [e["f"] for e in groups[tick] if e["f"] > 0 and not e["dead"]]
        if e_sl := [e["sl_to"] for e in groups[tick] if e.get("sl_to")]:
            fr += e_sl
        if not fr:
            continue
        lo, hi = min(fr), max(fr)
        if cur and lo >= cur["fret"] and hi <= cur["fret"] + cur["width"] - 1:
            continue
        cur = {"time": clock.t(tick), "fret": lo, "width": max(4, hi - lo + 1)}
        anchors.append(cur)
    return {"notes": notes, "chords": chords, "anchors": anchors,
            "handshapes": handshapes, "templates": templates}


def drum_tab(track: gp.Track, clock: Clock) -> dict:
    hits, used = [], []
    for m in track.measures:
        for v in m.voices:
            for b in v.beats:
                for n in b.notes:
                    p = DRUM_MAP.get(n.value)
                    if p is None:
                        continue
                    if p not in used:
                        used.append(p)
                    hits.append({"t": clock.t(b.start), "p": p, "v": max(1, min(127, n.velocity))})
    hits.sort(key=lambda h: (h["t"], h["p"]))
    order = list(DRUM_NAMES)
    kit = [{"id": p, "name": DRUM_NAMES[p]} for p in sorted(used, key=order.index)]
    return {"version": 1, "name": "Drums", "kit": kit, "hits": hits}


# ---------------------------------------------------------------- 3. audio
def track_midi_events(track: gp.Track, clock: Clock) -> list[tuple]:
    """(midi_tick, order, mido.Message) for one GP track."""
    ch = track.channel.channel
    out = []
    if track.isPercussionTrack:
        for m in track.measures:
            for v in m.voices:
                for b in v.beats:
                    for n in b.notes:
                        tk = clock.midi_tick(b.start)
                        out.append((tk, 1, mido.Message("note_on", channel=9, note=n.value,
                                                        velocity=max(1, min(127, n.velocity)))))
                        out.append((tk + TPQ // 4, 0, mido.Message("note_off", channel=9, note=n.value)))
        return out
    evs = read_track(track)
    link_strings(evs)
    for e in evs:
        tk = clock.midi_tick(e["tick"])
        dur = e["dur"]
        if e.get("ring_until"):
            dur = max(dur, min(e["ring_until"] - e["tick"], 2 * TPQ))
        if e["dead"]:
            dur = min(dur, TPQ // 8)
        vel = e["vel"] - (16 if e.get("legato") else 0) - (30 if e["dead"] else 0)
        if e.get("grace"):
            vel -= 10
        vel = max(1, min(127, vel))
        end = tk + max(30, dur - 10)
        out.append((tk, 1, mido.Message("note_on", channel=ch, note=e["pitch"], velocity=vel)))
        out.append((end, 0, mido.Message("note_off", channel=ch, note=e["pitch"])))
        if e["bend"] and e["bend"].points:
            for p in e["bend"].points:
                at = tk + int(p.position / gp.BendEffect.maxPosition * dur)
                val = int(min(8191, p.value / 2.0 / 2.0 * 8191))   # default wheel range = 2 semitones
                out.append((at, 2, mido.Message("pitchwheel", channel=ch, pitch=val)))
            out.append((end + 1, 2, mido.Message("pitchwheel", channel=ch, pitch=0)))
    return out


def write_midi(song: gp.Song, clock: Clock, track_nums: list[int], path: Path, click: bool):
    mid = mido.MidiFile(ticks_per_beat=TPQ)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    tr.append(mido.MetaMessage("set_tempo", tempo=int(round(60e6 / song.tempo))))
    msgs = []
    for t in song.tracks:
        if t.number not in track_nums:
            continue
        c = t.channel
        ch = 9 if t.isPercussionTrack else c.channel
        if not t.isPercussionTrack:
            msgs.append((0, 0, mido.Message("program_change", channel=ch, program=c.instrument)))
        vol = round(min(127, c.volume) * 10 ** (MIX_DB.get(t.number, 0.0) / 40))   # CC7 ~ 40 log10
        for cc, val in ((7, vol), (10, c.balance), (91, c.reverb), (93, c.chorus)):
            msgs.append((0, 0, mido.Message("control_change", channel=ch, control=cc,
                                             value=max(0, min(127, val)))))
        msgs += track_midi_events(t, clock)
    if click:
        for k in range(COUNT_IN_BEATS):
            msgs.append((k * TPQ, 1, mido.Message("note_on", channel=9, note=37, velocity=100 if k == 0 else 80)))
            msgs.append((k * TPQ + TPQ // 4, 0, mido.Message("note_off", channel=9, note=37)))
    msgs.sort(key=lambda x: (x[0], x[1]))
    now = 0
    for tick, _, msg in msgs:
        msg.time = max(0, tick - now)
        now = max(now, tick)
        tr.append(msg)
    mid.save(path)


def render_wav(mid: Path, wav: Path):
    subprocess.run(["fluidsynth", "-ni", "-g", "0.5", "-r", "44100", "-F", str(wav), SF2, str(mid)],
                   check=True, capture_output=True)


def peak_db(wav: Path) -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    return float(re.search(r"max_volume: (-?[\d.]+) dB", r.stderr).group(1))


def encode(wav: Path, ogg: Path, gain_db: float, song_end: float, fade_start: float):
    af = f"apad,volume={gain_db:.2f}dB,afade=t=out:st={fade_start:.3f}:d={song_end - fade_start:.3f}"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-t", f"{song_end:.3f}",
                    "-af", af, "-ar", "44100", "-c:a", "libvorbis", "-q:a", "6", str(ogg)], check=True)


def cover(path: Path):
    from PIL import Image, ImageDraw, ImageFont
    W = 512
    im = Image.new("RGB", (W, W), (28, 22, 18))
    d = ImageDraw.Draw(im)
    for i in range(0, W, 8):                       # warm late-night stripes
        c = (60 + i // 12, 34 + i // 20, 24)
        d.rectangle((0, i, W, i + 4), fill=c)
    d.ellipse((136, 70, 376, 310), fill=(232, 176, 74))
    d.ellipse((160, 94, 352, 286), fill=(28, 22, 18))
    try:
        f1 = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 66)
        f2 = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 90)
        f3 = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 30)
    except OSError:
        f1 = f2 = f3 = ImageFont.load_default()
    d.text((W / 2, 190), "19", font=f2, fill=(232, 176, 74), anchor="mm")
    d.text((W / 2, 380), "Hey Nineteen", font=f1, fill=(244, 236, 220), anchor="mm")
    d.text((W / 2, 440), "Steely Dan", font=f3, fill=(214, 200, 176), anchor="mm")
    im.save(path)


# ---------------------------------------------------------------- 4. pack
def main():
    src, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    work = out_dir / "hey-nineteen-build"
    work.mkdir(parents=True, exist_ok=True)

    song = gp.parse(str(src))
    check_constant_tempo(song)
    clock = Clock(song)
    H = song.measureHeaders

    # beat grid: one beat per quarter note, measure numbers = GP bar numbers
    beats, ts = [], []
    for h in H:
        num = h.timeSignature.numerator
        assert h.timeSignature.denominator.value == 4
        t0 = clock.t(h.start)
        if not ts or ts[-1]["ts"][0] != num:
            ts.append({"time": t0, "ts": [num, 4]})
        for k in range(num):
            beats.append({"time": clock.t(h.start + k * TPQ), "measure": h.number if k == 0 else -1})
    last_bar_end = clock.t(H[-1].start + H[-1].length)
    song_end = round(last_bar_end + TAIL, 3)
    fade_start = clock.t(H[-FADE_BARS].start)

    timeline = {"version": 1, "beats": beats,
                "sections": [{"name": "intro", "number": 1, "time": beats[0]["time"]}],
                "tempos": [{"time": 0.0, "bpm": float(song.tempo)}],
                "time_signatures": ts}

    arrangements = {}
    by_num = {t.number: t for t in song.tracks}
    for num, (aid, name, kind) in CHARTS.items():
        t = by_num[num]
        ns = len(t.strings)
        evs = read_track(t)
        link_strings(evs)
        body = chart(evs, clock, ns)
        A = {"name": name, "tuning": [0] * ns, "capo": t.offset}
        A.update(body)
        A["tones"] = {"base": "Clean" if kind == "guitar" else "Bass", "changes": [], "definitions": []}
        if aid == "lead":                       # older readers take beats/sections from the first chart
            A["beats"] = beats
            A["sections"] = timeline["sections"]
        arrangements[aid] = (name, kind, ns, t.offset, A)
        print(f"{name:18} {len(body['notes']):4} notes {len(body['chords']):4} chords "
              f"{len(body['templates']):3} shapes {len(body['anchors']):3} anchors "
              f"{len(body['handshapes']):3} handshapes")

    drums = drum_tab(by_num[8], clock)
    print(f"Drums              {len(drums['hits'])} hits, kit: {', '.join(k['id'] for k in drums['kit'])}")

    # audio: full mix + stems, all with the same gain so they sum back to the full mix
    renders = {"full": [t.number for t in song.tracks]}
    renders.update({sid: nums for sid, (_, nums) in STEMS.items()})
    wavs = {}
    for sid, nums in renders.items():
        mid = work / f"{sid}.mid"
        write_midi(song, clock, nums, mid, click=sid in ("full", "drums"))
        wavs[sid] = work / f"{sid}.wav"
        render_wav(mid, wavs[sid])
    gain = -1.0 - peak_db(wavs["full"])
    (work / "stems").mkdir(exist_ok=True)
    for sid, wav in wavs.items():
        encode(wav, work / "stems" / f"{sid}.ogg", gain, song_end, fade_start)
        wav.unlink()
    prev = work / "preview.ogg"
    p0 = clock.t(H[24].start) - 0.3                 # chorus 1 (bar 25)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{p0:.3f}", "-t", "30",
                    "-i", str(work / "stems" / "full.ogg"),
                    "-af", "afade=t=in:d=0.5,afade=t=out:st=27:d=3", "-c:a", "libvorbis", "-q:a", "4",
                    str(prev)], check=True)
    cover(work / "cover.png")

    arr_yaml = ""
    for aid, (name, kind, ns, capo, _) in arrangements.items():
        arr_yaml += (f"- id: {aid}\n  name: {name}\n  file: arrangements/{aid}.json\n"
                     f"  tuning: [{', '.join(['0'] * ns)}]\n  capo: {capo}\n  type: {kind}\n")
    stem_yaml = ("- id: full\n  file: stems/full.ogg\n  name: Full mix\n"
                 "  description: Synthesized from the Guitar Pro file, with a 4-beat side-stick count-in.\n"
                 "  default: false\n")
    for sid, (sname, _) in STEMS.items():
        stem_yaml += f"- id: {sid}\n  file: stems/{sid}.ogg\n  name: {sname}\n  default: true\n"
    manifest = f"""feedpak_version: 1.16.0
title: Hey Nineteen
artist: Steely Dan
album: Gaucho
year: 1980
genres: [Jazz rock]
language: en
authors:
- name: John Taylor
  role: transcriber
duration: {song_end:.3f}
arrangements:
{arr_yaml}stems:
{stem_yaml}song_timeline: song_timeline.json
drum_tab: drum_tab.json
preview: preview.ogg
cover: cover.png
"""
    pak = out_dir / "Steely_Dan_-_Hey_Nineteen_nostructure.feedpak"
    dumps = lambda o: json.dumps(o, separators=(",", ":"))  # noqa: E731
    D = zipfile.ZIP_DEFLATED
    with zipfile.ZipFile(pak, "w") as z:
        z.writestr("manifest.yaml", manifest, compress_type=D)
        z.writestr("song_timeline.json", dumps(timeline), compress_type=D)
        for aid, (*_, A) in arrangements.items():
            z.writestr(f"arrangements/{aid}.json", dumps(A), compress_type=D)
        z.writestr("drum_tab.json", dumps(drums), compress_type=D)
        z.write(work / "cover.png", "cover.png")
        z.write(prev, "preview.ogg")
        for sid in renders:
            z.write(work / "stems" / f"{sid}.ogg", f"stems/{sid}.ogg")
    print(f"length {song_end:.1f}s, {len(H)} bars + count-in, tempo {song.tempo}")
    print(f"wrote {pak}")


if __name__ == "__main__":
    main()
