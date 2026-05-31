"""
Generate bottleneck comparison graphs — Domestic, International, and Combined.

Run:
    python generate_bottleneck_graphs.py

Outputs:
    output/bottlenecks_dashboard.html
    output/bottlenecks_domestic.png
    output/bottlenecks_international.png
    output/bottlenecks_combined.png
    output/bottleneck_edges_domestic.csv
    output/bottleneck_edges_international.csv
    output/bottleneck_edges_combined.csv
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from analyze_logs import DOMESTIC, INTERNATIONAL, read_xes
from dashboard_style import LAYOUT_DEFAULTS, apply_subplot_titles, format_hover_edge, short_activity, short_edge

BASE = Path(__file__).parent
OUTPUT = BASE / "output"
OUTPUT.mkdir(exist_ok=True)

SECONDS_PER_HOUR = 3600
SECONDS_PER_DAY = 86400
COLORS = {"Domestic": "#2563eb", "International": "#dc2626"}
MIN_COUNT = 50
TOP_N = 10


def compute_edge_bottlenecks(df: pd.DataFrame, min_count: int = MIN_COUNT) -> pd.DataFrame:
    df = df.sort_values(["case:concept:name", "time:timestamp"]).copy()
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    df["next_activity"] = df.groupby("case:concept:name")["concept:name"].shift(-1)
    df["next_timestamp"] = df.groupby("case:concept:name")["time:timestamp"].shift(-1)
    edges = df.dropna(subset=["next_activity"]).copy()
    edges["wait_seconds"] = (edges["next_timestamp"] - edges["time:timestamp"]).dt.total_seconds()
    edges = edges[edges["wait_seconds"] >= 0]

    stats = (
        edges.groupby(["concept:name", "next_activity"])["wait_seconds"]
        .agg(median="median", mean="mean", count="count")
        .reset_index()
    )
    stats["median_hours"] = stats["median"] / SECONDS_PER_HOUR
    stats["median_days"] = stats["median"] / SECONDS_PER_DAY
    stats["mean_hours"] = stats["mean"] / SECONDS_PER_HOUR
    stats["edge"] = stats["concept:name"] + " → " + stats["next_activity"]
    stats["edge_short"] = stats.apply(
        lambda r: short_edge(r["concept:name"], r["next_activity"]), axis=1
    )
    stats["rank_label"] = stats.apply(
        lambda r: short_edge(r["concept:name"], r["next_activity"], max_len=50), axis=1
    )
    frequent = stats[stats["count"] >= min_count].sort_values("median", ascending=False)
    return frequent if len(frequent) >= 5 else stats.sort_values("median", ascending=False)


def compute_activity_sojourn(df: pd.DataFrame, min_count: int = MIN_COUNT) -> pd.DataFrame:
    """Waiting time at an activity until the next event (activity-level bottleneck)."""
    df = df.sort_values(["case:concept:name", "time:timestamp"]).copy()
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    df["next_timestamp"] = df.groupby("case:concept:name")["time:timestamp"].shift(-1)
    df["wait_seconds"] = (df["next_timestamp"] - df["time:timestamp"]).dt.total_seconds()
    df = df.dropna(subset=["wait_seconds"])
    df = df[df["wait_seconds"] >= 0]

    stats = (
        df.groupby("concept:name")["wait_seconds"]
        .agg(median="median", mean="mean", count="count")
        .reset_index()
    )
    stats["median_hours"] = stats["median"] / SECONDS_PER_HOUR
    stats["median_days"] = stats["median"] / SECONDS_PER_DAY
    stats["activity_short"] = stats["concept:name"].map(lambda a: short_activity(a, 40))
    frequent = stats[stats["count"] >= min_count].sort_values("median", ascending=False)
    return frequent if len(frequent) >= 5 else stats.sort_values("median", ascending=False)


def _top_edges(stats: pd.DataFrame, n: int = TOP_N) -> pd.DataFrame:
    return stats.head(n).iloc[::-1].copy()


def build_combined_edges(dom: pd.DataFrame, intl: pd.DataFrame) -> pd.DataFrame:
    """Edges present in both logs — compare median wait side by side."""
    dom_key = dom.set_index("edge")[["median_hours", "median_days", "count"]].add_prefix("domestic_")
    intl_key = intl.set_index("edge")[["median_hours", "median_days", "count"]].add_prefix("international_")
    merged = dom_key.join(intl_key, how="inner")
    merged = merged.reset_index()
    merged["edge_short"] = merged["edge"].apply(lambda e: e if len(e) <= 44 else e[:41] + "…")
    merged["max_median_hours"] = merged[["domestic_median_hours", "international_median_hours"]].max(axis=1)
    return merged.sort_values("max_median_hours", ascending=False)


def _short_edge(src: str, dst: str, max_len: int = 42) -> str:
    return short_edge(src, dst, max_len)


def _rank_labels(top: pd.DataFrame, label_col: str) -> list[str]:
    return [f"{i + 1}. {row[label_col]}" for i, (_, row) in enumerate(top.iterrows())]


def _bar_h_plotly(
    fig,
    stats: pd.DataFrame,
    row: int,
    col: int,
    color: str,
    name: str,
    show_legend: bool,
    label_col: str = "edge_short",
    src_col: str = "concept:name",
    dst_col: str = "next_activity",
):
    top = _top_edges(stats).reset_index(drop=True)
    ranks = _rank_labels(top, label_col)
    hovers = []
    for _, r in top.iterrows():
        if src_col == dst_col and src_col in top.columns:
            hovers.append(
                f"<b>{r[src_col]}</b><br>Median sojourn: {r['median_hours']:.1f} h"
                f"<br>Cases: {int(r['count']):,}"
            )
        elif src_col in top.columns and dst_col in top.columns:
            hovers.append(format_hover_edge(r[src_col], r[dst_col], r["median_hours"], int(r["count"])))
        else:
            hovers.append(f"Median: {r['median_hours']:.1f} h")
    fig.add_trace(
        go.Bar(
            y=ranks,
            x=top["median_hours"],
            orientation="h",
            name=name,
            marker_color=color,
            hovertext=hovers,
            hoverinfo="text",
            showlegend=show_legend,
        ),
        row=row,
        col=col,
    )
    fig.update_yaxes(autorange="reversed", tickfont=dict(size=11), row=row, col=col)
    fig.update_xaxes(title_text="Median wait (hours)", gridcolor="#e2e8f0", row=row, col=col)


def build_interactive(dom_edges: pd.DataFrame, intl_edges: pd.DataFrame, combined: pd.DataFrame,
                      dom_act: pd.DataFrame, intl_act: pd.DataFrame) -> None:
    titles = (
        "1. Domestic — top handover bottlenecks",
        "2. Domestic — top activity sojourn times",
        "3. International — top handover bottlenecks",
        "4. International — top activity sojourn times",
        "5. Combined — shared handovers (both logs)",
        "6. Combined — shared activities (both logs)",
    )
    fig = make_subplots(
        rows=6,
        cols=1,
        subplot_titles=titles,
        specs=[[{"type": "bar"}]] * 6,
        vertical_spacing=0.06,
    )

    _bar_h_plotly(fig, dom_edges, 1, 1, COLORS["Domestic"], "Domestic handovers", True)
    _bar_h_plotly(fig, dom_act.rename(columns={"activity_short": "edge_short"}), 2, 1, COLORS["Domestic"],
                  "Domestic activities", False, label_col="edge_short", src_col="concept:name", dst_col="concept:name")
    _bar_h_plotly(fig, intl_edges, 3, 1, COLORS["International"], "International handovers", True)
    _bar_h_plotly(fig, intl_act.rename(columns={"activity_short": "edge_short"}), 4, 1, COLORS["International"],
                  "International activities", False, label_col="edge_short", src_col="concept:name", dst_col="concept:name")

    # Combined handovers — grouped bars, ranked labels from domestic sort
    combined_top = combined.head(min(TOP_N, len(combined))).iloc[::-1].reset_index(drop=True)
    combined_ranks = [f"{i + 1}. {short_edge(e.split(' → ')[0], e.split(' → ')[1], 45)}" if " → " in e else f"{i + 1}. {e[:45]}"
                      for i, e in enumerate(combined_top["edge"])]
    combined_hovers = [
        f"<b>{row['edge']}</b><br>Domestic: {row['domestic_median_hours']:.1f} h (n={int(row['domestic_count']):,})"
        f"<br>International: {row['international_median_hours']:.1f} h (n={int(row['international_count']):,})"
        for _, row in combined_top.iterrows()
    ]
    fig.add_trace(
        go.Bar(
            y=combined_ranks,
            x=combined_top["domestic_median_hours"],
            orientation="h",
            name="Domestic",
            marker_color=COLORS["Domestic"],
            hovertext=combined_hovers,
            hoverinfo="text",
        ),
        row=5, col=1,
    )
    fig.add_trace(
        go.Bar(
            y=combined_ranks,
            x=combined_top["international_median_hours"],
            orientation="h",
            name="International",
            marker_color=COLORS["International"],
            hovertext=combined_hovers,
            hoverinfo="text",
        ),
        row=5, col=1,
    )

    shared_acts = (
        dom_act.set_index("concept:name")[["median_hours", "count"]]
        .join(intl_act.set_index("concept:name")[["median_hours", "count"]], lsuffix="_dom", rsuffix="_intl", how="inner")
        .reset_index()
    )
    shared_acts["max_h"] = shared_acts[["median_hours_dom", "median_hours_intl"]].max(axis=1)
    shared_acts = shared_acts.sort_values("max_h", ascending=False).head(TOP_N).iloc[::-1].reset_index(drop=True)
    act_ranks = [f"{i + 1}. {short_activity(row['concept:name'], 45)}" for i, (_, row) in enumerate(shared_acts.iterrows())]
    act_hovers = [
        f"<b>{row['concept:name']}</b><br>Domestic: {row['median_hours_dom']:.1f} h"
        f"<br>International: {row['median_hours_intl']:.1f} h"
        for _, row in shared_acts.iterrows()
    ]
    fig.add_trace(
        go.Bar(y=act_ranks, x=shared_acts["median_hours_dom"], orientation="h",
               name="Domestic", marker_color=COLORS["Domestic"], hovertext=act_hovers, hoverinfo="text", showlegend=False),
        row=6, col=1,
    )
    fig.add_trace(
        go.Bar(y=act_ranks, x=shared_acts["median_hours_intl"], orientation="h",
               name="International", marker_color=COLORS["International"], hovertext=act_hovers, hoverinfo="text", showlegend=False),
        row=6, col=1,
    )

    fig.update_layout(
        **LAYOUT_DEFAULTS,
        title=dict(text="Bottleneck Analysis — Domestic, International & Combined", x=0.02, xanchor="left", font=dict(size=18)),
        barmode="group",
        height=2200,
        template="plotly_white",
        margin=dict(l=280, r=50, t=100, b=50),
    )
    apply_subplot_titles(fig, titles)

    for r in range(1, 7):
        fig.update_yaxes(autorange="reversed", tickfont=dict(size=11), row=r, col=1)
        fig.update_xaxes(title_text="Median wait (hours)", gridcolor="#e2e8f0", row=r, col=1)

    fig.write_html(
        str(OUTPUT / "bottlenecks_dashboard.html"),
        include_plotlyjs="cdn",
        config={"displayModeBar": True, "responsive": True},
    )


def _matplotlib_h_bar(ax, stats: pd.DataFrame, title: str, color: str):
    top = _top_edges(stats)
    ax.barh(range(len(top)), top["median_hours"], color=color, alpha=0.85)
    ax.set_yticks(range(len(top)))
    ax.set_yticklabels(top["edge_short"], fontsize=7)
    ax.set_xlabel("Median wait (hours)")
    ax.set_title(title)
    for i, (h, c) in enumerate(zip(top["median_hours"], top["count"])):
        ax.text(h + 1, i, f"n={int(c):,}", va="center", fontsize=6)


def build_static(dom_edges: pd.DataFrame, intl_edges: pd.DataFrame, combined: pd.DataFrame) -> None:
    plt.rcParams.update({"figure.dpi": 150, "font.size": 9})

    fig, ax = plt.subplots(figsize=(11, 8))
    _matplotlib_h_bar(ax, dom_edges, "Domestic — Top handover bottlenecks", COLORS["Domestic"])
    fig.tight_layout()
    fig.savefig(OUTPUT / "bottlenecks_domestic.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 8))
    _matplotlib_h_bar(ax, intl_edges, "International — Top handover bottlenecks", COLORS["International"])
    fig.tight_layout()
    fig.savefig(OUTPUT / "bottlenecks_international.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(12, 8))
    top = combined.head(TOP_N).iloc[::-1]
    y = range(len(top))
    height = 0.35
    ax.barh([i - height / 2 for i in y], top["domestic_median_hours"], height=height,
            label="Domestic", color=COLORS["Domestic"], alpha=0.85)
    ax.barh([i + height / 2 for i in y], top["international_median_hours"], height=height,
            label="International", color=COLORS["International"], alpha=0.85)
    ax.set_yticks(list(y))
    ax.set_yticklabels(top["edge_short"], fontsize=7)
    ax.set_xlabel("Median wait (hours)")
    ax.set_title("Combined — Shared handover bottlenecks (present in both logs)")
    ax.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(OUTPUT / "bottlenecks_combined.png")
    plt.close(fig)


def main():
    print("Loading logs...")
    dom_df = read_xes(DOMESTIC)
    intl_df = read_xes(INTERNATIONAL)

    print("Computing bottlenecks...")
    dom_edges = compute_edge_bottlenecks(dom_df)
    intl_edges = compute_edge_bottlenecks(intl_df)
    dom_act = compute_activity_sojourn(dom_df)
    intl_act = compute_activity_sojourn(intl_df)
    combined = build_combined_edges(dom_edges, intl_edges)

    dom_edges.to_csv(OUTPUT / "bottleneck_edges_domestic.csv", index=False)
    intl_edges.to_csv(OUTPUT / "bottleneck_edges_international.csv", index=False)
    combined.to_csv(OUTPUT / "bottleneck_edges_combined.csv", index=False)

    print("Building interactive dashboard...")
    build_interactive(dom_edges, intl_edges, combined, dom_act, intl_act)

    print("Building static figures...")
    build_static(dom_edges, intl_edges, combined)

    print(f"Interactive: {OUTPUT / 'bottlenecks_dashboard.html'}")
    print(f"Domestic:    {OUTPUT / 'bottlenecks_domestic.png'}")
    print(f"Intl:        {OUTPUT / 'bottlenecks_international.png'}")
    print(f"Combined:    {OUTPUT / 'bottlenecks_combined.png'}")
    print(f"Shared edges in both logs: {len(combined)}")
    print("Done.")


if __name__ == "__main__":
    main()
