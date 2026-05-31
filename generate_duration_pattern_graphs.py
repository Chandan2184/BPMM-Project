"""
Generate duration & pattern comparison graphs — Domestic vs International.

Run:
    python generate_duration_pattern_graphs.py

Outputs:
    output/duration_patterns_dashboard.html  (interactive)
    output/duration_patterns_*.png           (static report figures)
"""

from __future__ import annotations

import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from analyze_logs import DOMESTIC, INTERNATIONAL, SUBMITTED, PAYMENT_HANDLED, read_xes
from dashboard_style import LAYOUT_DEFAULTS, apply_subplot_titles

BASE = Path(__file__).parent
OUTPUT = BASE / "output"
OUTPUT.mkdir(exist_ok=True)

SECONDS_PER_DAY = 86400
REJECTED = re.compile(r"REJECTED", re.IGNORECASE)
COLORS = {"Domestic": "#2563eb", "International": "#dc2626"}


def prepare_case_data(df: pd.DataFrame, label: str) -> pd.DataFrame:
    df = df.sort_values(["case:concept:name", "time:timestamp"]).copy()
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)

    case_times = df.groupby("case:concept:name")["time:timestamp"].agg(["min", "max"])
    case_times["duration_days"] = (
        case_times["max"] - case_times["min"]
    ).dt.total_seconds() / SECONDS_PER_DAY

    events = df.groupby("case:concept:name").size().rename("event_count")
    amounts = (
        df.groupby("case:concept:name")["case:Amount"].first()
        if "case:Amount" in df.columns
        else pd.Series(dtype=float)
    )

    traces = {
        cid: acts.tolist()
        for cid, acts in df.groupby("case:concept:name")["concept:name"]
    }
    has_rejection = pd.Series(
        {cid: any(REJECTED.search(a) for a in acts) for cid, acts in traces.items()},
        name="has_rejection",
    )
    has_resubmit = pd.Series(
        {
            cid: sum(1 for a in acts if "SUBMITTED" in a) > 1
            for cid, acts in traces.items()
        },
        name="has_resubmit",
    )

    # Submission → payment duration (declaration phase throughput)
    sub_to_pay = []
    for cid, g in df.groupby("case:concept:name", sort=False):
        names = g["concept:name"].tolist()
        ts = g["time:timestamp"].tolist()
        start = next((t for n, t in zip(names, ts) if n == SUBMITTED), None)
        end = next((t for n, t in zip(names, ts) if n == PAYMENT_HANDLED), None)
        if start and end:
            sub_to_pay.append((cid, (end - start).total_seconds() / SECONDS_PER_DAY))
    sub_pay = pd.Series({k: v for k, v in sub_to_pay}, name="submit_to_pay_days")

    out = case_times[["duration_days"]].join(events).join(amounts).join(has_rejection).join(has_resubmit).join(sub_pay)
    out["log_type"] = label
    out["month"] = df.groupby("case:concept:name")["time:timestamp"].min().dt.tz_convert(None).dt.to_period("M").astype(str)
    return out.reset_index(names="case_id")


def build_interactive(dom: pd.DataFrame, intl: pd.DataFrame) -> None:
    titles = (
        "1. Case duration — summary (days)",
        "2. Duration distribution (P95 cap)",
        "3. Submit → payment duration",
        "4. Duration by rejection status",
        "5. Complexity vs duration",
        "6. Monthly case volume",
    )
    fig = make_subplots(
        rows=3,
        cols=2,
        subplot_titles=titles,
        specs=[
            [{"type": "bar"}, {"type": "histogram"}],
            [{"type": "box"}, {"type": "box"}],
            [{"type": "scatter"}, {"type": "scatter"}],
        ],
        vertical_spacing=0.14,
        horizontal_spacing=0.12,
    )

    # 1 — Summary stats (values in hover only — no overlapping bar labels)
    stat_labels = ["Min", "Median", "Mean", "P90"]
    for label, data, color in [("Domestic", dom, COLORS["Domestic"]), ("International", intl, COLORS["International"])]:
        d = data["duration_days"]
        vals = [d.min(), d.median(), d.mean(), d.quantile(0.9)]
        fig.add_trace(
            go.Bar(
                name=label,
                x=stat_labels,
                y=vals,
                marker_color=color,
                hovertemplate=f"<b>{label}</b><br>%{{x}}: %{{y:.1f}} days<extra></extra>",
            ),
            row=1, col=1,
        )

    # 2 — Histogram
    for label, data, color in [("Domestic", dom, COLORS["Domestic"]), ("International", intl, COLORS["International"])]:
        cap = data["duration_days"].quantile(0.95)
        fig.add_trace(
            go.Histogram(
                x=data["duration_days"].clip(upper=cap),
                name=label,
                opacity=0.55,
                marker_color=color,
                nbinsx=35,
                hovertemplate=f"{label}<br>%{{x:.0f}} days: %{{y}} cases<extra></extra>",
            ),
            row=1, col=2,
        )

    # 3 — Submit to payment (one box per log, clear x positions)
    for xpos, (label, data, color) in enumerate([("Domestic", dom, COLORS["Domestic"]), ("International", intl, COLORS["International"])]):
        vals = data["submit_to_pay_days"].dropna()
        cap = vals.quantile(0.95) if len(vals) else 0
        fig.add_trace(
            go.Box(
                y=vals.clip(upper=cap),
                name=label,
                marker_color=color,
                boxmean=True,
                x=[label],
                showlegend=False,
                hovertemplate=f"{label}<br>%{{y:.1f}} days<extra></extra>",
            ),
            row=2, col=1,
        )

    # 4 — Rejection comparison (4 clearly separated boxes)
    rejection_groups = [
        ("Domestic", dom, False, COLORS["Domestic"]),
        ("Domestic", dom, True, COLORS["Domestic"]),
        ("International", intl, False, COLORS["International"]),
        ("International", intl, True, COLORS["International"]),
    ]
    for label, data, rejected, color in rejection_groups:
        tag = "With rejection" if rejected else "No rejection"
        x_label = f"{label}<br>{tag}"
        subset = data[data["has_rejection"] == rejected]["duration_days"]
        cap = subset.quantile(0.95) if len(subset) else 0
        fig.add_trace(
            go.Box(
                y=subset.clip(upper=cap),
                name=x_label,
                marker_color=color,
                opacity=0.45 if rejected else 0.9,
                x=[x_label],
                showlegend=False,
                hovertemplate=f"<b>{label} — {tag}</b><br>%{{y:.1f}} days<extra></extra>",
            ),
            row=2, col=2,
        )

    # 5 — Scatter (sampled)
    for label, data, color in [("Domestic", dom, COLORS["Domestic"]), ("International", intl, COLORS["International"])]:
        sample = data.sample(min(600, len(data)), random_state=42)
        cap = sample["duration_days"].quantile(0.95)
        fig.add_trace(
            go.Scatter(
                x=sample["event_count"],
                y=sample["duration_days"].clip(upper=cap),
                mode="markers",
                name=label,
                marker=dict(color=color, size=6, opacity=0.3),
                hovertemplate=f"{label}<br>Events: %{{x}}<br>Duration: %{{y:.1f}} d<extra></extra>",
            ),
            row=3, col=1,
        )

    # 6 — Monthly volume (every 2nd month label to reduce crowding)
    dom_monthly = dom.groupby("month").size()
    intl_monthly = intl.groupby("month").size()
    months = sorted(set(dom_monthly.index) | set(intl_monthly.index))
    fig.add_trace(
        go.Scatter(
            x=months, y=[dom_monthly.get(m, 0) for m in months],
            name="Domestic", line=dict(color=COLORS["Domestic"], width=2),
            hovertemplate="Domestic<br>%{x}: %{y} cases<extra></extra>",
        ),
        row=3, col=2,
    )
    fig.add_trace(
        go.Scatter(
            x=months, y=[intl_monthly.get(m, 0) for m in months],
            name="International", line=dict(color=COLORS["International"], width=2),
            hovertemplate="International<br>%{x}: %{y} cases<extra></extra>",
        ),
        row=3, col=2,
    )

    fig.update_layout(
        **LAYOUT_DEFAULTS,
        title=dict(text="Domestic vs International — Duration & Notable Patterns", x=0.02, xanchor="left", font=dict(size=18)),
        barmode="group",
        height=1350,
        margin=dict(l=60, r=40, t=100, b=60),
        template="plotly_white",
    )
    apply_subplot_titles(fig, titles)

    fig.update_yaxes(title_text="Days", row=1, col=1, gridcolor="#e2e8f0")
    fig.update_xaxes(title_text="Days (P95 cap)", row=1, col=2, gridcolor="#e2e8f0")
    fig.update_yaxes(title_text="Cases", row=1, col=2, gridcolor="#e2e8f0")
    fig.update_yaxes(title_text="Days", row=2, col=1, gridcolor="#e2e8f0")
    fig.update_xaxes(tickangle=0, row=2, col=1)
    fig.update_yaxes(title_text="Days", row=2, col=2, gridcolor="#e2e8f0")
    fig.update_xaxes(tickangle=0, row=2, col=2, tickfont=dict(size=10))
    fig.update_xaxes(title_text="Events per case", row=3, col=1, gridcolor="#e2e8f0")
    fig.update_yaxes(title_text="Duration (days)", row=3, col=1, gridcolor="#e2e8f0")
    fig.update_xaxes(title_text="Month", row=3, col=2, tickangle=45, tickfont=dict(size=9), gridcolor="#e2e8f0")
    fig.update_yaxes(title_text="Cases started", row=3, col=2, gridcolor="#e2e8f0")

    fig.write_html(str(OUTPUT / "duration_patterns_dashboard.html"), include_plotlyjs="cdn", config={"displayModeBar": True, "responsive": True})


def build_static(dom: pd.DataFrame, intl: pd.DataFrame) -> None:
    plt.rcParams.update({"figure.dpi": 150, "font.size": 9})

    # Figure 1 — Duration stats + histogram
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    stats_labels = ["Min", "Median", "Mean", "P90"]
    x = np.arange(len(stats_labels))
    width = 0.35
    dom_stats = [
        dom["duration_days"].min(),
        dom["duration_days"].median(),
        dom["duration_days"].mean(),
        dom["duration_days"].quantile(0.9),
    ]
    intl_stats = [
        intl["duration_days"].min(),
        intl["duration_days"].median(),
        intl["duration_days"].mean(),
        intl["duration_days"].quantile(0.9),
    ]
    axes[0].bar(x - width / 2, dom_stats, width, label="Domestic", color=COLORS["Domestic"])
    axes[0].bar(x + width / 2, intl_stats, width, label="International", color=COLORS["International"])
    axes[0].set_xticks(x, stats_labels)
    axes[0].set_ylabel("Days")
    axes[0].set_title("Case duration — summary statistics")
    axes[0].legend()

    cap_d, cap_i = dom["duration_days"].quantile(0.95), intl["duration_days"].quantile(0.95)
    axes[1].hist(dom["duration_days"].clip(upper=cap_d), bins=40, alpha=0.6, label="Domestic", color=COLORS["Domestic"])
    axes[1].hist(intl["duration_days"].clip(upper=cap_i), bins=40, alpha=0.6, label="International", color=COLORS["International"])
    axes[1].set_xlabel("Days (capped at P95 per log)")
    axes[1].set_ylabel("Cases")
    axes[1].set_title("End-to-end duration distribution")
    axes[1].legend()
    fig.tight_layout()
    fig.savefig(OUTPUT / "duration_patterns_summary.png")
    plt.close(fig)

    # Figure 2 — Patterns: rejection, amount, events
    fig, axes = plt.subplots(1, 3, figsize=(14, 5))

    pattern_data = [
        ("No rejection", dom[~dom["has_rejection"]]["duration_days"], intl[~intl["has_rejection"]]["duration_days"]),
        ("With rejection", dom[dom["has_rejection"]]["duration_days"], intl[intl["has_rejection"]]["duration_days"]),
    ]
    positions = [1, 2, 4, 5]
    bp_data = [pattern_data[0][1].clip(upper=pattern_data[0][1].quantile(0.95)),
               pattern_data[0][2].clip(upper=pattern_data[0][2].quantile(0.95)),
               pattern_data[1][1].clip(upper=pattern_data[1][1].quantile(0.95)),
               pattern_data[1][2].clip(upper=pattern_data[1][2].quantile(0.95))]
    bp = axes[0].boxplot(bp_data, positions=positions, widths=0.6, patch_artist=True, showfliers=False)
    colors_bp = [COLORS["Domestic"], COLORS["International"]] * 2
    for patch, c in zip(bp["boxes"], colors_bp):
        patch.set_facecolor(c)
        patch.set_alpha(0.7)
    axes[0].set_xticks([1.5, 4.5], ["No rejection", "With rejection"])
    axes[0].set_ylabel("Duration (days)")
    axes[0].set_title("Duration by rejection status")

    # Amount split
    for idx, (label, data, color) in enumerate([("Domestic", dom, COLORS["Domestic"]), ("International", intl, COLORS["International"])]):
        if "case:Amount" not in data.columns or data["case:Amount"].isna().all():
            continue
        med = data["case:Amount"].median()
        below = data[data["case:Amount"] <= med]["duration_days"].median()
        above = data[data["case:Amount"] > med]["duration_days"].median()
        axes[1].bar([idx * 3, idx * 3 + 1], [below, above], color=color, label=label, width=0.8)
    axes[1].set_xticks([0.5, 1.5, 3.5, 4.5], ["Below med.", "Above med.", "Below med.", "Above med."])
    axes[1].set_ylabel("Median duration (days)")
    axes[1].set_title("Duration vs declaration amount")
    axes[1].legend()

    # Events per case
    axes[2].scatter(dom["event_count"], dom["duration_days"].clip(upper=dom["duration_days"].quantile(0.95)),
                    alpha=0.15, s=8, c=COLORS["Domestic"], label="Domestic")
    axes[2].scatter(intl["event_count"], intl["duration_days"].clip(upper=intl["duration_days"].quantile(0.95)),
                    alpha=0.15, s=8, c=COLORS["International"], label="International")
    axes[2].set_xlabel("Events per case")
    axes[2].set_ylabel("Duration (days, P95 cap)")
    axes[2].set_title("Complexity vs duration")
    axes[2].legend()
    fig.tight_layout()
    fig.savefig(OUTPUT / "duration_patterns_notable.png")
    plt.close(fig)

    # Figure 3 — Submit to payment + monthly trend
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    sp_dom = dom["submit_to_pay_days"].dropna()
    sp_intl = intl["submit_to_pay_days"].dropna()
    axes[0].boxplot(
        [sp_dom.clip(upper=sp_dom.quantile(0.95)), sp_intl.clip(upper=sp_intl.quantile(0.95))],
        labels=["Domestic", "International"],
        patch_artist=True,
        showfliers=False,
    )
    axes[0].set_ylabel("Days")
    axes[0].set_title("Submission → payment duration")

    dom_m = dom.groupby("month").size()
    intl_m = intl.groupby("month").size()
    months = sorted(set(dom_m.index) | set(intl_m.index))
    axes[1].plot(months, [dom_m.get(m, 0) for m in months], color=COLORS["Domestic"], label="Domestic", linewidth=1.5)
    axes[1].plot(months, [intl_m.get(m, 0) for m in months], color=COLORS["International"], label="International", linewidth=1.5)
    axes[1].set_xlabel("Month")
    axes[1].set_ylabel("Cases")
    axes[1].set_title("Monthly volume pattern")
    axes[1].tick_params(axis="x", rotation=45)
    axes[1].legend()
    fig.tight_layout()
    fig.savefig(OUTPUT / "duration_patterns_throughput.png")
    plt.close(fig)


def main():
    print("Loading logs...")
    dom = prepare_case_data(read_xes(DOMESTIC), "Domestic")
    intl = prepare_case_data(read_xes(INTERNATIONAL), "International")

    print("Building interactive dashboard...")
    build_interactive(dom, intl)

    print("Building static figures...")
    build_static(dom, intl)

    print(f"Interactive: {OUTPUT / 'duration_patterns_dashboard.html'}")
    print(f"Static:      {OUTPUT / 'duration_patterns_summary.png'}")
    print(f"             {OUTPUT / 'duration_patterns_notable.png'}")
    print(f"             {OUTPUT / 'duration_patterns_throughput.png'}")
    print("Done.")


if __name__ == "__main__":
    main()
