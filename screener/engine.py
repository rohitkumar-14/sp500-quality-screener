from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .ai_analyzer import analyze_candidate
from .config import Settings
from .edgar import EdgarClient
from .finnhub_client import FinnhubClient
from .metrics import ComputedFinancials, compute_financials
from .universe import CompanyRef, build_universe


def _check_stage1(
    fin: ComputedFinancials,
    rules: dict[str, Any],
) -> tuple[bool, list[str], bool]:
    """Strict SEC EDGAR 5-year financial check.

    Returns: (passed_stage1, fail_reasons, needs_ai_review)
    """
    reasons: list[str] = []
    needs_ai = False
    f_rules = rules["financials"]
    b_rules = rules["balance_sheet"]
    q_rules = rules["quality"]

    # 1. Revenue: 5 consecutive years growing strictly
    if not fin.revenue_all_growing:
        dips = ", ".join(f"FY{d['fy']} ({d['pct_change']}%)" for d in fin.revenue_dip_years)
        reasons.append(f"Revenue did not grow all 5 yrs ({dips or 'missing data'})")

    # 2. Net Income & EPS: strictly growing, OR at most max_allowed_dip_years slight dip <= max_reinvestment_dip_pct for AI review
    max_dip = float(f_rules.get("max_reinvestment_dip_pct", 15.0))
    max_dip_years = int(f_rules.get("max_allowed_dip_years", 1))

    if any(y.net_income is None or y.net_income <= 0 for y in fin.years):
        reasons.append("Missing or non-positive Net Income in 5Y window")
    elif len(fin.net_income_dip_years) > max_dip_years:
        dips = ", ".join(f"FY{d['fy']} ({d['pct_change']}%)" for d in fin.net_income_dip_years)
        reasons.append(f"Net Income dipped {len(fin.net_income_dip_years)}x ({dips})")
    elif len(fin.net_income_dip_years) > 0:
        worst = min(d["pct_change"] for d in fin.net_income_dip_years)
        if abs(worst) > max_dip:
            reasons.append(f"Net Income dip too deep ({worst}% > -{max_dip}% limit)")
        else:
            needs_ai = True

    if any(y.eps_diluted is None or y.eps_diluted <= 0 for y in fin.years):
        reasons.append("Missing or non-positive Diluted EPS in 5Y window")
    elif len(fin.eps_dip_years) > max_dip_years:
        dips = ", ".join(f"FY{d['fy']} ({d['pct_change']}%)" for d in fin.eps_dip_years)
        reasons.append(f"EPS dipped {len(fin.eps_dip_years)}x ({dips})")
    elif len(fin.eps_dip_years) > 0:
        worst = min(d["pct_change"] for d in fin.eps_dip_years)
        if abs(worst) > max_dip:
            reasons.append(f"EPS dip too deep ({worst}% > -{max_dip}% limit)")
        else:
            needs_ai = True

    # 3. Assets > Liabilities
    if b_rules.get("require_assets_gt_liabilities", True):
        if fin.assets_gt_liabilities is not True:
            reasons.append("Assets <= Liabilities (or missing)")

    # 4. Interest Coverage
    min_ic = float(b_rules.get("min_interest_coverage", 5.0))
    if fin.interest_coverage is None or fin.interest_coverage < min_ic:
        reasons.append(f"Interest coverage {fin.interest_coverage}x < {min_ic}x")

    # 5. Debt increase flag (approved in Stage 3 only if expansion/asset building)
    debt_tol = float(b_rules.get("debt_increase_tolerance_pct", 2.0))
    if fin.debt_increased and (fin.debt_yoy_change_pct or 0) > debt_tol:
        needs_ai = True

    # 6. Operating Cash Flow & Free Cash Flow quality
    min_ocf_ni = float(q_rules.get("min_ocf_to_net_income", 0.85))
    min_fcf_ni = float(q_rules.get("min_fcf_to_net_income", 0.70))
    latest_fcf = fin.years[-1].fcf

    if fin.ocf_to_net_income is None or fin.ocf_to_net_income < min_ocf_ni:
        reasons.append(f"OCF/Net Income {fin.ocf_to_net_income} < {min_ocf_ni}")
    if q_rules.get("require_positive_fcf", True) and (latest_fcf is None or latest_fcf <= 0):
        reasons.append("Latest Free Cash Flow is not positive")
    elif fin.fcf_to_net_income is None or fin.fcf_to_net_income < min_fcf_ni:
        reasons.append(f"FCF/Net Income {fin.fcf_to_net_income} < {min_fcf_ni}")

    # 7. Operating margin stable or expanding
    tol_pp = float(q_rules.get("operating_margin_tolerance_pp", 1.0))
    if fin.operating_margin_5y_delta_pp is None:
        reasons.append("Operating margin history missing")
    elif fin.operating_margin_5y_delta_pp < -tol_pp:
        reasons.append(f"Operating margin shrank {fin.operating_margin_5y_delta_pp}pp over 5Y")
    elif fin.operating_margin_yoy_delta_pp is not None and fin.operating_margin_yoy_delta_pp < -tol_pp * 1.5:
        reasons.append(f"Operating margin fell {fin.operating_margin_yoy_delta_pp}pp YoY")

    # 8. ROE / ROIC
    min_roe = float(q_rules.get("min_roe_pct", 15.0))
    min_roic = float(q_rules.get("min_roic_pct", 12.0))
    mode = str(q_rules.get("roe_roic_mode", "either")).lower()
    roe_ok = fin.roe_pct is not None and fin.roe_pct >= min_roe
    roic_ok = fin.roic_pct is not None and fin.roic_pct >= min_roic
    if mode == "both" and not (roe_ok and roic_ok):
        reasons.append(f"ROE ({fin.roe_pct}%) / ROIC ({fin.roic_pct}%) below required {min_roe}%/{min_roic}%")
    elif mode != "both" and not (roe_ok or roic_ok):
        reasons.append(f"ROE ({fin.roe_pct}%) < {min_roe}% and ROIC ({fin.roic_pct}%) < {min_roic}%")

    # 9. Share dilution
    max_dil = float(q_rules.get("max_share_dilution_cagr_pct", 2.0))
    if fin.share_dilution_cagr_pct is not None and fin.share_dilution_cagr_pct > max_dil:
        reasons.append(f"Share dilution {fin.share_dilution_cagr_pct}%/yr > {max_dil}%/yr")

    return (len(reasons) == 0), reasons, needs_ai


def _quality_score(fin: ComputedFinancials) -> float:
    """Rank passing candidates consistently (purely for ordering when > max_picks)."""
    score = 0.0
    score += min((fin.roic_pct or 0), 40) * 1.2
    score += min((fin.roe_pct or 0), 50) * 0.6
    score += min((fin.revenue_cagr_pct or 0), 35) * 1.0
    score += min((fin.eps_cagr_pct or 0), 40) * 1.0
    score += min((fin.fcf_to_net_income or 0) * 15, 25)
    score += min((fin.operating_margin_pct or 0) * 0.5, 20)
    score -= max(0, (fin.share_dilution_cagr_pct or 0)) * 5.0
    return round(score, 2)


def _format_pick(
    comp: CompanyRef,
    fin: ComputedFinancials,
    live: dict[str, Any] | None,
    ai: dict[str, Any],
    filings: list[dict[str, str]],
    score: float,
) -> dict[str, Any]:
    ratios = (live or {}).get("ratios", {})
    mcap = (live or {}).get("market_cap_usd")
    mcap_source = (live or {}).get("market_cap_source", "sec-public-float-estimate")
    if mcap is None and fin.sec_public_float_usd:
        mcap = fin.sec_public_float_usd
        mcap_source = "sec-public-float-estimate"

    years_table = [
        {
            "fy": y.fy,
            "end_date": y.end_date,
            "revenue": round(y.revenue, 0) if y.revenue is not None else None,
            "net_income": round(y.net_income, 0) if y.net_income is not None else None,
            "eps": round(y.eps_diluted, 2) if y.eps_diluted is not None else None,
            "ocf": round(y.ocf, 0) if y.ocf is not None else None,
            "capex": round(y.capex, 0) if y.capex is not None else None,
            "fcf": round(y.fcf, 0) if y.fcf is not None else None,
            "operating_margin_pct": y.operating_margin_pct,
            "total_debt": round(y.total_debt, 0) if y.total_debt is not None else None,
        }
        for y in fin.years
    ]

    return {
        "ticker": comp.ticker,
        "name": comp.name,
        "sector": comp.sector,
        "sub_industry": comp.sub_industry,
        "cik": comp.cik10,
        "score": score,
        "market_cap_usd": round(mcap, 0) if mcap else None,
        "market_cap_source": mcap_source,
        "years": years_table,
        "cagr": {
            "revenue_pct": fin.revenue_cagr_pct,
            "net_income_pct": fin.net_income_cagr_pct,
            "eps_pct": fin.eps_cagr_pct,
            "fcf_pct": fin.fcf_cagr_pct,
            "share_dilution_pct": fin.share_dilution_cagr_pct,
        },
        "ratios": {
            "pe": ratios.get("pe"),
            "ps": ratios.get("ps"),
            "pb": ratios.get("pb"),
            "peg": ratios.get("peg"),
            "debt_to_equity": fin.debt_to_equity,
            "interest_coverage": fin.interest_coverage,
            "interest_coverage_note": fin.interest_coverage_note,
            "roe_pct": fin.roe_pct,
            "roic_pct": fin.roic_pct,
            "operating_margin_pct": fin.operating_margin_pct,
            "operating_margin_5y_delta_pp": fin.operating_margin_5y_delta_pp,
            "ocf_to_net_income": fin.ocf_to_net_income,
            "fcf_to_net_income": fin.fcf_to_net_income,
        },
        "flags": {
            "assets_gt_liabilities": fin.assets_gt_liabilities,
            "debt_increased": fin.debt_increased,
            "debt_yoy_change_pct": fin.debt_yoy_change_pct,
            "capex_yoy_change_pct": fin.capex_yoy_change_pct,
            "had_profit_or_eps_dip": bool(fin.net_income_dip_years or fin.eps_dip_years),
            "net_income_dip_years": fin.net_income_dip_years,
            "eps_dip_years": fin.eps_dip_years,
        },
        "earnings": (live or {}).get("earnings"),
        "notes": {
            "profit_dip_reason": ai.get("profit_dip_reason", ""),
            "debt_increase_reason": ai.get("debt_increase_reason", ""),
            "guidance_status": ai.get("guidance_status", "unknown"),
            "positive_news_headline": ai.get("positive_news_headline", ""),
            "positive_news_url": ai.get("positive_news_url", ""),
            "main_risk": ai.get("main_risk", ""),
            "analysis_mode": ai.get("analysis_mode", ""),
        },
        "filings": filings,
    }


def run_screener(
    settings: Settings,
    rules: dict[str, Any],
    only_tickers: list[str] | None = None,
    limit: int | None = None,
    progress_cb: Any = None,
) -> dict[str, Any]:
    """Execute the full strict 3-stage S&P 500 screening funnel."""
    def log(msg: str) -> None:
        if progress_cb:
            progress_cb(msg)
        else:
            print(msg, flush=True)

    run_dt = datetime.now(timezone.utc)
    run_date = run_dt.strftime("%Y-%m-%d")

    log("Loading S&P 500 constituents and SEC CIK map...")
    universe, total_sp500 = build_universe(
        csv_url=rules["universe"]["sp500_csv_url"],
        user_agent=settings.sec_user_agent,
        exclude_sectors=rules["universe"].get("exclude_sectors", []),
        only_tickers=only_tickers,
        limit=limit,
    )
    log(f"Universe ready: {len(universe)} companies to screen (raw S&P 500 list: {total_sp500}).")

    edgar = EdgarClient(user_agent=settings.sec_user_agent)
    finnhub = FinnhubClient(settings.finnhub_api_key) if settings.has_finnhub else None
    lookback_days = int(rules["earnings_and_news"].get("lookback_days", 30))
    years_required = int(rules["financials"].get("years_required", 5))
    min_mcap = float(rules["universe"].get("min_market_cap_usd", 10_000_000_000))

    # --- STAGE 1: SEC EDGAR 5Y Fundamentals ---
    stage1_pass: list[tuple[CompanyRef, ComputedFinancials, float, bool]] = []
    dropped: list[dict[str, Any]] = []
    edgar_missing = 0

    for idx, comp in enumerate(universe, start=1):
        if idx % 25 == 0 or idx == len(universe):
            log(f"[Stage 1 SEC] {idx}/{len(universe)} scanned | {len(stage1_pass)} passed so far")
        facts = edgar.get_company_facts(comp.cik10)
        if not facts:
            edgar_missing += 1
            continue
        fin = compute_financials(comp.ticker, facts, years_required=years_required)
        if not fin:
            edgar_missing += 1
            continue

        passed, reasons, needs_ai = _check_stage1(fin, rules)
        if passed:
            # Preliminary SEC public-float sanity filter when Finnhub isn't enabled
            if not finnhub and fin.sec_public_float_usd is not None and fin.sec_public_float_usd < min_mcap:
                dropped.append(
                    {
                        "ticker": comp.ticker,
                        "name": comp.name,
                        "sector": comp.sector,
                        "stage": "Stage 1 (Market Cap Estimate)",
                        "reasons": [f"SEC public float ${fin.sec_public_float_usd/1e9:.1f}B < ${min_mcap/1e9:.0f}B"],
                    }
                )
                continue
            stage1_pass.append((comp, fin, _quality_score(fin), needs_ai))
        elif len(reasons) <= 2:
            # Record near-misses (1-2 failed rules) for transparency on dashboard
            dropped.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 1 (SEC 5Y Financials)",
                    "reasons": reasons,
                }
            )

    stage1_pass.sort(key=lambda x: x[2], reverse=True)
    log(f"[Stage 1 Done] {len(stage1_pass)} passed strict SEC 5Y rules ({edgar_missing} missing/insufficient XBRL).")

    # --- STAGE 2: Finnhub Market Cap, Valuation Ratios, Earnings & News ---
    earnings_calendar: dict[str, dict[str, Any]] = {}
    if finnhub:
        log("Fetching Finnhub recent earnings calendar (last 30 days)...")
        earnings_calendar = finnhub.get_recent_earnings_calendar(lookback_days=lookback_days)

    stage2_pass: list[tuple[CompanyRef, ComputedFinancials, float, dict[str, Any] | None]] = []
    e_rules = rules["earnings_and_news"]

    for comp, fin, score, _needs_ai in stage1_pass:
        if not finnhub:
            # No-login preview mode: pass through to Stage 3 SEC excerpt inspection
            stage2_pass.append((comp, fin, score, None))
            continue

        log(f"[Stage 2 Finnhub] Checking {comp.ticker}...")
        bundle = finnhub.fetch_stock_bundle(
            comp.ticker,
            lookback_days=lookback_days,
            eps_cagr_pct=fin.eps_cagr_pct,
            calendar_entry=earnings_calendar.get(comp.ticker),
        )
        fail_s2: list[str] = []
        mcap = bundle.get("market_cap_usd")
        if mcap is None or mcap < min_mcap:
            fail_s2.append(
                f"Market cap {'unavailable' if mcap is None else f'${mcap/1e9:.1f}B'} < ${min_mcap/1e9:.0f}B"
            )

        earnings = bundle.get("earnings", {})
        if e_rules.get("require_recent_earnings", True):
            if not earnings.get("reported_in_window"):
                fail_s2.append(f"No earnings reported in last {lookback_days} days")
            elif earnings.get("beat_any") is False:
                fail_s2.append("Missed both EPS and Revenue estimates")

        if e_rules.get("require_positive_news", True) and not bundle.get("news"):
            fail_s2.append(f"No recent company news in last {lookback_days} days")

        if fail_s2:
            dropped.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 2 (Market Cap / Earnings / News)",
                    "reasons": fail_s2,
                }
            )
            continue

        stage2_pass.append((comp, fin, score, bundle))

    max_ai = int(rules["output"].get("max_ai_candidates", 25))
    ai_pool = stage2_pass[:max_ai]
    log(f"[Stage 2 Done] {len(stage2_pass)} finalists advancing to Stage 3 (analyzing up to {len(ai_pool)}).")

    # --- STAGE 3: SEC 10-K/10-Q/8-K Excerpts + AI / Heuristic Verification ---
    picks: list[dict[str, Any]] = []
    max_picks = int(rules["output"].get("max_picks", 12))

    for comp, fin, score, bundle in ai_pool:
        log(f"[Stage 3 Filings + Analysis] Inspecting {comp.ticker}...")
        filings = edgar.gather_candidate_filings(comp.cik10, lookback_days=lookback_days)
        news = (bundle or {}).get("news", [])

        summary_for_ai = {
            "revenue_cagr_pct": fin.revenue_cagr_pct,
            "net_income_cagr_pct": fin.net_income_cagr_pct,
            "eps_cagr_pct": fin.eps_cagr_pct,
            "net_income_dip_years": fin.net_income_dip_years,
            "eps_dip_years": fin.eps_dip_years,
            "debt_increased": fin.debt_increased,
            "debt_yoy_change_pct": fin.debt_yoy_change_pct,
            "capex_yoy_change_pct": fin.capex_yoy_change_pct,
            "share_dilution_cagr_pct": fin.share_dilution_cagr_pct,
            "earnings": (bundle or {}).get("earnings"),
        }

        ai = analyze_candidate(settings, comp.ticker, comp.name, summary_for_ai, filings, news)
        fail_s3: list[str] = []

        # Strict dip verification
        has_dip = bool(fin.net_income_dip_years or fin.eps_dip_years)
        if has_dip and not ai.get("profit_dip_approved", False):
            fail_s3.append(f"Profit/EPS dip not justified by reinvestment: {ai.get('profit_dip_reason', '')}")

        # Strict debt increase verification
        debt_tol = float(rules["balance_sheet"].get("debt_increase_tolerance_pct", 2.0))
        if rules["balance_sheet"].get("debt_increase_requires_reason", True):
            if fin.debt_increased and (fin.debt_yoy_change_pct or 0) > debt_tol:
                if not ai.get("debt_increase_approved", False):
                    fail_s3.append(f"Debt increase not tied to expansion: {ai.get('debt_increase_reason', '')}")

        # Guidance cut & negative news hard drops
        if e_rules.get("drop_on_guidance_cut", True) and ai.get("guidance_status") == "cut":
            fail_s3.append("Guidance cut detected after earnings")
        if e_rules.get("drop_on_major_negative_news", True) and ai.get("major_negative_news"):
            fail_s3.append(f"Major negative news: {ai.get('negative_news_detail') or 'flagged'}")

        if fail_s3:
            dropped.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 3 (Filing / Guidance / News Gate)",
                    "reasons": fail_s3,
                }
            )
            continue

        filing_links = [
            {"form": f.form, "filing_date": f.filing_date, "url": f.url}
            for f in filings
        ]
        picks.append(_format_pick(comp, fin, bundle, ai, filing_links, score))

    # Zero-padding rule: NEVER add weak stocks to reach 10-12. Only cap if > max_picks.
    picks.sort(key=lambda x: x["score"], reverse=True)
    final_picks = picks[:max_picks]

    # Sort dropped cleanly by stage (Stage 3 near-misses first!)
    stage_order = {
        "Stage 3 (Filing / Guidance / News Gate)": 0,
        "Stage 2 (Market Cap / Earnings / News)": 1,
        "Stage 1 (Market Cap Estimate)": 2,
        "Stage 1 (SEC 5Y Financials)": 3,
    }
    dropped.sort(key=lambda d: (stage_order.get(d["stage"], 9), len(d["reasons"]), d["ticker"]))

    mode_banner = []
    if not settings.has_finnhub:
        mode_banner.append("Preview Mode: FINNHUB_API_KEY not set — using SEC EDGAR public float estimate and skipping live P/E, P/S, P/B, PEG, 30-day earnings beat & news gating.")
    if not settings.has_ai:
        mode_banner.append("AI Mode: No GEMINI_API_KEY / OPENAI_API_KEY set — filing notes use deterministic keyword heuristics.")

    return {
        "run_date": run_date,
        "generated_at_utc": run_dt.isoformat(),
        "index": rules["universe"]["index_name"],
        "mode": {
            "finnhub_enabled": settings.has_finnhub,
            "ai_provider": settings.ai_provider,
            "notices": mode_banner,
        },
        "rules_snapshot": {
            "min_market_cap_b": round(min_mcap / 1e9, 1),
            "years_required": years_required,
            "min_interest_coverage": rules["balance_sheet"]["min_interest_coverage"],
            "min_roe_pct": rules["quality"]["min_roe_pct"],
            "min_roic_pct": rules["quality"]["min_roic_pct"],
            "roe_roic_mode": rules["quality"]["roe_roic_mode"],
            "min_ocf_to_net_income": rules["quality"]["min_ocf_to_net_income"],
            "min_fcf_to_net_income": rules["quality"]["min_fcf_to_net_income"],
            "max_share_dilution_cagr_pct": rules["quality"]["max_share_dilution_cagr_pct"],
            "earnings_lookback_days": lookback_days,
            "exclude_sectors": rules["universe"].get("exclude_sectors", []),
            "max_picks": max_picks,
        },
        "funnel": {
            "sp500_total": total_sp500,
            "screened_universe": len(universe),
            "edgar_insufficient": edgar_missing,
            "stage1_passed": len(stage1_pass),
            "stage2_passed": len(stage2_pass),
            "stage3_passed": len(picks),
            "final_count": len(final_picks),
        },
        "picks": final_picks,
        "dropped_near_misses": dropped[:60] if rules["output"].get("include_dropped_reasons", True) else [],
    }
