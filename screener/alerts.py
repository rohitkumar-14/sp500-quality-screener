from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import HISTORY_DIR


def load_previous_report(current_run_date: str, history_dir: Path = HISTORY_DIR) -> dict[str, Any] | None:
    if not history_dir.exists():
        return None
    files = sorted(history_dir.glob("*.json"), reverse=True)
    for f in files:
        if f.stem < current_run_date:
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
    return None


def compute_weekly_changes(current_report: dict[str, Any], prev_report: dict[str, Any] | None) -> dict[str, Any]:
    """Compare current run vs previous run to flag new, removed, and materially changed stocks."""
    curr_picks = {p["ticker"]: p for p in current_report.get("picks", [])}
    if not prev_report:
        return {
            "compared_to_date": None,
            "newly_qualified": list(curr_picks.keys()),
            "removed": [],
            "material_alerts": _detect_intrinsic_alerts(curr_picks),
        }

    prev_picks = {p["ticker"]: p for p in prev_report.get("picks", [])}
    newly_qualified = sorted(set(curr_picks.keys()) - set(prev_picks.keys()))
    removed_tickers = sorted(set(prev_picks.keys()) - set(curr_picks.keys()))

    # Attach exact removal reasons when available in dropped / hard_rejected / warning lists
    reason_lookup: dict[str, list[str]] = {}
    for bucket in ("dropped_near_misses", "warnings", "hard_rejected"):
        for item in current_report.get(bucket, []) or []:
            reason_lookup[item["ticker"]] = item.get("reasons", [])

    removed = [
        {
            "ticker": t,
            "name": prev_picks[t].get("name", t),
            "reasons": reason_lookup.get(t, ["No longer met weekly screening rules"]),
        }
        for t in removed_tickers
    ]

    alerts = _detect_intrinsic_alerts(curr_picks, prev_picks)
    return {
        "compared_to_date": prev_report.get("run_date"),
        "newly_qualified": newly_qualified,
        "removed": removed,
        "material_alerts": alerts,
    }


def _detect_intrinsic_alerts(
    curr_picks: dict[str, dict[str, Any]],
    prev_picks: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    alerts: list[dict[str, str]] = []
    for t, p in curr_picks.items():
        flags = p.get("flags", {})
        notes = p.get("notes", {})
        ratios = p.get("ratios", {})
        cagr = p.get("cagr", {})
        years = p.get("years", [])
        latest = years[-1] if years else {}

        debt_chg = flags.get("debt_yoy_change_pct")
        if debt_chg is not None and debt_chg >= 15.0:
            alerts.append(
                {
                    "ticker": t,
                    "type": "Debt Increase",
                    "severity": "warning",
                    "detail": f"Debt rose {debt_chg}% YoY. Reason: {notes.get('debt_increase_reason', 'Check filing.')}",
                }
            )
        cash_chg = flags.get("cash_yoy_change_pct")
        if cash_chg is not None and cash_chg <= -20.0:
            alerts.append(
                {
                    "ticker": t,
                    "type": "Cash Decrease",
                    "severity": "warning",
                    "detail": f"Cash declined {cash_chg}% YoY. {notes.get('cash_change_reason', 'Check cash-flow breakdown.')}",
                }
            )
        if latest.get("fcf") is not None and latest["fcf"] < 0:
            alerts.append(
                {
                    "ticker": t,
                    "type": "Negative FCF",
                    "severity": "warning",
                    "detail": "Latest Free Cash Flow turned negative.",
                }
            )
        m_yoy = ratios.get("operating_margin_yoy_delta_pp")
        if m_yoy is not None and m_yoy <= -2.0:
            alerts.append(
                {
                    "ticker": t,
                    "type": "Margin Decline",
                    "severity": "warning",
                    "detail": f"Operating margin dropped {m_yoy}pp YoY.",
                }
            )
        dil = cagr.get("share_dilution_pct")
        if dil is not None and dil > 2.0:
            alerts.append(
                {
                    "ticker": t,
                    "type": "Share Dilution",
                    "severity": "warning",
                    "detail": f"Diluted share count growing {dil}%/yr.",
                }
            )

        if prev_picks and t in prev_picks:
            prev_p = prev_picks[t]
            prev_q = prev_p.get("scores", {}).get("quality")
            curr_q = p.get("scores", {}).get("quality")
            if prev_q is not None and curr_q is not None and curr_q - prev_q <= -8.0:
                alerts.append(
                    {
                        "ticker": t,
                        "type": "Quality Score Drop",
                        "severity": "warning",
                        "detail": f"Quality Score fell from {prev_q} to {curr_q}.",
                    }
                )
    return alerts
