#!/usr/bin/env python3
"""Does each combined agent beat the agents it was built from?

Usage (from the repo root):
    python stats/run_parent_tests.py
    python stats/run_parent_tests.py --results-dir stats/results --out stats/output

For every child in ``PARENTS`` (``stats/config.py``) and each of its parents,
this runs the same paired comparison as ``run_stat_tests.py`` uses against the
baseline: per seed d = child - parent, paired t-test (primary), Wilcoxon
signed-rank and a bootstrap CI (checks). Holm adjustment is applied across
all child-parent pairs. Only score is tested (``PARENT_METRICS``).

A child "beats its parents" only if it is significantly better than every
one of them.

Inputs are the compact per-seed CSVs from ``stats/run_selfplay.py``; all
agents must share the same seed set. This script only adds a new output file
(``parents_score.csv``) and does not change the baseline tests.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from stats.analysis import (  # noqa: E402
    SeedMismatchError,
    SeedOrderError,
    assert_aligned_seeds,
    attach_holm,
    paired_row,
)
from stats.config import (  # noqa: E402
    ALPHA,
    BOOTSTRAP_SEED,
    METRIC_HIGHER_IS_BETTER,
    N_BOOTSTRAP,
    PARENT_CSV_COLUMNS,
    PARENT_METRICS,
    PARENTS,
    REPO_ROOT,
)
from stats.loaders import load_results_dir  # noqa: E402

log = logging.getLogger("stats")


def compare_parents(
    tables: dict[str, pd.DataFrame],
    parents: dict[str, list[str]],
    metric: str,
    *,
    n: int | None = None,
    alpha: float = ALPHA,
    n_boot: int = N_BOOTSTRAP,
    boot_seed: int = BOOTSTRAP_SEED,
) -> tuple[list[dict], list[str]]:
    """Holm-adjusted child-vs-parent rows for one metric, plus skip reasons.

    ``n`` restricts every agent to seeds 1..n (default: all seeds on disk).
    A child is skipped entirely if any of its parents is unusable, so
    ``beats_all_parents`` is never decided on a partial set of parents.
    """
    def frame(agent: str) -> pd.DataFrame:
        df = tables[agent].sort_values("seed")
        if n is not None:
            df = df[df["seed"] <= n]
        return df.reset_index(drop=True)

    rows: list[dict] = []
    skipped: list[str] = []
    for child, child_parents in parents.items():
        agents = [child, *child_parents]
        missing = [a for a in agents if a not in tables]
        if missing:
            skipped.append(f"{child}: no results for {', '.join(missing)}")
            continue
        frames = {a: frame(a) for a in agents}
        try:
            for p in child_parents:
                assert_aligned_seeds(
                    list(frames[p]["seed"]), list(frames[child]["seed"]), p
                )
        except (SeedMismatchError, SeedOrderError) as exc:
            skipped.append(f"{child}: {exc}")
            continue
        if any(
            metric not in f.columns or f[metric].isna().any() for f in frames.values()
        ):
            skipped.append(f"{child}: {metric} missing for some games")
            continue

        c = frames[child][metric].to_numpy(dtype=float)
        for p in child_parents:
            pv = frames[p][metric].to_numpy(dtype=float)
            row = paired_row(c, pv, n_boot=n_boot, boot_seed=boot_seed, alpha=alpha)
            row["child"] = child
            row["parent"] = p
            row["mean_child"] = row.pop("mean_score")
            row["mean_parent"] = float(np.mean(pv))
            rows.append(row)

    rows = attach_holm(rows, alpha=alpha) if rows else rows
    higher_is_better = METRIC_HIGHER_IS_BETTER.get(metric, True)
    for row in rows:
        row["child_better"] = bool(
            row["significant"] and (row["mean_diff"] > 0) == higher_is_better
        )
    for child in {r["child"] for r in rows}:
        mine = [r for r in rows if r["child"] == child]
        beats_all = all(r["child_better"] for r in mine)
        for r in mine:
            r["beats_all_parents"] = beats_all
    return rows, skipped


def rows_to_parent_frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for col in PARENT_CSV_COLUMNS:
        if col not in df.columns:
            df[col] = np.nan
    return df[PARENT_CSV_COLUMNS]


def print_table(rows: list[dict], metric: str) -> None:
    if not rows:
        return
    higher = METRIC_HIGHER_IS_BETTER.get(metric, True)
    print(f"\n=== Child vs parents: {metric} (n = {rows[0]['n']} seeds) ===")
    header = (
        f"{'child':<6} {'parent':<7} {'child':>7} {'parent':>7} {'diff':>7}   "
        f"{'95% CI':<17} {'p (raw)':>9} {'p (Holm)':>9}  result"
    )

    def p_fmt(p: float) -> str:
        return "<0.001" if p < 0.001 else f"{p:.3f}"

    print(header)
    print("-" * len(header))
    current = None
    for r in rows:
        if current is not None and r["child"] != current:
            print()
        current = r["child"]
        if r["child_better"]:
            result = "child better"
        elif r["significant"]:
            result = "child WORSE"
        else:
            result = "no significant difference"
        ci = f"[{r['ci_low']:+.3f}, {r['ci_high']:+.3f}]"
        print(
            f"{r['child']:<6} {r['parent']:<7} {r['mean_child']:>7.3f} "
            f"{r['mean_parent']:>7.3f} {r['mean_diff']:>+7.3f}   {ci:<17} "
            f"{p_fmt(r['p_ttest']):>9} {p_fmt(r['p_ttest_holm']):>9}  {result}"
        )
    print()
    for child in dict.fromkeys(r["child"] for r in rows):
        beats = next(r["beats_all_parents"] for r in rows if r["child"] == child)
        print(f"  {child}: {'beats all its parents' if beats else 'does NOT beat all its parents'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results-dir", type=Path, default=REPO_ROOT / "stats" / "results"
    )
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "stats" / "output")
    parser.add_argument(
        "--n", type=int, default=None, help="use seeds 1..n only (default: all on disk)"
    )
    parser.add_argument("--alpha", type=float, default=ALPHA)
    parser.add_argument("--n-boot", type=int, default=N_BOOTSTRAP)
    parser.add_argument("--boot-seed", type=int, default=BOOTSTRAP_SEED)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    tables = load_results_dir(args.results_dir)
    if not tables:
        log.error(
            "no compact CSVs in %s — run stats/run_selfplay.py first", args.results_dir
        )
        return 1

    for metric in PARENT_METRICS:
        rows, skipped = compare_parents(
            tables,
            PARENTS,
            metric,
            n=args.n,
            alpha=args.alpha,
            n_boot=args.n_boot,
            boot_seed=args.boot_seed,
        )
        dest = out_dir / f"parents_{metric}.csv"
        rows_to_parent_frame(rows).to_csv(dest, index=False)
        log.info("wrote %s (%d rows)", dest, len(rows))
        for line in skipped:
            log.warning("skipped (%s): %s", metric, line)
        print_table(rows, metric)
    return 0


if __name__ == "__main__":
    sys.exit(main())
