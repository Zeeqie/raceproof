import subprocess
import sys
from pathlib import Path

from raceproof.sim import main, simulate

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "summarise.py"


def run_summary(csv_path: Path) -> str:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(csv_path)],
        check=True, capture_output=True, text=True,
    ).stdout


def test_summary_counts_match_simulate(tmp_path):
    out = tmp_path / "runs.csv"
    main(["--seeds", "20", "--steps", "300", "--out", str(out)])
    results = [simulate(s, steps=300) for s in range(20)]
    broke = sum(r.broke for r in results)
    stuck = sum(r.stuck for r in results)

    text = run_summary(out)
    assert f"| broke (any I1 or I3) | {broke}/20 |" in text
    assert f"| stuck (I4) | {stuck}/20 |" in text
    assert "| Seeds | 0-19 (20 runs) |" in text


def test_summary_of_control_reports_zero_breaks(tmp_path):
    out = tmp_path / "control.csv"
    main(["--seeds", "10", "--steps", "200", "--no-cleanup", "--out", str(out)])
    text = run_summary(out)
    assert "| broke (any I1 or I3) | 0/10 | 0.0% |" in text
    assert "| first break, min(I1, I3) (broke runs) | 0 | n/a | n/a |" in text
    assert "| cleanup_keep | none (cleanup off) |" in text


def test_p90_is_nearest_rank():
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from summarise import p90
    finally:
        sys.path.pop(0)
    assert p90(list(range(1, 11))) == 9  # ceil(0.9*10)=9 -> 9th value
    assert p90([5]) == 5
    assert p90(list(range(1, 21))) == 18
