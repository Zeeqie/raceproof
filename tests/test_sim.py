import csv
import random

import pytest

from raceproof.sim import main, simulate

# Pinned by running the simulator; if these change, determinism or the
# model changed and the difference must be explained.
OUTAGE_SEED = 8
TRANSIENT_SEED = 1


def test_same_seed_replays_identically():
    assert simulate(42) == simulate(42)  # includes the full trace


def test_different_seeds_give_different_traces():
    assert simulate(1).trace != simulate(2).trace


def test_known_seed_reproduces_full_outage_and_stuck_state():
    r = simulate(OUTAGE_SEED)
    assert r.violated == ("I1", "I2", "I3", "I4")
    assert r.first_step_by_invariant == (
        ("I1", 86), ("I2", 75), ("I3", 86), ("I4", 97),
    )
    assert r.first_violation_step == 75


def test_known_seed_with_transient_break_on_non_first_endpoint():
    # A stale write breaks ep-3 for one step; the next normal write heals it.
    # Only a break on the checked (first) endpoint gets stuck (D3, D5).
    r = simulate(TRANSIENT_SEED)
    assert r.violated == ("I1", "I2", "I3")
    ops = {e.step: (e.actor, e.op) for e in r.trace}
    assert ops[186] == ("B", "delete plan 14")
    assert ops[191] == ("A", "write ep-3=14")
    assert ops[192] == ("C", "write ep-3=20")


def test_global_random_state_is_untouched():
    random.seed(123)
    before = random.getstate()
    simulate(5)
    assert random.getstate() == before


def test_result_does_not_depend_on_global_random_state():
    random.seed(1)
    a = simulate(9)
    random.seed(999)
    b = simulate(9)
    assert a == b


def test_trace_has_one_entry_per_step():
    r = simulate(3, steps=50)
    assert [e.step for e in r.trace] == list(range(50))


def test_unknown_fix_is_rejected():
    with pytest.raises(ValueError):
        simulate(1, fixes=frozenset({"Z"}))


def test_invalid_sizes_are_rejected():
    with pytest.raises(ValueError):
        simulate(1, steps=0)
    with pytest.raises(ValueError):
        simulate(1, endpoints=0)


def test_cli_single_seed_prints_summary_and_tail(capsys):
    assert main(["--seed", str(OUTAGE_SEED), "--tail", "5"]) == 0
    out = capsys.readouterr().out
    assert f"seed={OUTAGE_SEED}" in out
    assert "first violation at step 75: I1@86 I2@75 I3@86 I4@97" in out
    assert "--- last 5 steps ---" in out


def test_cli_batch_writes_one_row_per_seed(tmp_path):
    out = tmp_path / "runs.csv"
    assert main(["--seeds", "3", "--out", str(out), "--steps", "100"]) == 0
    rows = list(csv.DictReader(out.open()))
    assert [r["seed"] for r in rows] == ["0", "1", "2"]
    assert rows[0]["first_violation_step"] == str(
        simulate(0, steps=100).first_violation_step or ""
    )


def test_cli_batch_without_out_is_an_error():
    with pytest.raises(SystemExit):
        main(["--seeds", "3"])


def test_broke_and_stuck_follow_violated():
    r = simulate(OUTAGE_SEED)
    assert (r.broke, r.stuck) == (True, True)
    t = simulate(TRANSIENT_SEED)
    assert (t.broke, t.stuck) == (True, False)


def test_no_cleanup_control_never_breaks():
    # Without cleanup no plan is deleted, so I1/I3/I4 are impossible.
    for seed in range(25):
        r = simulate(seed, cleanup_keep=None)
        assert r.cleanup_keep is None
        assert not r.broke and not r.stuck, seed


def test_cleanup_option_does_not_change_scheduling_draws():
    # Same seed -> same slow Enactor and weight, with or without cleanup.
    a, b = simulate(8), simulate(8, cleanup_keep=None)
    assert (a.slow_enactor, a.slow_weight) == (b.slow_enactor, b.slow_weight)


def test_cli_csv_has_config_and_outcome_columns(tmp_path):
    out = tmp_path / "runs.csv"
    main(["--seeds", "2", "--out", str(out), "--steps", "100", "--no-cleanup"])
    rows = list(csv.DictReader(out.open()))
    assert rows[0]["cleanup_keep"] == ""
    assert rows[0]["endpoints"] == "3" and rows[0]["k"] == "3"
    assert {r["broke"] for r in rows} <= {"0", "1"}
    assert {r["stuck"] for r in rows} <= {"0", "1"}


def test_parse_fixes():
    from raceproof.sim import parse_fixes
    assert parse_fixes("") == frozenset()
    assert parse_fixes("none") == frozenset()
    assert parse_fixes("a, B") == frozenset({"A", "B"})


def test_cli_fixes_flag_and_csv_columns(tmp_path, capsys):
    assert main(["--seed", "8", "--fixes", "A,B,C", "--tail", "0"]) == 0
    out = capsys.readouterr().out
    assert "fixes=A+B+C" in out
    assert "no invariant violated" in out

    path = tmp_path / "runs.csv"
    main(["--seeds", "2", "--steps", "100", "--fixes", "B,A", "--out", str(path)])
    rows = list(csv.DictReader(path.open()))
    assert {r["fixes"] for r in rows} == {"A+B"}
    for col in ("rejected_writes", "skipped_deletes", "self_heals"):
        assert all(r[col].isdigit() for r in rows)


def test_cli_rejects_unknown_fix():
    with pytest.raises(SystemExit):
        main(["--seed", "1", "--fixes", "Z"])


def test_stale_pointer_writes_pinned_for_seed_8():
    # Observed: the observer counts writes that left an endpoint on a
    # deleted plan (B: steps 175 and 179, "ep-2=6" and "ep-3=6").
    counts = {f: simulate(8, fixes=frozenset(f)).stale_pointer_writes for f in ("", "A", "B", "C")}
    assert counts == {"": 3, "A": 0, "B": 2, "C": 6}


def test_keep_newest_option_reaches_result_and_csv(tmp_path):
    assert simulate(1, fixes=frozenset("B"), keep_newest=1).keep_newest == 1
    path = tmp_path / "runs.csv"
    main(["--seeds", "2", "--steps", "100", "--fixes", "B", "--keep-newest", "1", "--out", str(path)])
    assert {r["keep_newest"] for r in csv.DictReader(path.open())} == {"1"}


# --- D10: I4 counted per endpoint (pinned from the regeneration check) ---


def test_overlapping_breaks_no_longer_count_as_stuck():
    # Fix C, seed 105: with the old global counter, I4 fired at step 495
    # (commit ef09794). Per endpoint, no single endpoint stays broken for
    # k=3 passes.
    r = simulate(105, fixes=frozenset("C"))
    assert r.broke and not r.stuck


def test_per_endpoint_counter_delays_i4():
    # Buggy, seed 204: I4 moved from step 120 (global counter) to 177.
    r = simulate(204)
    assert dict(r.first_step_by_invariant)["I4"] == 177


def test_broken_at_end_and_heal_stale_writes_pinned_for_seed_8():
    got = {
        f: (r.broken_at_end, r.heal_stale_writes)
        for f in ("", "B", "C", "BC", "AC")
        for r in [simulate(8, fixes=frozenset(f))]
    }
    assert got == {
        "": (True, 0), "B": (False, 0), "C": (False, 3),
        "BC": (False, 3), "AC": (False, 0),
    }
