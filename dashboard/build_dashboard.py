"""Phase 10: build the interactive product analytics dashboard (one self-contained HTML file).

Run after discovery and experiment analysis:
    python -m dashboard.build_dashboard
Output: dashboard/swiftbasket_dashboard.html (opens offline in any browser; hover any chart for values).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.io import to_html

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
DISC = OUT / "discovery"
EXP = OUT / "experiment"

# Validated reference palette (dataviz skill): slot 1 blue, slot 2 orange, neutral grey.
TREAT, CONTROL, NEUTRAL, INK, MUTED = "#257de0", "#f47230", "#9a9a9a", "#191919", "#666666"
FONT = "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"


def base_layout(fig: go.Figure, title: str, height: int = 320, yfmt: str | None = None) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0, font=dict(size=14, color=INK)), height=height,
        margin=dict(l=10, r=10, t=44, b=10), paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
        font=dict(family=FONT, size=12, color=INK), hoverlabel=dict(bgcolor="#ffffff", font_size=12),
        legend=dict(orientation="h", y=1.02, x=1, xanchor="right", yanchor="bottom"),
        bargap=0.35,
    )
    fig.update_xaxes(showgrid=False, linecolor="#d9d9d9", tickfont=dict(color=MUTED))
    fig.update_yaxes(gridcolor="#eeeeee", zeroline=False, tickfont=dict(color=MUTED))
    if yfmt:
        fig.update_yaxes(tickformat=yfmt)
    return fig


def html(fig: go.Figure) -> str:
    return to_html(fig, include_plotlyjs=False, full_html=False, config={"displayModeBar": False, "responsive": True})


def table(df: pd.DataFrame) -> str:
    return df.to_html(index=False, classes="tbl", border=0, escape=True)


def pct(x, d=1):
    return "–" if x is None or pd.isna(x) else f"{x * 100:.{d}f}%"


def build() -> Path:
    funnel = pd.read_csv(DISC / "funnel_new_users_7d.csv")
    seg = pd.read_csv(DISC / "segment_new_users_7d.csv")
    hist = pd.read_csv(DISC / "segment_by_order_history.csv")
    bands = pd.read_csv(DISC / "cart_value_distribution.csv")
    retention = pd.read_csv(DISC / "retention_exact_day.csv")
    nsm = pd.read_csv(DISC / "monthly_orders_aov_nsm.csv")
    repeat = pd.read_csv(DISC / "repeat_orders.csv").iloc[0]
    power = json.loads((EXP / "power_analysis.json").read_text())
    summaries = json.loads((EXP / "all_summaries.json").read_text())
    sim = summaries["sim"]
    res = pd.DataFrame(sim["results"])
    daily = pd.read_csv(EXP / "sim" / "daily.csv")
    segs = pd.read_csv(EXP / "sim" / "segments.csv")
    latency_check = json.loads((OUT / "metrics/latency_check.json").read_text()) if (OUT / "metrics/latency_check.json").exists() else None

    charts = {}

    # 1. Funnel
    f = funnel.copy()
    fig = go.Figure(go.Bar(
        x=f.stage.str.replace("_", " ").str.capitalize(), y=f.users,
        marker=dict(color=[NEUTRAL if s != "add_to_cart" else CONTROL for s in f.stage], cornerradius=4),
        text=[f"{v:,}" for v in f.users], textposition="outside",
        customdata=f[["step_conversion_pct", "drop_off_pct", "overall_conversion_pct"]].fillna(0).values,
        hovertemplate="<b>%{x}</b><br>Users: %{y:,}<br>Step conversion: %{customdata[0]:.1f}%"
                      "<br>Drop-off: %{customdata[1]:.1f}%<br>Overall: %{customdata[2]:.1f}%<extra></extra>"))
    charts["funnel"] = html(base_layout(fig, "New-user funnel, first 7 days (66,813 users)", 330))

    # 2. Segments: channel conversion
    ch = seg[seg.dimension == "acquisition_channel"].sort_values("conversion_7d_pct")
    fig = go.Figure(go.Bar(
        y=ch.segment.str.replace("_", " "), x=ch.conversion_7d_pct / 100, orientation="h",
        marker=dict(color=TREAT, cornerradius=4), text=[pct(v / 100) for v in ch.conversion_7d_pct], textposition="outside",
        customdata=ch[["users", "view_to_cart_pct"]].values,
        hovertemplate="<b>%{y}</b><br>7-day conversion: %{x:.1%}<br>Users: %{customdata[0]:,}"
                      "<br>View to cart: %{customdata[1]:.1f}%<extra></extra>"))
    charts["channel"] = html(base_layout(fig, "7-day conversion by acquisition channel", 280).update_xaxes(tickformat=".0%", range=[0, 0.16]))

    # 3. Order history
    fig = go.Figure(go.Bar(
        x=hist.order_history, y=hist.view_to_cart_pct / 100, marker=dict(color=TREAT, cornerradius=4),
        text=[pct(v / 100) for v in hist.view_to_cart_pct], textposition="outside",
        customdata=hist[["sessions", "share_of_sessions_pct", "session_conversion_pct"]].values,
        hovertemplate="<b>%{x}</b><br>View to cart: %{y:.1%}<br>Sessions: %{customdata[0]:,} (%{customdata[1]:.1f}%)"
                      "<br>Session conversion: %{customdata[2]:.1f}%<extra></extra>"))
    charts["history"] = html(base_layout(fig, "View-to-cart by order history (92% of sessions are new users)", 280, ".0%").update_yaxes(range=[0, 0.62]))

    # 4. Cart bands
    labels = {"0_below_99_minimum": "Below ₹99", "1_99_to_198": "₹99–198", "2_199_to_398": "₹199–398", "3_399_plus": "₹399+"}
    b = bands.assign(label=bands.cart_band.map(labels))
    fig = go.Figure(go.Bar(
        x=b.label, y=b.order_created_pct / 100, marker=dict(color=[CONTROL] + [NEUTRAL] * 3, cornerradius=4),
        text=[pct(v / 100) for v in b.order_created_pct], textposition="outside",
        customdata=b[["checkouts", "share_of_checkouts_pct", "share_of_all_abandonment_pct"]].values,
        hovertemplate="<b>%{x}</b><br>Order created: %{y:.1%}<br>Checkouts: %{customdata[0]:,} (%{customdata[1]:.1f}%)"
                      "<br>Share of all abandonment: %{customdata[2]:.1f}%<extra></extra>"))
    charts["bands"] = html(base_layout(fig, "Checkouts that became orders, by cart value", 280, ".0%").update_yaxes(range=[0, 1.05]))

    # 5. Retention + NSM trend
    fig = go.Figure(go.Bar(x=retention.retention_day, y=retention.retention_pct / 100, marker=dict(color=TREAT, cornerradius=4),
                           text=[pct(v / 100) for v in retention.retention_pct], textposition="outside",
                           hovertemplate="<b>%{x}</b><br>Retained: %{y:.2%}<extra></extra>"))
    charts["retention"] = html(base_layout(fig, "Exact-day retention", 260, ".0%").update_yaxes(range=[0, 0.13]))
    fig = go.Figure(go.Scatter(x=pd.to_datetime(nsm.month), y=nsm.successful_orders_per_mau, mode="lines+markers",
                               line=dict(color=TREAT, width=2), marker=dict(size=8),
                               customdata=nsm[["mau", "successful_orders"]].values,
                               hovertemplate="%{x|%b %Y}<br>Orders per MAU: %{y:.3f}<br>MAU: %{customdata[0]:,}"
                                             "<br>Successful orders: %{customdata[1]:,}<extra></extra>"))
    fig.update_layout(hovermode="x")
    charts["nsm"] = html(base_layout(fig, "North Star: successful orders per MAU", 260).update_yaxes(range=[0.08, 0.13]))

    # 6. Daily trend (simulated)
    fig = go.Figure()
    for v, col in [("control", CONTROL), ("treatment", TREAT)]:
        d = daily[daily.variant == v]
        fig.add_trace(go.Scatter(x=pd.to_datetime(d.day), y=d.rate, name=v.capitalize(), mode="lines+markers",
                                 line=dict(color=col, width=2), marker=dict(size=8),
                                 customdata=d[["viewers", "converted"]].values,
                                 hovertemplate=f"<b>{v.capitalize()}</b> %{{x|%d %b}}<br>Conversion: %{{y:.1%}}"
                                               "<br>Viewers: %{customdata[0]:,} · Converted: %{customdata[1]:,}<extra></extra>"))
    fig.update_layout(hovermode="x unified")
    charts["daily"] = html(base_layout(fig, "Daily view-to-order conversion (SIMULATED)", 300, ".0%"))
    fig = go.Figure()
    for v, col in [("control", CONTROL), ("treatment", TREAT)]:
        d = daily[daily.variant == v]
        fig.add_trace(go.Scatter(x=pd.to_datetime(d.day), y=d.cum_rate, name=v.capitalize(), mode="lines",
                                 line=dict(color=col, width=2),
                                 hovertemplate=f"<b>{v.capitalize()}</b> %{{x|%d %b}}<br>Cumulative: %{{y:.2%}}<extra></extra>"))
    fig.update_layout(hovermode="x unified")
    charts["cumulative"] = html(base_layout(fig, "Cumulative conversion (SIMULATED)", 300, ".0%"))

    # 7. Sensitivity: relative lift with CI per scenario (primary)
    rows = []
    for key, name in [("sim", "Base assumptions"), ("sim_pessimistic", "Pessimistic (effects × 0.25)"), ("sim_null", "No effect (A/A)")]:
        r = next(x for x in summaries[key]["results"] if x["type"] == "primary")
        rows.append({"scenario": name, "rel": r["rel_diff"], "lo": r["rel_ci_low"], "hi": r["rel_ci_high"], "p": r["p_value"]})
    s = pd.DataFrame(rows)
    fig = go.Figure(go.Scatter(
        y=s.scenario, x=s.rel, mode="markers", marker=dict(size=11, color=TREAT),
        error_x=dict(type="data", symmetric=False, array=s.hi - s.rel, arrayminus=s.rel - s.lo, color=TREAT, thickness=2),
        customdata=s[["lo", "hi", "p"]].values,
        hovertemplate="<b>%{y}</b><br>Relative lift: %{x:+.1%}<br>95% CI: %{customdata[0]:+.1%} to %{customdata[1]:+.1%}"
                      "<br>p = %{customdata[2]:.4f}<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=MUTED, width=1, dash="dot"))
    fig.add_vline(x=0.10, line=dict(color=NEUTRAL, width=1, dash="dash"), annotation_text="decision bar +10%",
                  annotation_font_color=MUTED, annotation_position="top")
    charts["sensitivity"] = html(base_layout(fig, "Primary metric lift under different assumptions (SIMULATED)", 260)
                                 .update_xaxes(tickformat="+.0%", zeroline=False))

    # 8. Segment lifts
    sg = segs[segs.dimension.isin(["user_type", "channel", "order_history"])].copy()
    sg["label"] = sg.dimension.str.replace("_", " ") + ": " + sg.segment.astype(str).str.replace("_", " ")
    sg = sg.sort_values("abs_diff")
    fig = go.Figure(go.Scatter(
        y=sg.label, x=sg.abs_diff, mode="markers", marker=dict(size=9, color=TREAT),
        error_x=dict(type="data", symmetric=False, array=sg.ci_high - sg.abs_diff, arrayminus=sg.abs_diff - sg.ci_low,
                     color=TREAT, thickness=1.5),
        customdata=sg[["control", "treatment", "viewers_control", "viewers_treatment", "p_value"]].values,
        hovertemplate="<b>%{y}</b><br>Control %{customdata[0]:.1%} → Treatment %{customdata[1]:.1%}"
                      "<br>Difference: %{x:+.1%}<br>Viewers: %{customdata[2]:,} / %{customdata[3]:,}"
                      "<br>p = %{customdata[4]:.3f}<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=MUTED, width=1, dash="dot"))
    charts["segments"] = html(base_layout(fig, "Primary metric difference by segment, with 95% CI (SIMULATED)", 380)
                              .update_xaxes(tickformat="+.0%"))

    # Tables
    def fmt_row(r):
        money = "Rs" in r["metric"]
        per = r["type"] == "north_star" or "per buyer" in r["metric"]
        f = (lambda v: f"₹{v:,.1f}") if money else ((lambda v: f"{v:.3f}") if per else (lambda v: pct(v, 2)))
        diff = (f"{r['abs_diff']:+.1f}" if money else f"{r['abs_diff']:+.4f}" if per else f"{r['abs_diff'] * 100:+.2f} pts")
        ci = (f"{r['ci_low']:+.1f} to {r['ci_high']:+.1f}" if money else f"{r['ci_low']:+.4f} to {r['ci_high']:+.4f}" if per
              else f"{r['ci_low'] * 100:+.2f} to {r['ci_high'] * 100:+.2f} pts")
        return {"Type": r["type"].replace("_", " ").title(), "Metric": r["metric"], "Control": f(r["control"]),
                "Treatment": f(r["treatment"]), "Difference": diff, "95% CI": ci,
                "Relative": f"{r['rel_diff'] * 100:+.1f}%", "p-value": f"{r['p_value']:.4f}"}
    results_tbl = table(pd.DataFrame([fmt_row(r) for r in sim["results"]]))

    q = sim["quality"]
    qrows = [{"Check": "Sample ratio (SRM)", "Result": f"treatment share {q['srm']['treatment_share']:.3f}, p = {q['srm']['p_value']:.3f}",
              "Status": "Pass" if not q["srm"]["srm_detected"] else "FAIL"},
             {"Check": "Duplicate events", "Result": f"{q['duplicate_event_rows']} extra rows " + ", ".join(
                 f"({d['event_name']})" for d in q["duplicates_by_event"]),
              "Status": "Found, removed in analysis" if q["duplicate_event_rows"] else "Pass"}]
    for m in q["missing_events"]:
        qrows.append({"Check": m["check_name"].capitalize(), "Result": f"{m['problems']} of {m['checked']}",
                      "Status": "Pass" if m["problems"] == 0 else "Found (tracking loss, does not affect primary metric)"})
    for m in q["assignment_consistency"] + q["tracking_errors"]:
        qrows.append({"Check": m["check_name"].capitalize(), "Result": str(m["problems"]), "Status": "Pass" if m["problems"] == 0 else "FAIL"})
    quality_tbl = table(pd.DataFrame(qrows))

    eng = sim["engagement"]
    lat = sim["latency"]
    prim = res[res.type == "primary"].iloc[0]
    nsm_row = res[res.type == "north_star"].iloc[0]
    view_rate = res[res.metric.str.startswith("Product view rate")].iloc[0]
    canc = res[res.metric.str.startswith("Cancellation")].iloc[0]
    aov = res[res.metric.str.startswith("Average order")].iloc[0]
    blocked = bands[bands.cart_band == "0_below_99_minimum"].iloc[0]
    viewcart = funnel[funnel.stage == "add_to_cart"].iloc[0]

    tiles = f"""
    <div class="tiles">
      <div class="tile"><div class="k">New-user 7-day conversion</div><div class="v">{funnel.overall_conversion_pct.iloc[-1]:.1f}%</div><div class="s">Historical-synthetic</div></div>
      <div class="tile"><div class="k">Biggest drop: view → cart</div><div class="v">{viewcart.drop_off_pct:.1f}%</div><div class="s">{int(viewcart.users_lost):,} new users lost</div></div>
      <div class="tile"><div class="k">Checkouts below ₹99 minimum</div><div class="v">{blocked.share_of_checkouts_pct:.0f}%</div><div class="s">{blocked.share_of_all_abandonment_pct:.0f}% of all abandonment</div></div>
      <div class="tile sim"><div class="k">Primary lift (SIMULATED)</div><div class="v">{prim.rel_diff * 100:+.1f}%</div><div class="s">95% CI {prim.rel_ci_low * 100:+.1f}% to {prim.rel_ci_high * 100:+.1f}%, p = {prim.p_value:.4f}</div></div>
      <div class="tile sim"><div class="k">Recommendation adoption (SIMULATED)</div><div class="v">{eng['adoption_rate'] * 100:.1f}%</div><div class="s">Home CTR {eng['home_click_through_rate'] * 100:.1f}%</div></div>
      <div class="tile"><div class="k">Decision</div><div class="v small">Gradual rollout</div><div class="s">50% → 75% → 90%, keep 10% holdout</div></div>
    </div>"""

    adoption_tbl = table(pd.DataFrame([{"Lists served": f"{eng['lists_served']:,}", "Failed": eng["lists_failed"],
                                        "Users served": f"{eng['users_served']:,}",
                                        "Users who added from a list": f"{eng['users_who_added']:,}",
                                        "Adoption rate": pct(eng["adoption_rate"]),
                                        "Home click-through rate": pct(eng["home_click_through_rate"])}]))
    guard_tbl = table(pd.DataFrame([
        {"Guardrail": "Cancellation rate", "Control": pct(canc.control, 2), "Treatment": pct(canc.treatment, 2),
         "95% CI of difference": f"{canc.ci_low * 100:+.2f} to {canc.ci_high * 100:+.2f} pts", "Limit": "+1 pt",
         "Status": "Not breached, but CI includes +1 pt: keep monitoring"},
        {"Guardrail": "Average order value", "Control": f"₹{aov.control:.0f}", "Treatment": f"₹{aov.treatment:.0f}",
         "95% CI of difference": f"₹{aov.ci_low:+.0f} to ₹{aov.ci_high:+.0f}", "Limit": "−5% (≈ −₹20)",
         "Status": "Not breached, but CI includes −5%: keep monitoring"},
        {"Guardrail": "p95 latency /api/recommendations", "Control": f"{lat.get('control_recommendations_p95_ms', 0):.1f} ms (disabled response)",
         "Treatment": f"{lat.get('treatment_recommendations_p95_ms', 0):.1f} ms", "95% CI of difference": "–", "Limit": "150 ms",
         "Status": "Pass"},
        {"Guardrail": "p95 latency, other API calls", "Control": f"{lat.get('control_other_p95_ms', 0):.1f} ms",
         "Treatment": f"{lat.get('treatment_other_p95_ms', 0):.1f} ms", "95% CI of difference": "–", "Limit": "no increase",
         "Status": "Pass"},
    ]))

    lc = (f"Local load check (APP-GENERATED, {latency_check['requests']} requests): endpoint p95 "
          f"{latency_check['endpoint_p95_ms']} ms, p99 {latency_check['endpoint_p99_ms']} ms.") if latency_check else ""

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>SwiftBasket — Smart Recommendations Dashboard</title>
<script>{_plotly_js()}</script>
<style>
  .viz-root {{ color-scheme: light; font-family: {FONT}; color: {INK}; background: #f6f7f8; margin: 0; }}
  .wrap {{ max-width: 1180px; margin: 0 auto; padding: 24px 20px 60px; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }} h2 {{ font-size: 17px; margin: 34px 0 10px; }}
  .sub {{ color: {MUTED}; margin: 0 0 8px; font-size: 14px; }}
  .labels span {{ display: inline-block; font-size: 12px; padding: 3px 8px; border-radius: 99px; margin: 4px 6px 0 0; border: 1px solid #d9d9d9; background: #fff; }}
  .tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; margin-top: 16px; }}
  .tile {{ background: #fff; border-radius: 10px; padding: 12px 14px; border: 1px solid #e6e6e6; }}
  .tile.sim {{ border-style: dashed; }}
  .tile .k {{ font-size: 12px; color: {MUTED}; }} .tile .v {{ font-size: 26px; font-weight: 700; margin: 4px 0; }}
  .tile .v.small {{ font-size: 19px; }} .tile .s {{ font-size: 12px; color: {MUTED}; }}
  .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
  .card {{ background: #fff; border-radius: 10px; padding: 8px 12px; border: 1px solid #e6e6e6; }}
  .note {{ font-size: 13px; color: {MUTED}; margin: 6px 2px 0; line-height: 1.45; }}
  .tbl {{ width: 100%; border-collapse: collapse; font-size: 13px; background: #fff; }}
  .tbl th {{ text-align: left; color: {MUTED}; font-weight: 600; border-bottom: 1px solid #e6e6e6; padding: 7px 8px; }}
  .tbl td {{ border-bottom: 1px solid #f0f0f0; padding: 7px 8px; vertical-align: top; }}
  .banner {{ background: #fff; border: 1px dashed {MUTED}; border-radius: 10px; padding: 10px 14px; font-size: 13px; margin-top: 12px; }}
  .decision {{ background: #fff; border-left: 4px solid {TREAT}; border-radius: 6px; padding: 12px 16px; font-size: 14px; line-height: 1.55; }}
  @media (max-width: 820px) {{ .grid2 {{ grid-template-columns: 1fr; }} }}
</style></head>
<body class="viz-root"><div class="wrap">
<h1>SwiftBasket — Smart Product Recommendations</h1>
<p class="sub">Product discovery → experiment → decision. Author: Utkrasht. Hover any chart for exact values.</p>
<div class="labels"><span>Historical-synthetic: seed-42 generator, Jan–Aug 2026</span><span>Simulated experiment: dashed outlines, 8–21 Aug 2026</span><span>No real company data</span></div>
<div class="banner"><b>Read this first.</b> Every user, order and event here is synthetic. Experiment results come from a simulation whose effect sizes were
assumed in advance (<code>experimentation/simulation_assumptions.yaml</code>). They show what the analysis would conclude <i>if</i> users behaved that way. They are not evidence of how real users behave.</div>
{tiles}

<h2>1. Funnel and biggest drop-off</h2>
<div class="card">{charts['funnel']}</div>
<p class="note">More than half of the new users who view a product never add anything to their cart (53.6%). This step was flat all year (43.4% before 15 April, 42.9% after), so it is a long-standing problem, not a recent one.</p>

<h2>2. Where users are lost, by segment</h2>
<div class="grid2"><div class="card">{charts['channel']}</div><div class="card">{charts['history']}</div></div>
<p class="note">Channel is the only segment with a big spread (Meta Ads 8.1% vs Organic 12.8%). City, platform and device barely matter. Returning users add to cart more, but they are only 8% of sessions.</p>
<div class="grid2"><div class="card">{charts['bands']}</div><div class="card">{charts['nsm']}</div></div>
<p class="note">31% of checkouts are below the ₹99 minimum and none can be paid. They cause 83% of all abandoned checkouts. The North Star fell from 0.123 to 0.100 orders per MAU between January and July.</p>

<h2>3. Retention and repeat orders</h2>
<div class="grid2"><div class="card">{charts['retention']}</div>
<div class="card"><p class="note" style="margin-top:14px"><b>Repeat orders (historical-synthetic)</b><br>
Buyers: {int(repeat.buyers):,} · ordered once: {int(repeat.one_order):,} · twice: {int(repeat.two_orders):,} · 3+: {int(repeat.three_plus_orders):,}<br>
Repeat rate: {repeat.repeat_rate_pct:.2f}% · median {repeat.median_days_to_second_order:.0f} days to 2nd order.<br><br>
Only 1.5% of repeat orders contain a product bought before, while 65% contain a category bought before. That is why the ranking uses category preference and has no "buy again" row.</p></div></div>

<h2>4. Experiment: control vs treatment (SIMULATED, 14 days)</h2>
<p class="note">{sim['assigned']['control']:,} control and {sim['assigned']['treatment']:,} treatment users. Intent-to-treat. Power check: with this traffic, 14 days can only detect a lift of about {power['mde_relative_at_14_days'] * 100:.1f}% or more. The +10% decision bar needs about {power['days_needed_for_decision_bar']} days.</p>
{results_tbl}
<div class="grid2" style="margin-top:12px"><div class="card">{charts['daily']}</div><div class="card">{charts['cumulative']}</div></div>
<p class="note">Week 1 vs week 2 is in the decision memo. In this simulation, clicks were assumed to fall by 25% in week 2 (novelty).</p>

<h2>5. Recommendation adoption (SIMULATED)</h2>
{adoption_tbl}

<h2>6. Guardrails (SIMULATED)</h2>
{guard_tbl}
<p class="note">{lc} Simulated latencies are sampled from that local check. They say nothing about production.</p>

<h2>7. Segments and sensitivity</h2>
<div class="grid2"><div class="card">{charts['segments']}</div><div class="card">{charts['sensitivity']}</div></div>
<p class="note">Segment results are for exploration only. With many segments, a few will look significant by chance. The sensitivity chart is the key caveat. Under pessimistic assumptions the lift disappears, and the no-effect (A/A) run correctly finds nothing. So the base result depends on the assumptions, not just the code.</p>

<h2>8. Data quality checks (SIMULATED)</h2>
{quality_tbl}

<h2>9. Final outcome</h2>
<div class="decision"><b>Decision: gradually increase the rollout.</b> Treatment goes 50% → 75% → 90%, keeping a 10% holdout for 4 weeks. Do not ship to 100% yet.<br>
The primary metric rose by {prim.rel_diff * 100:+.1f}% (95% CI {prim.rel_ci_low * 100:+.1f}% to {prim.rel_ci_high * 100:+.1f}%) and the North Star by {nsm_row.rel_diff * 100:+.1f}%.
But the cancellation and AOV intervals are still too wide to rule out harm, and part of the primary lift comes from more users viewing products
(view rate {pct(view_rate.control)} → {pct(view_rate.treatment)}). Since all of this is simulated, the real next step is to run the real experiment. Full reasoning: <code>docs/decision_memo/decision_memo.md</code>.</div>
</div></body></html>"""
    out = ROOT / "dashboard" / "swiftbasket_dashboard.html"
    out.write_text(page, encoding="utf-8")
    print(out)
    return out


def _plotly_js() -> str:
    from plotly.offline import get_plotlyjs

    return get_plotlyjs()


if __name__ == "__main__":
    build()
