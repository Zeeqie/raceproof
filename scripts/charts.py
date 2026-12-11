"""Draw the README charts from committed results only.

Inputs (all committed): experiments/e2/fixes_*.csv, experiments/e4/ and
experiments/aws_demo/aws/ (runs.csv, latency.csv.gz). The numbers come from
the same loaders and percentile function as the markdown summaries
(scripts/ablation.py, scripts/e4_summary.py), so a chart and its table
cannot disagree.

Output: SVGs in experiments/charts/, byte-for-byte deterministic (fixed
svg.hashsalt, text kept as text, no date or creator metadata), so CI
regenerates them and fails on any difference.

Usage: python scripts/charts.py [--out-dir experiments/charts]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ablation  # noqa: E402
import e4_summary  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
E2_DIR = ROOT / "experiments" / "e2"
E4_DIR = ROOT / "experiments" / "e4"
AWS_DIR = ROOT / "experiments" / "aws_demo" / "aws"

# Categorical slots 1-3 of a validated palette (CVD-safe as a set; orange and
# aqua sit under 3:1 contrast on white, so every bar carries a value label).
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
TEXT, MUTED, GRID = "#191919", "#666666", "#e5e5e5"

plt.rcParams.update({
    "svg.hashsalt": "raceproof",
    "svg.fonttype": "none",
    # Layout is measured with DejaVu Sans (bundled with matplotlib, so the
    # same on every OS); viewers without it fall back along this stack.
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans", "Helvetica", "Arial"],
    "font.size": 10,
    "text.color": TEXT,
    "axes.labelcolor": TEXT,
    "axes.edgecolor": MUTED,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": False,
    "legend.frameon": False,
})

SVG_METADATA = {"Date": None, "Creator": None, "Format": None, "Type": None}


def _save(fig, path: Path) -> None:
    fig.savefig(path, format="svg", metadata=SVG_METADATA)
    plt.close(fig)


def _label_bars(ax, bars, labels, horizontal: bool = False) -> None:
    for bar, text in zip(bars, labels):
        if horizontal:
            ax.annotate(text, (bar.get_width(), bar.get_y() + bar.get_height() / 2),
                        xytext=(3, 0), textcoords="offset points",
                        va="center", ha="left", fontsize=8, color=TEXT)
        else:
            ax.annotate(text, (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                        xytext=(0, 2), textcoords="offset points",
                        va="bottom", ha="center", fontsize=8, color=TEXT)


# --- E1/E2: simulator ablation --------------------------------------------

def ablation_data() -> list[dict]:
    paths = sorted(str(p) for p in E2_DIR.glob("fixes_*.csv"))
    return sorted((ablation.load(p) for p in paths), key=ablation._sort_key)


def chart_ablation(out: Path) -> None:
    configs = ablation_data()
    n = configs[0]["n"]
    series = (("broke", "broke (any I1/I3)", BLUE),
              ("stuck", "stuck (I4)", ORANGE),
              ("at_end", "broken at end", AQUA))
    h = 0.26
    fig, ax = plt.subplots(figsize=(8, 6.4), layout="constrained")
    ys = list(range(len(configs)))
    for i, (key, name, color) in enumerate(series):
        pos = [y + (i - 1) * h for y in ys]
        vals = [c[key] for c in configs]
        bars = ax.barh(pos, vals, height=h - 0.03, color=color, label=name)
        _label_bars(ax, bars, [str(v) for v in vals], horizontal=True)
    ax.set_yticks(ys, [c["label"] for c in configs])
    ax.invert_yaxis()
    ax.set_xlim(0, n * 1.08)
    ax.set_xlabel(f"runs out of {n} (seeds 0-{n - 1}, same seeds for every config)")
    ax.set_title("Simulator: runs with each failure, per fix set (E1/E2)", loc="left")
    ax.legend(loc="lower right")
    _save(fig, out / "e1_e2_ablation.svg")


# --- E4: buggy vs Fix A on two backends ----------------------------------

def broken_at_end(run_dir: Path) -> dict[str, tuple[int, int]]:
    runs = e4_summary.read_runs(run_dir / "runs.csv")
    out = {}
    for cfg in ("none/after-check", "A/after-check"):
        rows = [r for r in runs if r["config"] == cfg]
        out[cfg] = (sum(r["broken_at_end"] == "1" for r in rows), len(rows))
    return out


def chart_e4(out: Path) -> None:
    panels = (("DynamoDB Local", broken_at_end(E4_DIR)),
              ("AWS DynamoDB (ap-southeast-1)", broken_at_end(AWS_DIR)))
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.8), layout="constrained", sharey=True)
    for ax, (title, data) in zip(axes, panels):
        names, pcts, labels = [], [], []
        for cfg, name in (("none/after-check", "Buggy"), ("A/after-check", "Fix A")):
            k, n = data[cfg]
            names.append(f"{name}\n(n={n})")
            pcts.append(100 * k / n)
            labels.append(f"{k}/{n}")
        bars = ax.bar(names, pcts, width=0.55, color=AQUA)
        _label_bars(ax, bars, labels)
        ax.set_title(title, fontsize=10)
        ax.set_ylim(0, 100)
    axes[0].set_ylabel("runs broken at end (%)")
    fig.suptitle("Threaded runs, slow Enactor after its check: broken at end (E4)",
                 x=0.02, ha="left", fontsize=11)
    _save(fig, out / "e4_broken_at_end.svg")


# --- E5: latency of plain vs conditional write ---------------------------

def write_latency(run_dir: Path) -> dict[str, tuple[float, float]]:
    lat = e4_summary.read_latency(run_dir / "latency.csv.gz")
    out = {}
    for op in ("set_endpoint", "set_endpoint_if_newer"):  # all outcomes
        micros = [float(r["micros"]) for r in lat if r["op"] == op]
        out[op] = (e4_summary.percentile(micros, 50), e4_summary.percentile(micros, 95))
    return out


def chart_e5(out: Path) -> None:
    panels = (("DynamoDB Local", write_latency(E4_DIR)),
              ("AWS DynamoDB (ap-southeast-1)", write_latency(AWS_DIR)))
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.8), layout="constrained")
    w = 0.36
    for ax, (title, data) in zip(axes, panels):
        for i, (op, name, color) in enumerate((
                ("set_endpoint", "plain write (buggy)", BLUE),
                ("set_endpoint_if_newer", "conditional write (Fix A)", ORANGE))):
            vals = [data[op][0] / 1000, data[op][1] / 1000]
            bars = ax.bar([x + (i - 0.5) * w for x in (0, 1)], vals,
                          width=w - 0.03, color=color, label=name)
            _label_bars(ax, bars, [e4_summary.ms(v * 1000) for v in vals])
        ax.set_xticks([0, 1], ["p50", "p95"])
        ax.set_ylabel("ms per call")
        ax.set_ylim(0, max(max(v) for v in data.values()) / 1000 * 1.18)
        ax.set_title(title, fontsize=10)
    axes[0].legend(loc="upper left")
    fig.suptitle("Write latency, plain vs conditional, all outcomes (E5); separate scales",
                 x=0.02, ha="left", fontsize=11)
    _save(fig, out / "e5_write_latency.svg")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", type=Path, default=ROOT / "experiments" / "charts")
    args = ap.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    chart_ablation(args.out_dir)
    chart_e4(args.out_dir)
    chart_e5(args.out_dir)
    for p in sorted(args.out_dir.glob("*.svg")):
        print(f"wrote {p.relative_to(ROOT) if p.is_relative_to(ROOT) else p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
