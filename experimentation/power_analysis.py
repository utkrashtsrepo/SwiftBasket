"""Phase 6: is a 14-day test long enough? Uses HISTORICAL-SYNTHETIC baselines.

Run: python -m experimentation.power_analysis
Writes outputs/experiment/power_analysis.json and power_curve.csv
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from analytics.run_sql import run
from experimentation.stats import detectable_relative_mde, n_per_arm

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs/experiment"
ALPHA, POWER = 0.05, 0.80


def main() -> dict:
    res = run([ROOT / "sql/experiment/00_baseline.sql"], out=OUT, quiet=True)
    base = res["baseline_primary_metric"]
    daily = res["baseline_daily_new_viewers"]
    p = float(base["conversion_rate"].iloc[-1])
    viewers_14d = int(base["viewers"].iloc[-1])
    per_arm_14d = viewers_14d // 2

    # Distinct viewers grow more slowly than days because returning users repeat.
    cum = daily["cumulative_viewers"].astype(float).tolist()
    per_day_late = (cum[-1] - cum[-15]) / 14 if len(cum) >= 15 else cum[-1] / len(cum)

    def viewers_after(days: int) -> int:
        if days <= len(cum):
            return int(cum[days - 1])
        return int(cum[-1] + per_day_late * (days - len(cum)))

    rows = []
    for rel in [0.05, 0.10, 0.15, 0.20, 0.30]:
        n = n_per_arm(p, rel, ALPHA, POWER)
        days = next((d for d in range(1, 400) if viewers_after(d) // 2 >= n), None)
        rows.append({"relative_mde": rel, "absolute_mde_pts": round(p * rel * 100, 2),
                     "users_per_arm": n, "total_users": 2 * n, "days_needed_est": days})
    curve = pd.DataFrame(rows)
    curve.to_csv(OUT / "power_curve.csv", index=False)

    mde_14 = detectable_relative_mde(p, per_arm_14d, ALPHA, POWER)
    result = {
        "data_label": "HISTORICAL-SYNTHETIC baseline",
        "baseline_window": "18-31 Jul 2026",
        "baseline_conversion": round(p, 5),
        "baseline_previous_window": round(float(base["conversion_rate"].iloc[0]), 5),
        "viewers_in_14_days": viewers_14d,
        "users_per_arm_in_14_days": per_arm_14d,
        "alpha": ALPHA, "power": POWER, "test": "two-sided two-proportion z-test",
        "mde_relative_at_14_days": round(mde_14, 4),
        "mde_absolute_pts_at_14_days": round(p * mde_14 * 100, 2),
        "decision_bar_relative_mde": 0.10,
        "users_per_arm_for_decision_bar": n_per_arm(p, 0.10, ALPHA, POWER),
        "days_needed_for_decision_bar": next((d for d in range(1, 400)
                                              if viewers_after(d) // 2 >= n_per_arm(p, 0.10, ALPHA, POWER)), None),
        "power_curve": rows,
    }
    (OUT / "power_analysis.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    main()
