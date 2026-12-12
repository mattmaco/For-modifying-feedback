"""Tests for the Diagonals pack generator: run with
    python3 -I -m pytest songs/diagonals/test_build.py -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402

NAMES = build.STRING_NAMES


def lay(name):
    return build.layout(build.PRESETS[name], 120.0)


def tab(notes):
    return " ".join(f"{NAMES[n['s']]}{n['f']}" for n in notes)


def cells(sections):
    return [c for s in sections for c in s["cells"]]


def test_printed_cells_match_pdf():
    build.check_against_pdf()


def test_full_unchanged():
    notes, anchors, sections, end_bar, beat = lay("full")
    assert len(notes) == 4608
    assert len(cells(sections)) == 288
    assert end_bar == 585
    assert sections[0]["cells"][0][0] == 2


def test_quick_loops():
    notes, _, sections, end_bar, _ = lay("quick-loops")
    assert len(sections) == 8
    assert all(len(s["cells"]) == 4 for s in sections)
    assert all((base, group) == (12, 2) for _, base, group in cells(sections))
    assert len(notes) == 512
    assert end_bar == 8 * 9 + 1


def test_reversed_routine():
    notes, _, sections, _, _ = lay("reversed-routine")
    cs = cells(sections)
    assert cs[0][1:] == (1, 0)
    assert cs[-1][1:] == (12, 2)
    assert len(notes) == 4608


def test_reversed_diagonals_first_cell():
    notes, *_ = lay("reversed-diagonals")
    assert tab(notes[:16]) == ("D15 G14 B13 e12 D15 G13 B14 e12 "
                               "D12 G13 B14 e15 D12 G14 B13 e15")


def test_wide_skips_every_move_skips():
    notes, _, sections, _, _ = lay("wide-skips")
    assert len(sections) == 4
    for i in range(0, len(notes), 4):
        strings = [n["s"] for n in notes[i:i + 4]]
        assert all(abs(b - a) >= 2 for a, b in zip(strings, strings[1:])), strings


def test_parts_one_per_cell():
    for name in build.PRESETS:
        _, _, sections, _, _ = lay(name)
        for s in sections:
            assert len(s["parts"]) == len(s["cells"]) - 1, (name, s["name"])
            assert s["bar"] == s["cells"][0][0] - 1, (name, s["name"])


def test_titles_and_files_unique():
    titles = [p["title"] for p in build.PRESETS.values()]
    slugs = [p["slug"] for p in build.PRESETS.values()]
    plans = [p["plan"] for p in build.PRESETS.values()]
    assert len(set(titles)) == len(titles) == 5
    assert len(set(slugs)) == len(slugs)
    assert len(set(plans)) == len(plans)
