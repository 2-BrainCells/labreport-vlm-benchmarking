import pytest

from labbench.analysis.stats import cluster_bootstrap_ci, holm_correction, mcnemar_exact
from tests.human.helpers import call

pytestmark = pytest.mark.human


def test_mcnemar_all_discordant_one_way():
    a = [True] * 10 + [True] * 5
    b = [False] * 10 + [True] * 5
    bb, cc, p = call(mcnemar_exact, a, b)
    assert (bb, cc) == (10, 0)
    assert p == pytest.approx(2 * 0.5**10)


def test_mcnemar_identical():
    a = [True, False, True]
    assert call(mcnemar_exact, a, a)[2] == 1.0


def test_holm():
    assert call(holm_correction, [0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_holm_caps_at_one():
    assert max(call(holm_correction, [0.6, 0.7])) <= 1.0


def test_bootstrap_constant():
    mean, lo, hi = call(cluster_bootstrap_ci, [1.0] * 20, [f"r{i // 4}" for i in range(20)])
    assert (mean, lo, hi) == (1.0, 1.0, 1.0)


def test_bootstrap_contains_mean_and_is_deterministic():
    vals = [1.0, 0.0] * 30
    clusters = [f"r{i // 6}" for i in range(60)]
    m1 = call(cluster_bootstrap_ci, vals, clusters, seed=42)
    m2 = call(cluster_bootstrap_ci, vals, clusters, seed=42)
    assert m1 == m2
    mean, lo, hi = m1
    assert lo <= mean <= hi and mean == pytest.approx(0.5)
