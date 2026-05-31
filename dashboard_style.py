"""Shared Plotly layout helpers for BPMM dashboards."""

from __future__ import annotations

LAYOUT_DEFAULTS = dict(
    font=dict(family="Segoe UI, Arial, sans-serif", size=12),
    paper_bgcolor="#ffffff",
    plot_bgcolor="#f8fafc",
    legend=dict(
        orientation="h",
        yanchor="bottom",
        y=1.01,
        xanchor="left",
        x=0,
        bgcolor="rgba(255,255,255,0.9)",
        bordercolor="#e2e8f0",
        borderwidth=1,
    ),
    hoverlabel=dict(bgcolor="white", font_size=12),
)

SUBTITLE_STYLE = dict(font=dict(size=13, color="#334155"), x=0.01, xanchor="left")


def apply_subplot_titles(fig, titles: tuple[str, ...]) -> None:
    """Style subplot titles with consistent spacing."""
    for ann in fig.layout.annotations:
        if ann.text in titles:
            ann.font = dict(size=13, color="#1e293b")
            ann.y = ann.y + 0.012 if ann.y else ann.y


def short_activity(name: str, max_len: int = 36) -> str:
    s = (
        name.replace("Declaration ", "Decl. ")
        .replace("Permit ", "Perm. ")
        .replace("FINAL_APPROVED", "Final OK")
        .replace("SUBMITTED", "Submitted")
        .replace("REJECTED", "Rejected")
        .replace("APPROVED", "Approved")
        .replace(" by ADMINISTRATION", " (Admin)")
        .replace(" by SUPERVISOR", " (Supervisor)")
        .replace(" by BUDGET OWNER", " (Budget)")
        .replace(" by PRE_APPROVER", " (Pre-app)")
        .replace(" by EMPLOYEE", " (Employee)")
        .replace(" by DIRECTOR", " (Director)")
        .replace(" by MISSING", " (Missing)")
    )
    return s if len(s) <= max_len else s[: max_len - 1] + "…"


def short_edge(src: str, dst: str, max_len: int = 38) -> str:
    label = f"{short_activity(src, 18)} → {short_activity(dst, 18)}"
    return label if len(label) <= max_len else label[: max_len - 1] + "…"


def format_hover_edge(src: str, dst: str, hours: float, count: int, extra: str = "") -> str:
    lines = [
        f"<b>{src}</b>",
        f"→ {dst}",
        f"Median wait: {hours:.1f} h ({hours / 24:.1f} d)",
        f"Cases: {count:,}",
    ]
    if extra:
        lines.append(extra)
    return "<br>".join(lines)
