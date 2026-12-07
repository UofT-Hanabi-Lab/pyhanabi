"""Synthetic tests for the child-vs-parent comparisons. No game engine required."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from stats.run_parent_tests import compare_parents, rows_to_parent_frame


def _base(n: int = 400, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).integers(12, 22, size=n).astype(float)


def _noise(n: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, 1.0, size=n)


def _tables(metric: str = "score", **cols: np.ndarray) -> dict[str, pd.DataFrame]:
    return {
        name: pd.DataFrame({"seed": np.arange(1, len(v) + 1), metric: v, "agent": name})
        for name, v in cols.items()
    }


def test_child_better_than_all_parents():
    s = _base()
    n = len(s)
    tables = _tables(C=s + 2 + _noise(n, 1), A=s + 1 + _noise(n, 2), B=s + _noise(n, 3))
    rows, skipped = compare_parents(tables, {"C": ["A", "B"]}, "score")
    assert skipped == []
    assert [r["parent"] for r in rows] == ["A", "B"]
    assert all(r["child_better"] for r in rows)
    assert all(r["beats_all_parents"] for r in rows)
    assert rows[0]["mean_diff"] == pytest.approx(1.0, abs=0.2)


def test_child_equal_to_one_parent_does_not_beat_all():
    s = _base()
    n = len(s)
    tables = _tables(C=s + 2 + _noise(n, 1), A=s + 2 + _noise(n, 2), B=s + _noise(n, 3))
    rows, _ = compare_parents(tables, {"C": ["A", "B"]}, "score")
    by_parent = {r["parent"]: r for r in rows}
    assert not by_parent["A"]["child_better"]
    assert by_parent["B"]["child_better"]
    assert not any(r["beats_all_parents"] for r in rows)


def test_child_worse_is_not_better():
    s = _base()
    n = len(s)
    tables = _tables(C=s + _noise(n, 1), A=s + 2 + _noise(n, 2), B=s + 2 + _noise(n, 3))
    rows, _ = compare_parents(tables, {"C": ["A", "B"]}, "score")
    assert all(r["significant"] and not r["child_better"] for r in rows)


def test_lower_is_better_metric_flips_direction():
    # fewer lives lost than both parents -> child better
    s = np.random.default_rng(0).integers(0, 3, size=400).astype(float)
    n = len(s)
    tables = _tables(
        "lives_lost",
        C=s - 0.5 + 0.2 * _noise(n, 1),
        A=s + 0.2 * _noise(n, 2),
        B=s + 0.2 * _noise(n, 3),
    )
    rows, _ = compare_parents(tables, {"C": ["A", "B"]}, "lives_lost")
    assert all(r["mean_diff"] < 0 for r in rows)
    assert all(r["child_better"] for r in rows)


def test_holm_across_all_pairs_and_n():
    s = _base()
    n = len(s)
    tables = _tables(
        C=s + 2 + _noise(n, 1), A=s + 1 + _noise(n, 2), B=s + _noise(n, 3),
        D=s + 3 + _noise(n, 4),
    )
    rows, _ = compare_parents(tables, {"C": ["A", "B"], "D": ["C"]}, "score", n=150)
    assert len(rows) == 3
    assert all(r["n"] == 150 for r in rows)
    assert all(r["p_ttest_holm"] >= r["p_ttest"] for r in rows)


def test_missing_parent_skips_whole_child():
    s = _base()
    rows, skipped = compare_parents(_tables(C=s, A=s), {"C": ["A", "B"]}, "score")
    assert rows == []
    assert "B" in skipped[0]


def test_seed_mismatch_skips_child():
    s = _base()
    tables = _tables(C=s, A=s, B=s)
    tables["B"] = tables["B"].iloc[:-1]
    rows, skipped = compare_parents(tables, {"C": ["A", "B"]}, "score")
    assert rows == []
    assert "seed sets differ" in skipped[0]


def test_frame_has_expected_columns():
    s = _base()
    n = len(s)
    tables = _tables(C=s + 1 + _noise(n, 1), A=s + _noise(n, 2), B=s + _noise(n, 3))
    rows, _ = compare_parents(tables, {"C": ["A", "B"]}, "score")
    frame = rows_to_parent_frame(rows)
    assert list(frame["parent"]) == ["A", "B"]
    assert frame["beats_all_parents"].all()
