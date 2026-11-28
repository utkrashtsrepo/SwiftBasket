"""Small statistics helpers used by the power analysis and the experiment readout."""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import chisquare, norm


def n_per_arm(p1: float, relative_mde: float, alpha: float = 0.05, power: float = 0.8) -> int:
    """Users per arm for a two-sided two-proportion z-test."""
    p2 = p1 * (1 + relative_mde)
    z_a, z_b = norm.ppf(1 - alpha / 2), norm.ppf(power)
    p_bar = (p1 + p2) / 2
    num = (z_a * math.sqrt(2 * p_bar * (1 - p_bar)) + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p2 - p1) ** 2)


def detectable_relative_mde(p1: float, n: int, alpha: float = 0.05, power: float = 0.8) -> float:
    """Smallest relative lift detectable with n users per arm (found by bisection)."""
    lo, hi = 1e-4, 5.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if n_per_arm(p1, mid, alpha, power) > n:
            lo = mid
        else:
            hi = mid
    return hi


def two_proportion(conv_c: int, n_c: int, conv_t: int, n_t: int, alpha: float = 0.05) -> dict:
    """Absolute and relative lift, 95% CI for the absolute difference (unpooled), and pooled z-test p-value."""
    pc, pt = conv_c / n_c, conv_t / n_t
    diff = pt - pc
    pooled = (conv_c + conv_t) / (n_c + n_t)
    se_pooled = math.sqrt(pooled * (1 - pooled) * (1 / n_c + 1 / n_t))
    z = diff / se_pooled if se_pooled > 0 else 0.0
    p_value = 2 * (1 - norm.cdf(abs(z)))
    se = math.sqrt(pc * (1 - pc) / n_c + pt * (1 - pt) / n_t)
    zc = norm.ppf(1 - alpha / 2)
    rel = diff / pc if pc > 0 else float("nan")
    # Delta-method CI for the relative lift
    se_rel = math.sqrt((pt * (1 - pt) / n_t) / pc**2 + (pt**2 * pc * (1 - pc) / n_c) / pc**4) if pc > 0 else float("nan")
    return {
        "control_rate": pc, "treatment_rate": pt,
        "abs_lift": diff, "abs_ci_low": diff - zc * se, "abs_ci_high": diff + zc * se,
        "rel_lift": rel, "rel_ci_low": rel - zc * se_rel, "rel_ci_high": rel + zc * se_rel,
        "z": z, "p_value": p_value, "significant": p_value < alpha,
    }


def mean_difference(a: np.ndarray, b: np.ndarray, alpha: float = 0.05) -> dict:
    """Welch-style normal CI for difference in means (b - a), used for AOV and orders per user."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    diff = b.mean() - a.mean()
    se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    z = diff / se if se > 0 else 0.0
    zc = norm.ppf(1 - alpha / 2)
    return {"control_mean": a.mean(), "treatment_mean": b.mean(), "diff": diff,
            "ci_low": diff - zc * se, "ci_high": diff + zc * se,
            "rel_diff": diff / a.mean() if a.mean() else float("nan"),
            "p_value": 2 * (1 - norm.cdf(abs(z)))}


def srm_check(n_control: int, n_treatment: int, expected_treatment_share: float = 0.5) -> dict:
    """Sample Ratio Mismatch: chi-square goodness of fit against the planned split."""
    total = n_control + n_treatment
    expected = [total * (1 - expected_treatment_share), total * expected_treatment_share]
    stat, p = chisquare([n_control, n_treatment], expected)
    return {"control": n_control, "treatment": n_treatment, "treatment_share": n_treatment / total,
            "chi2": float(stat), "p_value": float(p), "srm_detected": bool(p < 0.001)}
