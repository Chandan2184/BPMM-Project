"""
BPI Challenge 2020 — Domestic & International Declarations analysis.
Generates analysis_results.json used to build ANALYSIS.md.
"""

from __future__ import annotations

import json
import statistics
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

import pandas as pd

BASE = Path(__file__).parent
DOMESTIC = BASE / "DomesticDeclarations.xes"
INTERNATIONAL = BASE / "InternationalDeclarations.xes"
OUTPUT = BASE / "analysis_results.json"

SUBMITTED = "Declaration SUBMITTED by EMPLOYEE"
PAYMENT_HANDLED = "Payment Handled"
REQUEST_PAYMENT = "Request Payment"
END_TRIP = "End trip"
START_TRIP = "Start trip"
PERMIT_SUBMITTED = "Permit SUBMITTED by EMPLOYEE"
PERMIT_FINAL = "Permit FINAL_APPROVED by SUPERVISOR"
PERMIT_FINAL_DIR = "Permit FINAL_APPROVED by DIRECTOR"
REJECTED_LATE = "Declaration REJECTED by MISSING"
MANDATED = "Declaration SUBMITTED by MANDATED"


def _local_tag(elem: ET.Element) -> str:
    tag = elem.tag
    return tag.split("}", 1)[1] if tag.startswith("{") else tag


def _parse_attr_value(elem: ET.Element):
    tag = _local_tag(elem)
    raw = elem.get("value")
    if tag == "float":
        return float(raw)
    if tag == "int":
        return int(raw)
    return raw


def read_xes(path: Path) -> pd.DataFrame:
    """Parse XES 1.0 into an event log DataFrame (pm4py-compatible columns)."""
    rows: list[dict] = []
    case_attrs: dict = {}
    event_row: dict = {}
    in_trace = False
    in_event = False

    for event, elem in ET.iterparse(path, events=("start", "end")):
        tag = _local_tag(elem)

        if event == "start":
            if tag == "trace":
                case_attrs = {}
                in_trace = True
            elif tag == "event" and in_trace:
                event_row = dict(case_attrs)
                in_event = True
        elif event == "end":
            if tag in {"string", "date", "float", "int"}:
                key = elem.get("key")
                if key:
                    value = _parse_attr_value(elem)
                    if in_event:
                        event_row[key] = value
                    elif in_trace:
                        case_attrs[f"case:{key}"] = value
            elif tag == "event" and in_event:
                case_name = case_attrs.get("case:concept:name") or case_attrs.get("case:id")
                event_row["case:concept:name"] = case_name
                rows.append(event_row)
                in_event = False
                elem.clear()
            elif tag == "trace":
                in_trace = False
                elem.clear()

    return pd.DataFrame(rows)


def fmt_td(seconds: float | None) -> str:
    if seconds is None:
        return "N/A"
    td = timedelta(seconds=seconds)
    days = td.days
    hours, rem = divmod(td.seconds, 3600)
    minutes, _ = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes or not parts:
        parts.append(f"{minutes}m")
    return " ".join(parts)


def stats(values: list[float]) -> dict:
    if not values:
        return {
            "count": 0,
            "mean": None,
            "median": None,
            "std": None,
            "min": None,
            "max": None,
            "p75": None,
            "p90": None,
        }
    s = sorted(values)
    n = len(s)
    return {
        "count": n,
        "mean": statistics.mean(s),
        "median": statistics.median(s),
        "std": statistics.stdev(s) if n > 1 else 0.0,
        "min": s[0],
        "max": s[-1],
        "p75": s[int(0.75 * (n - 1))],
        "p90": s[int(0.90 * (n - 1))],
    }


def stats_fmt(values: list[float]) -> dict:
    raw = stats(values)
    formatted = {
        k: (fmt_td(v) if k != "count" and v is not None else v)
        for k, v in raw.items()
    }
    formatted["raw"] = raw
    return formatted


def first_ts(names: list[str], ts: list[pd.Timestamp], activity: str) -> pd.Timestamp | None:
    for n, t in zip(names, ts):
        if n == activity:
            return t
    return None


def transition_duration(names: list[str], ts: list[pd.Timestamp], from_act: str, to_act: str) -> float | None:
    start = None
    for n, t in zip(names, ts):
        if start is None:
            if n == from_act:
                start = t
        elif n == to_act:
            return (t - start).total_seconds()
    return None


def activity_sojourn(names: list[str], ts: list[pd.Timestamp]) -> list[tuple[str, float]]:
    out = []
    for i in range(len(names) - 1):
        out.append((names[i], (ts[i + 1] - ts[i]).total_seconds()))
    return out


def case_value(row: pd.Series, key: str, default=None):
    col = f"case:{key}" if not key.startswith("case:") else key
    if col in row.index and pd.notna(row[col]):
        return row[col]
    return default


def analyze_log(df: pd.DataFrame, log_type: str) -> dict:
    df = df.sort_values(["case:concept:name", "time:timestamp"]).copy()
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)

    case_ids = df["case:concept:name"].unique()
    n_cases = len(case_ids)
    n_events = len(df)
    activities = Counter(df["concept:name"])

    sub_to_pay: list[float] = []
    sub_to_req: list[float] = []
    req_to_pay: list[float] = []
    case_durations: list[float] = []
    sojourn_buckets: dict[str, list[float]] = defaultdict(list)
    rejected_cases = 0
    never_approved = 0
    rejection_by_type = Counter()
    preapprover_over_7d = 0
    double_payment = 0
    mandated = 0
    employee_sub = 0
    late_reject_total = 0
    late_reject_resubmit = 0
    corrections = 0
    on_project = 0
    permit_issues = {
        "no_permit_id": 0,
        "no_permit_approval_before_declaration": 0,
        "permit_not_approved": 0,
    }
    permit_transition_buckets: dict[str, list[float]] = defaultdict(list)
    cluster_throughput: dict[str, list[float]] = defaultdict(list)
    amounts: list[float] = []

    cluster_key = "case:BudgetNumber" if log_type == "domestic" else "case:Permit OrganizationalEntity"

    for case_id, group in df.groupby("case:concept:name", sort=False):
        names = group["concept:name"].tolist()
        ts = group["time:timestamp"].tolist()
        row0 = group.iloc[0]

        if len(names) >= 2:
            case_durations.append((ts[-1] - ts[0]).total_seconds())

        for pair, bucket in [
            ((SUBMITTED, PAYMENT_HANDLED), sub_to_pay),
            ((SUBMITTED, REQUEST_PAYMENT), sub_to_req),
            ((REQUEST_PAYMENT, PAYMENT_HANDLED), req_to_pay),
        ]:
            d = transition_duration(names, ts, pair[0], pair[1])
            if d is not None:
                bucket.append(d)

        for act, dur in activity_sojourn(names, ts):
            sojourn_buckets[act].append(dur)

        rejects = [n for n in names if "REJECTED" in n]
        if rejects:
            rejected_cases += 1
            rejection_by_type.update(rejects)

        has_final = any(
            "FINAL_APPROVED" in n or ("APPROVED" in n and "REJECTED" not in n)
            for n in names
            if "Declaration" in n
        )
        has_payment = PAYMENT_HANDLED in names
        if not has_payment and not has_final and SUBMITTED in names:
            never_approved += 1

        if names.count(PAYMENT_HANDLED) > 1:
            double_payment += 1
        if MANDATED in names:
            mandated += 1
        if SUBMITTED in names:
            employee_sub += 1
        if REJECTED_LATE in names:
            late_reject_total += 1
            if names.count(SUBMITTED) > 1:
                late_reject_resubmit += 1

        amt = case_value(row0, "Amount")
        if amt is not None:
            amounts.append(float(amt))

        if log_type == "international":
            orig = case_value(row0, "OriginalAmount")
            adj = case_value(row0, "AdjustedAmount")
            req_amt = case_value(row0, "RequestedAmount")
            if orig is not None and adj is not None and abs(float(orig) - float(adj)) > 1e-6:
                corrections += 1
            elif req_amt is not None and amt is not None and abs(float(req_amt) - float(amt)) > 1e-6:
                corrections += 1

            proj = case_value(row0, "Permit ProjectNumber")
            if proj and proj != "UNKNOWN":
                on_project += 1

            pid = case_value(row0, "Permit ID") or case_value(row0, "Permit id")
            if not pid or pid == "UNKNOWN":
                permit_issues["no_permit_id"] += 1

            permit_ok = any("Permit FINAL_APPROVED" in n or "Permit APPROVED" in n for n in names)
            if not permit_ok and SUBMITTED in names:
                permit_issues["permit_not_approved"] += 1

            if permit_ok and SUBMITTED in names:
                decl_sub = first_ts(names, ts, SUBMITTED)
                permit_approval_time = None
                for n, t in zip(names, ts):
                    if "Permit FINAL_APPROVED" in n or "Permit APPROVED" in n:
                        permit_approval_time = t
                if permit_approval_time and decl_sub and decl_sub < permit_approval_time:
                    permit_issues["no_permit_approval_before_declaration"] += 1

            for a, b in [
                (START_TRIP, PERMIT_SUBMITTED),
                (PERMIT_SUBMITTED, PERMIT_FINAL),
                (PERMIT_SUBMITTED, PERMIT_FINAL_DIR),
                (END_TRIP, SUBMITTED),
                (PERMIT_SUBMITTED, SUBMITTED),
            ]:
                d = transition_duration(names, ts, a, b)
                if d is not None:
                    permit_transition_buckets[f"{a} -> {b}"].append(d)

        for i, n in enumerate(names):
            if "PRE_APPROVER" in n and "APPROVED" in n and i + 1 < len(names):
                dur = (ts[i + 1] - ts[i]).total_seconds()
                if dur > 7 * 86400:
                    preapprover_over_7d += 1

        cluster = case_value(row0, cluster_key.replace("case:", ""), "UNKNOWN")
        d = transition_duration(names, ts, SUBMITTED, PAYMENT_HANDLED)
        if d is not None:
            cluster_throughput[str(cluster)].append(d)

    sojourn = {act: stats_fmt(vals) for act, vals in sojourn_buckets.items()}
    bottlenecks = sorted(
        [
            {"activity": act, **data["raw"]}
            for act, data in sojourn.items()
            if data["raw"]["median"] is not None and data["raw"]["median"] >= 86400
        ],
        key=lambda x: x["median"],
        reverse=True,
    )

    cluster_summary = []
    for cluster, durs in cluster_throughput.items():
        if len(durs) >= 10:
            cluster_summary.append({"cluster": cluster, "cases": len(durs), **stats(durs)})
    cluster_summary.sort(key=lambda x: x["mean"], reverse=True)

    paid = sum(1 for _, g in df.groupby("case:concept:name") if PAYMENT_HANDLED in g["concept:name"].values)
    saved_only = sum(
        1
        for _, g in df.groupby("case:concept:name")
        if "Declaration SAVED by EMPLOYEE" in g["concept:name"].values and SUBMITTED not in g["concept:name"].values
    )

    permit_transitions = {k: stats_fmt(v) for k, v in permit_transition_buckets.items()} if log_type == "international" else {}

    return {
        "log_type": log_type,
        "overview": {
            "cases": n_cases,
            "events": n_events,
            "unique_activities": len(activities),
            "activity_counts": dict(activities.most_common()),
            "paid_cases": paid,
            "saved_not_submitted": saved_only,
            "amount_stats": stats(amounts) if amounts else {},
        },
        "q1_submission_to_payment": stats_fmt(sub_to_pay),
        "q1_submission_to_request_payment": stats_fmt(sub_to_req),
        "q1_request_to_payment": stats_fmt(req_to_pay),
        "q1_case_duration": stats_fmt(case_durations),
        "q4_step_sojourn": {
            k: {"median": v["median"], "mean": v["mean"], "count": v["count"]}
            for k, v in sorted(
                sojourn.items(),
                key=lambda item: item[1]["raw"]["median"] or 0,
                reverse=True,
            )
        },
        "q5_bottlenecks_median_ge_1day": [
            {
                "activity": b["activity"],
                "median": fmt_td(b["median"]),
                "mean": fmt_td(b["mean"]),
                "count": b["count"],
            }
            for b in bottlenecks
        ],
        "q6_permit_transitions": permit_transitions,
        "q7_rejections": {
            "cases_with_any_rejection": rejected_cases,
            "rejection_event_counts": dict(rejection_by_type.most_common()),
            "never_approved_unpaid": never_approved,
            "rejection_rate_pct": round(100 * rejected_cases / n_cases, 2) if n_cases else 0,
        },
        "q8_on_project": on_project if log_type == "international" else "N/A (domestic log has no project attribute)",
        "q9_corrections": corrections if log_type == "international" else "N/A (no OriginalAmount/AdjustedAmount in domestic log)",
        "q10_double_payments": double_payment,
        "q11_permit_conformance": permit_issues if log_type == "international" else "N/A",
        "q12_submission_actor": {
            "employee_submitted": employee_sub,
            "mandated_submitted": mandated,
            "mandated_pct": round(100 * mandated / n_cases, 2) if n_cases else 0,
        },
        "q13_late_submission": {
            "rejected_by_missing_events": late_reject_total,
            "resubmitted_after_missing_rejection": late_reject_resubmit,
        },
        "q14_cluster_top10_slowest": [
            {
                "cluster": c["cluster"],
                "cases": c["cases"],
                "mean": fmt_td(c["mean"]),
                "median": fmt_td(c["median"]),
            }
            for c in cluster_summary[:10]
        ],
        "q15_preapprover_over_7days": preapprover_over_7d,
    }


def main():
    print("Loading domestic log...")
    domestic = read_xes(DOMESTIC)
    print("Loading international log...")
    international = read_xes(INTERNATIONAL)

    print("Analyzing domestic...")
    domestic_results = analyze_log(domestic, "domestic")
    print("Analyzing international...")
    international_results = analyze_log(international, "international")

    results = {
        "domestic": domestic_results,
        "international": international_results,
        "q2_comparison": {},
    }

    d_mean = domestic_results["q1_submission_to_payment"]["raw"]["mean"]
    i_mean = international_results["q1_submission_to_payment"]["raw"]["mean"]
    d_med = domestic_results["q1_submission_to_payment"]["raw"]["median"]
    i_med = international_results["q1_submission_to_payment"]["raw"]["median"]
    results["q2_comparison"] = {
        "domestic_mean_submission_to_payment": fmt_td(d_mean),
        "international_mean_submission_to_payment": fmt_td(i_mean),
        "domestic_median_submission_to_payment": fmt_td(d_med),
        "international_median_submission_to_payment": fmt_td(i_med),
        "international_slower_by_mean": fmt_td(i_mean - d_mean) if d_mean and i_mean else "N/A",
        "international_slower_by_median": fmt_td(i_med - d_med) if d_med and i_med else "N/A",
    }

    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"Wrote {OUTPUT}")
    print(json.dumps(results["q2_comparison"], indent=2))


if __name__ == "__main__":
    main()
