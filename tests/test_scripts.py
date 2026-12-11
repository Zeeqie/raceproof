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


# --- compare_e1 ---


def test_compare_identical_rows_has_no_mismatches():
    compare_e1 = _import("compare_e1")
    rows = {"0": {"seed": "0", "broke": "1", "stuck": "0", "first_I1": "5",
                  "first_I2": "", "first_I3": "5", "first_I4": "", "steps": "600"}}
    assert compare_e1.compare(rows, rows) == ([], [])


def test_compare_reports_key_and_other_mismatches():
    compare_e1 = _import("compare_e1")
    old = {"0": {"seed": "0", "broke": "1", "stuck": "0", "first_I1": "5",
                 "first_I2": "", "first_I3": "5", "first_I4": "", "steps": "600"}}
    new = {"0": dict(old["0"], stuck="1", steps="500")}
    key, other = compare_e1.compare(old, new)
    assert key == ["seed 0 stuck: committed='0' regenerated='1'"]
    assert other == ["seed 0 steps: committed='600' regenerated='500'"]


def test_compare_reports_different_seed_sets():
    compare_e1 = _import("compare_e1")
    row = {"seed": "0", "broke": "0", "stuck": "0", "first_I1": "",
           "first_I2": "", "first_I3": "", "first_I4": ""}
    key, _ = compare_e1.compare({"0": row}, {"1": dict(row, seed="1")})
    assert key and key[0].startswith("seed sets differ")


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
