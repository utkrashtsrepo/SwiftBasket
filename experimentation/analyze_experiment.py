"""Phase 8: experiment readout with statistics, segments, daily trend and data-quality checks.

Run: python -m experimentation.analyze_experiment
Reads the experiment SQL results for each schema and writes outputs/experiment/<label>/...

Schemas analysed
  sim              SIMULATED-EXPERIMENT, base assumptions          (main readout)
  sim_pessimistic  SIMULATED-EXPERIMENT, effects x 0.25            (sensitivity)
  sim_null         SIMULATED-EXPERIMENT, effects x 0 (A/A test)    (checks for false positives)
  public           APP-GENERATED, from using the local app         (proves tracking works; tiny sample)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from analytics.run_sql import run
from experimentation.stats import mean_difference, srm_check, two_proportion

ROOT = Path(__file__).resolve().parents[1]
SQL = [ROOT / "sql/experiment/01_readout.sql", ROOT / "sql/experiment/02_quality_checks.sql"]
SCHEMAS = {
    "sim": "SIMULATED-EXPERIMENT (base assumptions)",
    "sim_pessimistic": "SIMULATED-EXPERIMENT (pessimistic: effects x 0.25)",
    "sim_null": "SIMULATED-EXPERIMENT (null: no effect, A/A check)",
    "public": "APP-GENERATED (local app usage)",
}


def prop_row(name, kind, c_succ, c_n, t_succ, t_n, direction):
    if min(c_n, t_n) == 0:
        return {"metric": name, "type": kind, "control": None, "treatment": None, "note": "no data"}
    r = two_proportion(int(c_succ), int(c_n), int(t_succ), int(t_n))
    return {"metric": name, "type": kind, "control": r["control_rate"], "treatment": r["treatment_rate"],
            "abs_diff": r["abs_lift"], "ci_low": r["abs_ci_low"], "ci_high": r["abs_ci_high"],
            "rel_diff": r["rel_lift"], "rel_ci_low": r["rel_ci_low"], "rel_ci_high": r["rel_ci_high"],
            "p_value": r["p_value"], "n_control": int(c_n), "n_treatment": int(t_n), "good_direction": direction}


def mean_row(name, kind, a, b, direction):
    if len(a) < 2 or len(b) < 2:
        return {"metric": name, "type": kind, "control": None, "treatment": None, "note": "no data"}
    r = mean_difference(a, b)
    return {"metric": name, "type": kind, "control": r["control_mean"], "treatment": r["treatment_mean"],
            "abs_diff": r["diff"], "ci_low": r["ci_low"], "ci_high": r["ci_high"], "rel_diff": r["rel_diff"],
            "p_value": r["p_value"], "n_control": len(a), "n_treatment": len(b), "good_direction": direction}


def analyse(schema: str) -> dict:
    out = ROOT / "outputs/experiment" / schema
    res = run(SQL, schema=schema, out=out, quiet=True)
    users = res["per_user"]
    if users.empty:
        return {"schema": schema, "label": SCHEMAS[schema], "empty": True}
    for col in ["viewed", "converted_24h", "returned_after_7d", "mature_for_d7", "exposed", "ordered_in_28d_before"]:
        users[col] = users[col].astype(bool)
    c, t = users[users.variant == "control"], users[users.variant == "treatment"]
    orders = res["delivered_orders"]
    oc, ot = orders[orders.variant == "control"], orders[orders.variant == "treatment"]

    rows = []
    # Primary
    rows.append(prop_row("Product-view-to-successful-order conversion (24h)", "primary",
                         c.converted_24h.sum(), c.viewed.sum(), t.converted_24h.sum(), t.viewed.sum(), "up"))
    # North Star (experiment version)
    rows.append(mean_row("Successful orders per active user (North Star, 14-day)", "north_star",
                         c.successful_orders.values, t.successful_orders.values, "up"))
    # Secondary
    rows.append(prop_row("Converted users / all assigned users (ITT check)", "secondary",
                         c.converted_24h.sum(), len(c), t.converted_24h.sum(), len(t), "up"))
    buyers_c, buyers_t = c[c.successful_orders > 0], t[t.successful_orders > 0]
    rows.append(mean_row("Successful orders per buyer", "secondary",
                         buyers_c.successful_orders.values, buyers_t.successful_orders.values, "up"))
    rows.append(prop_row("Repeat buyers (2+ successful orders in window)", "secondary",
                         (buyers_c.successful_orders >= 2).sum(), len(buyers_c),
                         (buyers_t.successful_orders >= 2).sum(), len(buyers_t), "up"))
    mc, mt = c[c.mature_for_d7], t[t.mature_for_d7]
    rows.append(prop_row("Returned 7+ days after assignment (retention)", "secondary",
                         mc.returned_after_7d.sum(), len(mc), mt.returned_after_7d.sum(), len(mt), "up"))
    # Guardrails
    rows.append(prop_row("Cancellation / failed-order rate", "guardrail",
                         c.failed_orders.sum(), c.all_orders.sum(), t.failed_orders.sum(), t.all_orders.sum(), "flat"))
    rows.append(mean_row("Average order value (Rs)", "guardrail", oc.order_value.values, ot.order_value.values, "flat"))
    # Selection checks
    rows.append(prop_row("Product view rate (all assigned)", "check",
                         c.viewed.sum(), len(c), t.viewed.sum(), len(t), "n/a"))
    rows.append(prop_row("Ordered in 28 days BEFORE the test (balance check)", "check",
                         c.ordered_in_28d_before.sum(), len(c), t.ordered_in_28d_before.sum(), len(t), "flat"))
    results = pd.DataFrame(rows)
    results.to_csv(out / "results.csv", index=False)

    # Recommendation engagement (treatment only)
    eng = res["rec_engagement"]
    total = eng[eng.placement.isna()] if "placement" in eng else eng
    home = eng[eng.placement == "home"]
    engagement = {}
    if len(total) and float(total.users_served.iloc[0] or 0) > 0:
        engagement = {
            "home_click_through_rate": float(home.clicks.iloc[0] / home.module_views.iloc[0]) if len(home) and home.module_views.iloc[0] else None,
            "adoption_rate": float(total.users_who_added.iloc[0] / total.users_served.iloc[0]),
            "lists_served": int(total.lists_served.iloc[0]), "lists_failed": int(total.lists_failed.iloc[0]),
            "users_served": int(total.users_served.iloc[0]), "users_who_added": int(total.users_who_added.iloc[0]),
        }

    # Latency guardrail
    lat = res["latency"]
    latency = {f"{r.variant}_{r.endpoint}_p95_ms": float(r.p95_ms) for r in lat.itertuples()}

    # Segments (primary metric among viewers)
    seg_rows = []
    for dim in ["user_type", "order_history", "city", "channel"]:
        for seg, g in users[users.viewed].groupby(dim):
            gc, gt = g[g.variant == "control"], g[g.variant == "treatment"]
            if len(gc) >= 30 and len(gt) >= 30:
                r = two_proportion(int(gc.converted_24h.sum()), len(gc), int(gt.converted_24h.sum()), len(gt))
                seg_rows.append({"dimension": dim, "segment": seg, "viewers_control": len(gc), "viewers_treatment": len(gt),
                                 "control": r["control_rate"], "treatment": r["treatment_rate"],
                                 "abs_diff": r["abs_lift"], "ci_low": r["abs_ci_low"], "ci_high": r["abs_ci_high"],
                                 "rel_diff": r["rel_lift"], "p_value": r["p_value"]})
    segments = pd.DataFrame(seg_rows)
    segments.to_csv(out / "segments.csv", index=False)

    # Daily trend + cumulative
    daily = res["daily"].copy()
    if not daily.empty:
        daily["rate"] = daily.converted / daily.viewers
        daily = daily.sort_values(["variant", "day"])
        daily["cum_viewers"] = daily.groupby("variant").viewers.cumsum()
        daily["cum_converted"] = daily.groupby("variant").converted.cumsum()
        daily["cum_rate"] = daily.cum_converted / daily.cum_viewers
        daily.to_csv(out / "daily.csv", index=False)

    # Quality
    srm_raw = res["qc_sample_ratio"].set_index("variant")["users"]
    srm = srm_check(int(srm_raw.get("control", 0)), int(srm_raw.get("treatment", 0))) if len(srm_raw) == 2 else {}
    dup = res["qc_duplicate_events"]
    quality = {
        "srm": srm,
        "duplicate_event_rows": int(dup.extra_rows.sum()) if len(dup) else 0,
        "duplicates_by_event": dup.to_dict("records"),
        "missing_events": res["qc_missing_events"].to_dict("records"),
        "assignment_consistency": res["qc_assignment_consistency"].to_dict("records"),
        "tracking_errors": res["qc_tracking_errors"].to_dict("records"),
    }

    summary = {"schema": schema, "label": SCHEMAS[schema],
               "assigned": {"control": len(c), "treatment": len(t)},
               "results": results.replace({np.nan: None}).to_dict("records"),
               "engagement": engagement, "latency": latency, "quality": quality,
               "segments": segments.replace({np.nan: None}).to_dict("records")}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=float))
    return summary


def fmt_pct(x):
    return "–" if x is None or pd.isna(x) else f"{x * 100:.2f}%"


def main():
    all_summaries = {}
    for schema in SCHEMAS:
        try:
            all_summaries[schema] = analyse(schema)
        except Exception as exc:  # e.g. schema not created yet
            all_summaries[schema] = {"schema": schema, "label": SCHEMAS[schema], "error": str(exc)}
    # Sensitivity table: primary metric and North Star per scenario
    sens = []
    for schema, s in all_summaries.items():
        if "results" not in s:
            continue
        for r in s["results"]:
            if r["type"] in ("primary", "north_star", "guardrail"):
                sens.append({"schema": schema, "label": s["label"], "metric": r["metric"],
                             "control": r.get("control"), "treatment": r.get("treatment"),
                             "rel_diff": r.get("rel_diff"), "ci_low": r.get("ci_low"), "ci_high": r.get("ci_high"),
                             "p_value": r.get("p_value"), "n_control": r.get("n_control"), "n_treatment": r.get("n_treatment")})
    pd.DataFrame(sens).to_csv(ROOT / "outputs/experiment/sensitivity.csv", index=False)
    (ROOT / "outputs/experiment/all_summaries.json").write_text(json.dumps(all_summaries, indent=2, default=float))
    for schema, s in all_summaries.items():
        print(f"\n=== {schema}: {s['label']}")
        if "results" not in s:
            print("  ", s.get("error") or "no data")
            continue
        print(f"  assigned: {s['assigned']}")
        for r in s["results"]:
            if r.get("control") is None or r.get("rel_diff") is None or pd.isna(r.get("rel_diff")):
                print(f"  {r['metric']}: no data")
                continue
            is_rate = r["type"] != "north_star" and "per" not in r["metric"] and "Rs" not in r["metric"]
            f = fmt_pct if is_rate else (lambda v: f"{v:.4f}")
            print(f"  {r['metric'][:58]:<58} C={f(r['control'])} T={f(r['treatment'])} "
                  f"rel={r['rel_diff'] * 100:+.1f}% p={r['p_value']:.4f}")
        print("  engagement:", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in s["engagement"].items()})
        print("  latency:", s["latency"])
        print("  SRM:", {k: s["quality"]["srm"].get(k) for k in ("treatment_share", "p_value", "srm_detected")})
        print("  duplicates:", s["quality"]["duplicate_event_rows"],
              "| missing:", [(m["check_name"], m["problems"]) for m in s["quality"]["missing_events"]])
        print("  assignment:", [(m["check_name"], m["problems"]) for m in s["quality"]["assignment_consistency"]])
        print("  tracking:", [(m["check_name"], m["problems"]) for m in s["quality"]["tracking_errors"]])


if __name__ == "__main__":
    main()
