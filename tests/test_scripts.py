import subprocess
import sys
from pathlib import Path

import pytest

from raceproof.sim import main, simulate

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _import(name):
    sys.path.insert(0, str(SCRIPTS))
    try:
        return __import__(name)
    finally:
        sys.path.pop(0)


# --- check_regeneration ---

BASE = {"seed": "0", "broke": "1", "stuck": "1", "violated": "I1|I3|I4",
        "first_I1": "5", "first_I2": "", "first_I3": "5", "first_I4": "40",
        "steps": "600"}


def test_regeneration_allows_stuck_and_first_i4_to_change():
    check_regeneration = _import("check_regeneration")
    new = dict(BASE, stuck="0", first_I4="", violated="I1|I3")
    r = check_regeneration.compare({"0": BASE}, {"0": new})
    assert r["mismatches"] == []
    assert (r["stuck_before"], r["stuck_after"], r["down"], r["up"]) == (1, 0, 1, 0)


def test_regeneration_flags_any_other_change():
    check_regeneration = _import("check_regeneration")
    new = dict(BASE, first_I1="6", violated="I1|I2|I3")
    r = check_regeneration.compare({"0": BASE}, {"0": new})
    assert sorted(r["mismatches"]) == [
        "seed 0 first_I1: committed='5' regenerated='6'",
        "seed 0 violated: committed='I1|I3' regenerated='I1|I2|I3'",
    ]


def test_regeneration_reports_different_seed_sets():
    check_regeneration = _import("check_regeneration")
    r = check_regeneration.compare({"0": BASE}, {"1": dict(BASE, seed="1")})
    assert r["seed_sets_differ"]


# --- ablation ---


def _csv(tmp_path, name, *args):
    path = tmp_path / name
    main(["--seeds", "10", "--steps", "200", "--out", str(path), *args])
    return path


def test_ablation_counts_match_simulate(tmp_path):
    paths = [
        _csv(tmp_path, "none.csv"),
        _csv(tmp_path, "b1.csv", "--fixes", "B", "--keep-newest", "1"),
        _csv(tmp_path, "a.csv", "--fixes", "A"),
    ]
    out = subprocess.run(
        [sys.executable, str(SCRIPTS / "ablation.py"), *map(str, paths)],
        check=True, capture_output=True, text=True,
    ).stdout
    buggy = [simulate(s, steps=200) for s in range(10)]
    b1 = [simulate(s, steps=200, fixes=frozenset("B"), keep_newest=1) for s in range(10)]
    assert (f"| none (buggy) | {sum(r.broke for r in buggy)}/10 | "
            f"{sum(r.stuck for r in buggy)}/10 |") in out
    assert (f"| B (keep_newest=1) | {sum(r.broke for r in b1)}/10 | "
            f"{sum(r.stuck for r in b1)}/10 |") in out
    # rows ordered: none, A, B (keep_newest=1)
    order = [line.split("|")[1].strip() for line in out.splitlines()
             if line.startswith("| ") and "/10" in line]
    assert order == ["none (buggy)", "A", "B (keep_newest=1)"]


def test_ablation_rejects_mismatched_settings(tmp_path):
    ablation = _import("ablation")
    a = _csv(tmp_path, "a.csv")
    b = tmp_path / "b.csv"
    main(["--seeds", "10", "--steps", "150", "--out", str(b)])
    with pytest.raises(ValueError):
        ablation.build([str(a), str(b)])


# --- check_readme_numbers ---

def test_readme_numbers_tokens_skip_names_and_link_targets():
    m = _import("check_readme_numbers")
    text = "E4 p50 I1 ap-southeast-1 [x](a/e1_2.svg) 873/1000, 0-999 -0.04 5,483 27.82 ms"
    assert m.tokens(text) == ["873/1000", "0-999", "-0.04", "5483", "27.82"]


def test_readme_numbers_flags_a_number_with_no_source(tmp_path):
    m = _import("check_readme_numbers")
    for rel in m.SOURCES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("| broke | 873/1000 |\n")
    readme = "# x\n## Results\nbroke 873/1000, fixed 874/1000\n## Next\n99\n"
    found, missing = m.check(readme, tmp_path)
    assert found == [("873/1000", m.SOURCES[0])]
    assert missing == ["874/1000"]  # 99 is outside Results: not checked
