"""Statistics. *** HUMAN-OWNED *** (see CLAUDE.md). Spec: docs/SPEC.md §10.

Acceptance tests: tests/human/test_stats.py
Write these from the definitions first; afterwards you may cross-check against
statsmodels.stats.contingency_tables.mcnemar and statsmodels.stats.multitest.multipletests.
"""

from __future__ import annotations

from collections.abc import Sequence


def mcnemar_exact(a_correct: Sequence[bool], b_correct: Sequence[bool]) -> tuple[int, int, float]:
    """Paired comparison of two conditions on the SAME tasks.

    b = # tasks A right and B wrong; c = # tasks A wrong and B right.
    Exact two-sided p-value: binomial test of b vs n=b+c at p=0.5 (p=1.0 if n == 0).
    Returns (b, c, p).
    """
    raise NotImplementedError("HUMAN-OWNED")


def holm_correction(pvalues: Sequence[float]) -> list[float]:
    """Holm–Bonferroni adjusted p-values, returned in the ORIGINAL order, capped at 1.0,
    and monotone non-decreasing in the sorted order."""
    raise NotImplementedError("HUMAN-OWNED")


def cluster_bootstrap_ci(
    values: Sequence[float],
    clusters: Sequence[str],
    n_boot: int = 2000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float, float]:
    """Mean and percentile CI, resampling whole CLUSTERS (records) with replacement,
    because tasks from the same record are not independent. Returns (mean, lo, hi)."""
    raise NotImplementedError("HUMAN-OWNED")
