"""Exact binomial bounds used by adaptive C002 (D4)."""

from __future__ import annotations

import math
from fractions import Fraction

import pytest

from aethens.stats import (
    agree_probability,
    clopper_pearson,
    flake_upper_bound,
    runs_needed,
    upper_bound_zero,
)


def test_runs_needed_per_target() -> None:
    assert [runs_needed(p) for p in (0.5, 0.25, 0.05)] == [6, 11, 59]


def test_runs_needed_is_minimal() -> None:
    for p in (0.5, 0.3, 0.25, 0.1, 0.05, 0.01):
        n = runs_needed(p)
        assert agree_probability(p, n) <= 0.05 < agree_probability(p, n - 1)


def test_flake_upper_bound_matches_definition() -> None:
    for n in (6, 11, 30, 59, 200):
        q = flake_upper_bound(n)
        assert 0 < q < 0.5
        assert math.isclose(agree_probability(q, n), 0.05, rel_tol=1e-9)
    assert flake_upper_bound(5) == 0.5  # 2 * 0.5**5 = 0.0625 > 0.05: cannot rule out 50/50
    assert flake_upper_bound(0) == 0.5
    assert flake_upper_bound(11) < 0.25 <= flake_upper_bound(10)


def test_flake_bound_close_to_textbook_clopper_pearson_and_rule_of_three() -> None:
    for n in (30, 59, 100):
        assert math.isclose(flake_upper_bound(n), upper_bound_zero(n), rel_tol=1e-6)
        assert abs(upper_bound_zero(n) - 3 / n) < 0.15 * 3 / n
    assert upper_bound_zero(0) == 1.0


def test_clopper_pearson_known_values() -> None:
    lo, hi = clopper_pearson(3, 10)
    assert round(lo, 4) == 0.0667 and round(hi, 4) == 0.6525
    assert clopper_pearson(0, 10)[0] == 0.0
    assert round(clopper_pearson(0, 10)[1], 4) == 0.3085
    lo, hi = clopper_pearson(10, 10)
    assert round(lo, 4) == 0.6915 and hi == 1.0


def _exact_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) in integers only: every float is a fraction with a power of two below it."""
    a, b = Fraction(p).as_integer_ratio()
    total = sum(math.comb(n, i) * a**i * (b - a) ** (n - i) for i in range(k + 1))
    return float(Fraction(total, b**n))


@pytest.mark.parametrize(
    ("k", "n"), [(1, 1001), (515, 1030), (103, 1100), (1099, 1100), (60, 3000)]
)
def test_clopper_pearson_works_for_more_than_a_thousand_tasks(k: int, n: int) -> None:
    """From 1030 tasks on, the binomial coefficients overflow a float."""
    lo, hi = clopper_pearson(k, n)
    assert 0 < lo < k / n < hi < 1
    assert math.isclose(_exact_cdf(k - 1, n, lo), 0.975, rel_tol=1e-6)
    assert math.isclose(_exact_cdf(k, n, hi), 0.025, rel_tol=1e-6)


def test_clopper_pearson_at_the_ends_of_a_large_batch() -> None:
    assert clopper_pearson(0, 5000)[0] == 0.0 and clopper_pearson(5000, 5000)[1] == 1.0
    assert math.isclose(clopper_pearson(0, 5000)[1], 1 - 0.025 ** (1 / 5000), rel_tol=1e-9)
    assert math.isclose(clopper_pearson(5000, 5000)[0], 0.025 ** (1 / 5000), rel_tol=1e-9)


def test_the_direct_and_the_logarithmic_sum_agree(monkeypatch: pytest.MonkeyPatch) -> None:
    pairs = [(1, 20), (7, 50), (499, 1000), (10, 990)]
    direct = [clopper_pearson(k, n) for k, n in pairs]
    monkeypatch.setattr("aethens.stats._LARGEST_DIRECT_N", 0)
    for (lo, hi), (k, n) in zip(direct, pairs, strict=True):
        got = clopper_pearson(k, n)
        assert math.isclose(got[0], lo, rel_tol=1e-9) and math.isclose(got[1], hi, rel_tol=1e-9)


def test_bad_arguments() -> None:
    with pytest.raises(ValueError):
        runs_needed(0.0)
    with pytest.raises(ValueError):
        runs_needed(0.75)
    with pytest.raises(ValueError):
        clopper_pearson(5, 3)
