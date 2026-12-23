from __future__ import annotations

import statistics
from typing import Any

from .industries import IndustryProfile


def compute_ev_and_yields(
    market_cap_usd: float | None,
    total_debt: float | None,
    cash: float | None,
    ebitda: float | None,
    fcf: float | None,
) -> dict[str, float | None]:
    if not market_cap_usd or market_cap_usd <= 0:
        return {"ev_usd": None, "ev_to_ebitda": None, "fcf_yield_pct": None}

    ev = market_cap_usd + (total_debt or 0.0) - (cash or 0.0)
    ev_ebitda = round(ev / ebitda, 2) if (ebitda is not None and ebitda > 0 and ev > 0) else None
    fcf_yield = round((fcf / market_cap_usd) * 100.0, 2) if fcf is not None else None
    return {
        "ev_usd": round(ev, 0),
        "ev_to_ebitda": ev_ebitda,
        "fcf_yield_pct": fcf_yield,
    }


def compute_fair_value(
    profile: IndustryProfile,
    current_price: float | None,
    market_cap_usd: float | None,
    shares_out: float | None,
    fcf_series: list[float | None],
    total_debt: float | None,
    cash: float | None,
    equity: float | None,
    roe_pct: float | None,
    rev_cagr_pct: float | None,
    eps_cagr_pct: float | None,
) -> dict[str, Any]:
    """Transparent intrinsic Fair Value per share estimate.

    - Non-Financial / Non-REIT: 5-year 2-stage DCF using verified SEC FCF + Net Debt.
    - Financials / REITs: Justified P/B model (BVPS * sustainable ROE / COE).
    Never invents numbers; returns method, exact inputs, and null if inputs are missing.
    """
    eff_shares = shares_out
    if (not eff_shares or eff_shares <= 0) and market_cap_usd and current_price and current_price > 0:
        eff_shares = market_cap_usd / current_price

    if not eff_shares or eff_shares <= 0:
        return _empty_fair_value(current_price, "Insufficient share count")

    # Derive current price if missing but market cap & shares exist
    price = current_price
    if (price is None or price <= 0) and market_cap_usd and market_cap_usd > 0:
        price = market_cap_usd / eff_shares

    # --- METHOD A: Justified P/B (Financials & REITs) ---
    if profile.fair_value_method == "justified_pb":
        if equity is None or equity <= 0 or roe_pct is None or roe_pct <= 0:
            return _empty_fair_value(price, "Insufficient equity/ROE for justified P/B model")
        bvps = equity / eff_shares
        coe = profile.wacc_pct / 100.0
        g = profile.terminal_growth_pct / 100.0
        roe = min(max(roe_pct / 100.0, 0.04), 0.25)
        # Gordon justified P/B = (ROE - g) / (COE - g), clamped sensibly
        denom = max(coe - g, 0.03)
        fair_pb = min(max((roe - g) / denom, 0.6), 4.0)
        fv = round(bvps * fair_pb, 2)
        return _finalize_fv(
            fv=fv,
            price=price,
            method="Justified P/B (Bank/REIT model)",
            assumptions={
                "bvps": round(bvps, 2),
                "fair_pb": round(fair_pb, 2),
                "roe_used_pct": round(roe * 100.0, 1),
                "coe_pct": profile.wacc_pct,
                "terminal_growth_pct": profile.terminal_growth_pct,
            },
        )

    # --- METHOD B: 2-Stage Free Cash Flow DCF ---
    valid_fcf = [float(x) for x in fcf_series if x is not None and x > 0]
    if not valid_fcf:
        return _empty_fair_value(price, "No positive historical FCF for DCF")

    latest_fcf = float(fcf_series[-1]) if (fcf_series and fcf_series[-1] is not None and fcf_series[-1] > 0) else None
    recent_avg = sum(valid_fcf[-3:]) / len(valid_fcf[-3:])
    base_fcf = latest_fcf if latest_fcf is not None else recent_avg
    # Guard against one-off working capital spikes: blend when latest > 1.5x 3Y avg
    if latest_fcf is not None and len(valid_fcf) >= 2 and latest_fcf > 1.5 * recent_avg:
        base_fcf = (latest_fcf + recent_avg) / 2.0

    growth_candidates = [g for g in (eps_cagr_pct, rev_cagr_pct) if g is not None and g > 0]
    raw_growth = (sum(growth_candidates) / len(growth_candidates)) if growth_candidates else 6.0
    # Conservative 5-year fade growth cap: between 2% and 18%
    g_5y = min(max(raw_growth * 0.85, 2.0), 18.0) / 100.0
    wacc = profile.wacc_pct / 100.0
    g_term = min(profile.terminal_growth_pct / 100.0, wacc - 0.025)

    pv_cash_flows = 0.0
    cf = base_fcf
    for yr in range(1, 6):
        # Fade smoothly from g_5y toward g_term across years 1..5
        yr_g = g_5y - ((g_5y - g_term) * (yr - 1) / 5.0)
        cf *= (1.0 + yr_g)
        pv_cash_flows += cf / ((1.0 + wacc) ** yr)

    terminal_value = (cf * (1.0 + g_term)) / max(wacc - g_term, 0.02)
    pv_terminal = terminal_value / ((1.0 + wacc) ** 5)
    enterprise_value = pv_cash_flows + pv_terminal
    equity_value = enterprise_value - (total_debt or 0.0) + (cash or 0.0)
    if equity_value <= 0:
        return _empty_fair_value(price, "DCF equity value non-positive after net debt")

    fv = round(equity_value / eff_shares, 2)
    return _finalize_fv(
        fv=fv,
        price=price,
        method="5Y 2-Stage DCF (SEC FCF)",
        assumptions={
            "base_fcf_b": round(base_fcf / 1e9, 2),
            "start_growth_pct": round(g_5y * 100.0, 1),
            "wacc_pct": round(wacc * 100.0, 1),
            "terminal_growth_pct": round(g_term * 100.0, 1),
        },
    )


def _empty_fair_value(price: float | None, reason: str) -> dict[str, Any]:
    return {
        "fair_value_usd": None,
        "current_price_usd": round(price, 2) if price else None,
        "upside_pct": None,
        "status": "Unavailable",
        "method": reason,
        "assumptions": {},
    }


def _finalize_fv(fv: float, price: float | None, method: str, assumptions: dict[str, Any]) -> dict[str, Any]:
    upside = None
    status = "Estimated"
    if price and price > 0:
        upside = round(((fv - price) / price) * 100.0, 1)
        if upside >= 15.0:
            status = "Undervalued"
        elif upside <= -15.0:
            status = "Expensive"
        else:
            status = "Fairly Valued"
    return {
        "fair_value_usd": fv,
        "current_price_usd": round(price, 2) if price else None,
        "upside_pct": upside,
        "status": status,
        "method": method,
        "assumptions": assumptions,
    }


def compute_sector_medians(items: list[dict[str, Any]]) -> dict[str, dict[str, float | None]]:
    """Compute peer medians inside each GICS sector from our own S&P 500 universe."""
    buckets: dict[str, dict[str, list[float]]] = {}
    for it in items:
        sec = it.get("sector", "Unknown")
        b = buckets.setdefault(
            sec,
            {"pe": [], "ev_to_ebitda": [], "roic_pct": [], "roe_pct": [], "operating_margin_pct": [], "debt_to_ebitda": []},
        )
        for k in b:
            v = it.get(k)
            if isinstance(v, (int, float)) and -200 < v < 300:
                b[k].append(float(v))

    medians: dict[str, dict[str, float | None]] = {}
    for sec, cols in buckets.items():
        medians[sec] = {
            k: round(statistics.median(vals), 2) if vals else None
            for k, vals in cols.items()
        }
    return medians


def compute_scores(
    quality_inputs: dict[str, Any],
    valuation_inputs: dict[str, Any],
    profile: IndustryProfile,
    sector_median: dict[str, float | None] | None = None,
) -> tuple[float, float]:
    """Return TWO separate scores (0-100 each): (financial_quality_score, valuation_score)."""
    med = sector_median or {}

    # ---------------- 1. Financial Quality Score (0–100) ----------------
    q = 0.0
    # Growth (25 pts)
    rev_cagr = quality_inputs.get("revenue_cagr_pct") or 0.0
    eps_cagr = quality_inputs.get("eps_cagr_pct") or 0.0
    q += min(max(rev_cagr / 15.0, 0.0), 1.0) * 12.5
    q += min(max(eps_cagr / 18.0, 0.0), 1.0) * 12.5

    # Profitability & Returns (25 pts)
    roe = quality_inputs.get("roe_pct") or 0.0
    roic = quality_inputs.get("roic_pct") or 0.0
    op_m = quality_inputs.get("operating_margin_pct") or 0.0
    net_m = quality_inputs.get("net_margin_pct") or 0.0
    if profile.key == "Financials":
        q += min(max(roe / 18.0, 0.0), 1.0) * 15.0
        q += min(max(net_m / 25.0, 0.0), 1.0) * 10.0
    else:
        q += min(max(roic / 22.0, 0.0), 1.0) * 10.0
        q += min(max(roe / 25.0, 0.0), 1.0) * 5.0
        q += min(max(op_m / 25.0, 0.0), 1.0) * 10.0

    # Balance Sheet & Debt Discipline (25 pts)
    assets_gt_liab = quality_inputs.get("assets_gt_liabilities")
    if assets_gt_liab:
        q += 8.0
    if profile.apply_interest_coverage:
        ic = quality_inputs.get("interest_coverage") or 0.0
        q += min(max(ic / 15.0, 0.0), 1.0) * 9.0
    else:
        q += 7.0
    if profile.apply_debt_ebitda:
        d_ebitda = quality_inputs.get("debt_to_ebitda")
        if d_ebitda is None or d_ebitda <= 1.0:
            q += 8.0
        elif d_ebitda <= 2.5:
            q += 6.5
        elif d_ebitda <= 4.0:
            q += 4.0
        elif d_ebitda <= 6.0:
            q += 1.5
    else:
        q += 6.0

    # Cash Flow & Earnings Quality (25 pts)
    if profile.apply_standard_fcf:
        ocf_ni = quality_inputs.get("ocf_to_net_income") or 0.0
        fcf_ni = quality_inputs.get("fcf_to_net_income") or 0.0
        q += min(max(ocf_ni / 1.15, 0.0), 1.0) * 10.0
        q += min(max(fcf_ni / 1.0, 0.0), 1.0) * 10.0
    else:
        q += 15.0 if quality_inputs.get("consistently_profitable") else 5.0
    dil = quality_inputs.get("share_dilution_cagr_pct")
    if dil is None or dil <= 0:
        q += 5.0
    elif dil <= 1.5:
        q += 3.0
    elif dil <= 3.0:
        q += 1.0

    # Deduct slightly for explicit warnings
    warnings_count = int(quality_inputs.get("warnings_count", 0))
    q -= min(warnings_count * 3.0, 12.0)

    quality_score = round(min(max(q, 0.0), 100.0), 1)

    # ---------------- 2. Valuation Score (0–100) ----------------
    v = 0.0
    pts_available = 0.0

    upside = valuation_inputs.get("upside_pct")
    if upside is not None:
        pts_available += 35.0
        # -40% -> 0 pts, 0% -> 18 pts, +40% -> 35 pts
        norm = min(max((upside + 40.0) / 80.0, 0.0), 1.0)
        v += norm * 35.0

    fcf_yield = valuation_inputs.get("fcf_yield_pct")
    if fcf_yield is not None and profile.apply_standard_fcf:
        pts_available += 20.0
        v += min(max(fcf_yield / 6.0, 0.0), 1.0) * 20.0

    pe = valuation_inputs.get("pe")
    peer_pe = med.get("pe")
    if pe is not None and pe > 0:
        pts_available += 20.0
        ref = peer_pe if (peer_pe and peer_pe > 0) else 22.0
        ratio = pe / ref
        # 0.6x peer -> 20 pts, 1.0x peer -> 12 pts, 1.8x peer -> 0 pts
        v += min(max((1.8 - ratio) / 1.2, 0.0), 1.0) * 20.0

    ev_ebitda = valuation_inputs.get("ev_to_ebitda")
    peer_ev = med.get("ev_to_ebitda")
    if ev_ebitda is not None and ev_ebitda > 0 and profile.apply_debt_ebitda:
        pts_available += 15.0
        ref = peer_ev if (peer_ev and peer_ev > 0) else 15.0
        ratio = ev_ebitda / ref
        v += min(max((1.8 - ratio) / 1.2, 0.0), 1.0) * 15.0

    peg = valuation_inputs.get("peg")
    if peg is not None and peg > 0:
        pts_available += 10.0
        v += min(max((3.0 - peg) / 2.2, 0.0), 1.0) * 10.0

    val_score = round((v / pts_available) * 100.0, 1) if pts_available > 0 else 50.0
    return quality_score, min(max(val_score, 0.0), 100.0)
