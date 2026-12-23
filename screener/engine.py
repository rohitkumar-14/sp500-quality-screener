from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .ai_analyzer import analyze_candidate
from .alerts import compute_weekly_changes, load_previous_report
from .config import Settings
from .edgar import EdgarClient
from .finnhub_client import FinnhubClient
from .industries import IndustryProfile, get_industry_profile, list_profiles_summary
from .liquidity import (
    MassiveLiquidityClient,
    unavailable_options_liquidity,
    unavailable_stock_liquidity,
)
from .metrics import ComputedFinancials, compute_financials
from .universe import CompanyRef, build_universe
from .valuation import (
    compute_ev_and_yields,
    compute_fair_value,
    compute_scores,
    compute_sector_medians,
)


def _trend_str(values: list[float | None], fmt: str = "num") -> str:
    parts = []
    for v in values:
        if v is None:
            parts.append("—")
        elif fmt == "money":
            parts.append(f"${v/1e9:.1f}B" if abs(v) >= 1e9 else f"${v/1e6:.0f}M")
        elif fmt == "pct":
            parts.append(f"{v:.1f}%")
        else:
            parts.append(f"{v:.2f}")
    return " → ".join(parts)


def _add_issue(
    bucket: list[dict[str, Any]],
    rule: str,
    metric: str,
    value: Any,
    trend: str,
    reason: str,
    source: str = "SEC EDGAR (10-K)",
) -> None:
    bucket.append(
        {
            "rule": rule,
            "metric": metric,
            "value": str(value),
            "trend": trend,
            "reason": reason,
            "source": source,
        }
    )


def _evaluate_stage1_dealbreakers(
    fin: ComputedFinancials,
    profile: IndustryProfile,
    rules: dict[str, Any],
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Industry-aware 3-category evaluation: 'hard_reject' | 'warning' | 'pass'."""
    hard: list[dict[str, Any]] = []
    warn: list[dict[str, Any]] = []
    q_rules = rules["quality"]
    f_rules = rules["financials"]
    latest = fin.years[-1]

    rev_trend = _trend_str([y.revenue for y in fin.years], "money")
    ni_trend = _trend_str([y.net_income for y in fin.years], "money")
    fcf_trend = _trend_str([y.fcf for y in fin.years], "money")
    mgn_trend = _trend_str([y.operating_margin_pct for y in fin.years], "pct")
    debt_trend = _trend_str([y.total_debt for y in fin.years], "money")

    # ---- A. FINANCIAL HEALTH ----
    if fin.negative_equity and profile.key not in ("Financials",):
        # Mature buyback-heavy firms get Warning; deep distress gets Hard Reject
        if fin.consistently_profitable and (latest.fcf or 0) > 0:
            _add_issue(warn, "Negative Equity", "Shareholders' Equity", f"${(latest.equity or 0)/1e9:.1f}B", ni_trend,
                       "Negative book equity (often caused by heavy share buybacks); review balance sheet manually.")
        else:
            _add_issue(hard, "Negative Equity", "Shareholders' Equity", f"${(latest.equity or 0)/1e9:.1f}B", ni_trend,
                       "Negative equity without strong offsetting cash-flow strength.")

    if profile.apply_standard_fcf:
        if fin.negative_ocf_years >= 2:
            _add_issue(hard, "Consistently Negative OCF", "Neg OCF Years", f"{fin.negative_ocf_years}/5",
                       _trend_str([y.ocf for y in fin.years], "money"), "Operating cash flow negative in multiple years.")
        if fin.negative_fcf_years >= 3:
            _add_issue(hard, "Consistently Negative FCF", "Neg FCF Years", f"{fin.negative_fcf_years}/5", fcf_trend,
                       "Free cash flow repeatedly negative without sustainable recovery.")

    if fin.max_consecutive_rev_declines > int(f_rules.get("max_consecutive_revenue_declines", 2)):
        _add_issue(hard, "3+ Yrs Revenue Decline", "Consec. Rev Declines", fin.max_consecutive_rev_declines, rev_trend,
                   "Revenue declined 3+ consecutive years.")
    elif not fin.revenue_all_growing:
        dips = ", ".join(f"FY{d['fy']} ({d['pct_change']}%)" for d in fin.revenue_dip_years)
        _add_issue(warn, "Revenue Dip", "Annual Revenue", dips, rev_trend,
                   "Revenue had a temporary dip within the 5-year window.")

    if not fin.consistently_profitable:
        loss_yrs = [f"FY{y.fy}" for y in fin.years if y.net_income is not None and y.net_income <= 0]
        if len(loss_yrs) >= 2:
            _add_issue(hard, "Consistently Unprofitable", "Loss Years", ", ".join(loss_yrs), ni_trend,
                       "Reported net losses in multiple years of the 5-year window.")
        else:
            _add_issue(warn, "Temporary Loss Year", "Loss Years", ", ".join(loss_yrs), ni_trend,
                       "One unprofitable year in 5Y window — check if one-time event.")

    if fin.margin_declining_multi_year:
        _add_issue(hard, "Multi-Year Earnings & Margin Decline", "Op Margin", f"{fin.operating_margin_pct}%", mgn_trend,
                   "Both operating margins and net income declined across multiple consecutive years.")

    # ---- B. DEBT & BANKRUPTCY RISK (INDUSTRY-AWARE) ----
    if profile.apply_interest_coverage:
        ic = fin.interest_coverage
        if ic is not None and ic < profile.min_interest_coverage_hard:
            _add_issue(hard, "Critical Interest Coverage", "Interest Coverage", f"{ic}x", mgn_trend,
                       f"Below {profile.min_interest_coverage_hard}x minimum safety floor for {profile.label}.")
        elif ic is not None and ic < profile.min_interest_coverage_pass:
            _add_issue(warn, "Low Interest Coverage", "Interest Coverage", f"{ic}x", mgn_trend,
                       f"Below preferred {profile.min_interest_coverage_pass}x benchmark for {profile.label}.")

    if profile.apply_debt_ebitda and fin.debt_to_ebitda is not None:
        if fin.debt_to_ebitda > profile.max_debt_to_ebitda_hard:
            _add_issue(hard, "Extreme Debt/EBITDA", "Debt / EBITDA", f"{fin.debt_to_ebitda}x", debt_trend,
                       f"Exceeds hard ceiling {profile.max_debt_to_ebitda_hard}x for {profile.label}.")
        elif fin.debt_to_ebitda > profile.max_debt_to_ebitda_warn:
            _add_issue(warn, "High Debt/EBITDA", "Debt / EBITDA", f"{fin.debt_to_ebitda}x", debt_trend,
                       f"Above {profile.max_debt_to_ebitda_warn}x warning threshold for {profile.label}.")

    if (fin.debt_yoy_change_pct or 0) > 25.0 and (fin.ocf_to_net_income is not None and fin.ocf_to_net_income < 0.7):
        _add_issue(hard, "Debt Surge + Weak Cash Flow", "Debt YoY / OCF-NI", f"+{fin.debt_yoy_change_pct}% / {fin.ocf_to_net_income}x",
                   debt_trend, "Debt rising rapidly while operating cash flow lags profits.")

    if profile.apply_current_ratio and fin.current_ratio is not None:
        if fin.current_ratio < profile.min_current_ratio_hard:
            _add_issue(hard, "Severe Liquidity Risk", "Current Ratio", f"{fin.current_ratio}x", "Latest FY",
                       f"Below {profile.min_current_ratio_hard}x — short-term obligations risk.")
        elif fin.current_ratio < profile.min_current_ratio_warn:
            _add_issue(warn, "Tight Liquidity", "Current Ratio", f"{fin.current_ratio}x", "Latest FY",
                       f"Below {profile.min_current_ratio_warn}x benchmark for {profile.label}.")

    # ---- C. EARNINGS QUALITY & RETURNS ----
    if profile.apply_standard_fcf:
        min_ocf_ni = float(q_rules.get("min_ocf_to_net_income", 0.80))
        if fin.ocf_to_net_income is not None and fin.ocf_to_net_income < 0.55 and fin.consistently_profitable:
            _add_issue(hard, "Profits Unsupported by Cash Flow", "OCF / Net Income", f"{fin.ocf_to_net_income}x", fcf_trend,
                       "Operating cash flow is far below reported net income.")
        elif fin.ocf_to_net_income is not None and fin.ocf_to_net_income < min_ocf_ni:
            _add_issue(warn, "Weak Cash Conversion", "OCF / Net Income", f"{fin.ocf_to_net_income}x", fcf_trend,
                       f"Below preferred {min_ocf_ni}x OCF/Net Income target.")

    ar_gap_warn = float(q_rules.get("max_ar_vs_rev_gap_pp_warn", 15.0))
    if fin.ar_minus_rev_gap_pp is not None and fin.ar_minus_rev_gap_pp > ar_gap_warn:
        _add_issue(warn, "Receivables Outpacing Sales", "AR vs Rev Growth", f"+{fin.ar_minus_rev_gap_pp}pp", rev_trend,
                   "Accounts receivable grew much faster than revenue (check revenue quality).")

    sbc_warn = float(q_rules.get("max_sbc_pct_revenue_warn", 10.0))
    if fin.sbc_pct_revenue is not None and fin.sbc_pct_revenue > sbc_warn:
        _add_issue(warn, "High Stock-Based Comp", "SBC % of Revenue", f"{fin.sbc_pct_revenue}%", "Latest FY",
                   f"Stock-based compensation exceeds {sbc_warn}% of revenue.")

    max_dil = float(q_rules.get("max_share_dilution_cagr_pct", 2.5))
    if fin.share_dilution_cagr_pct is not None and fin.share_dilution_cagr_pct > max_dil:
        _add_issue(warn, "Share Dilution", "Diluted Shares CAGR", f"+{fin.share_dilution_cagr_pct}%/yr", "5Y",
                   f"Share count diluted faster than {max_dil}%/yr.")

    # Industry ROE/ROIC floor
    roe_ok = fin.roe_pct is not None and fin.roe_pct >= profile.min_roe_pct
    roic_ok = profile.min_roic_pct <= 0 or (fin.roic_pct is not None and fin.roic_pct >= profile.min_roic_pct)
    if not (roe_ok or roic_ok):
        _add_issue(warn, "Below Industry Return Target", "ROE / ROIC", f"{fin.roe_pct}% / {fin.roic_pct}%", "Latest FY",
                   f"Below {profile.label} benchmark (ROE ≥ {profile.min_roe_pct}% or ROIC ≥ {profile.min_roic_pct}%).")

    if fin.gross_margin_5y_delta_pp is not None and fin.gross_margin_5y_delta_pp < -4.0:
        _add_issue(warn, "Gross Margin Compression", "5Y Gross Margin Δ", f"{fin.gross_margin_5y_delta_pp}pp", mgn_trend,
                   "Gross margin shrank materially over 5 years.")

    # Classify strictly
    if hard:
        return "hard_reject", hard, warn
    if len(warn) >= 3:
        return "warning", hard, warn
    return "pass", hard, warn


def _format_company_record(
    comp: CompanyRef,
    profile: IndustryProfile,
    fin: ComputedFinancials,
    live: dict[str, Any] | None,
    ai: dict[str, Any] | None,
    filings: list[dict[str, str]],
    fair_value: dict[str, Any],
    ev_data: dict[str, float | None],
    stock_liq: dict[str, Any],
    options_liq: dict[str, Any],
    quality_score: float,
    valuation_score: float,
    sector_median: dict[str, float | None],
    status: str,
    warnings: list[dict[str, Any]],
) -> dict[str, Any]:
    ratios_live = (live or {}).get("ratios", {})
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
            "gross_profit": round(y.gross_profit, 0) if y.gross_profit is not None else None,
            "net_income": round(y.net_income, 0) if y.net_income is not None else None,
            "eps": round(y.eps_diluted, 2) if y.eps_diluted is not None else None,
            "ebitda": round(y.ebitda, 0) if y.ebitda is not None else None,
            "ocf": round(y.ocf, 0) if y.ocf is not None else None,
            "capex": round(y.capex, 0) if y.capex is not None else None,
            "fcf": round(y.fcf, 0) if y.fcf is not None else None,
            "gross_margin_pct": y.gross_margin_pct,
            "operating_margin_pct": y.operating_margin_pct,
            "net_margin_pct": y.net_margin_pct,
            "total_debt": round(y.total_debt, 0) if y.total_debt is not None else None,
            "cash": round(y.cash, 0) if y.cash is not None else None,
        }
        for y in fin.years
    ]

    return {
        "ticker": comp.ticker,
        "name": comp.name,
        "sector": comp.sector,
        "industry_group": profile.label,
        "sub_industry": comp.sub_industry,
        "cik": comp.cik10,
        "status": status,
        "reporting_period": f"FY{fin.years[-1].fy} (ended {fin.latest_period_end})",
        "data_sources": [s for s in ("SEC EDGAR (10-K/10-Q/8-K)", "Finnhub" if live else None, stock_liq.get("source") if stock_liq.get("source") != "Unavailable" else None) if s],
        "scores": {
            "quality": quality_score,
            "valuation": valuation_score,
        },
        "market_cap_usd": round(mcap, 0) if mcap else None,
        "market_cap_source": mcap_source,
        "fair_value": fair_value,
        "years": years_table,
        "cagr": {
            "revenue_pct": fin.revenue_cagr_pct,
            "net_income_pct": fin.net_income_cagr_pct,
            "eps_pct": fin.eps_cagr_pct,
            "fcf_pct": fin.fcf_cagr_pct,
            "share_dilution_pct": fin.share_dilution_cagr_pct,
        },
        "ratios": {
            "pe": ratios_live.get("pe"),
            "forward_pe": None,
            "forward_pe_note": "Not provided on free FMP/Finnhub tiers",
            "ps": ratios_live.get("ps"),
            "pb": ratios_live.get("pb"),
            "peg": ratios_live.get("peg"),
            "ev_to_ebitda": ev_data.get("ev_to_ebitda"),
            "fcf_yield_pct": ev_data.get("fcf_yield_pct"),
            "debt_to_equity": fin.debt_to_equity,
            "debt_to_ebitda": fin.debt_to_ebitda,
            "interest_coverage": fin.interest_coverage,
            "interest_coverage_note": fin.interest_coverage_note,
            "current_ratio": fin.current_ratio,
            "gross_margin_pct": fin.gross_margin_pct,
            "operating_margin_pct": fin.operating_margin_pct,
            "operating_margin_5y_delta_pp": fin.operating_margin_5y_delta_pp,
            "operating_margin_yoy_delta_pp": fin.operating_margin_yoy_delta_pp,
            "net_margin_pct": fin.net_margin_pct,
            "roe_pct": fin.roe_pct,
            "roic_pct": fin.roic_pct,
            "ocf_to_net_income": fin.ocf_to_net_income,
            "fcf_to_net_income": fin.fcf_to_net_income,
            "sbc_pct_revenue": fin.sbc_pct_revenue,
            "ar_minus_rev_gap_pp": fin.ar_minus_rev_gap_pp,
        },
        "peer_comparison": sector_median,
        "cash_allocation": fin.latest_cash_allocation,
        "liquidity": {
            "stock": stock_liq,
            "options": options_liq,
        },
        "flags": {
            "assets_gt_liabilities": fin.assets_gt_liabilities,
            "lt_assets_gt_lt_liabilities": fin.lt_assets_gt_lt_liabilities,
            "consistently_profitable": fin.consistently_profitable,
            "debt_increased": fin.debt_increased,
            "debt_yoy_change_pct": fin.debt_yoy_change_pct,
            "cash_yoy_change_pct": fin.cash_yoy_change_pct,
            "capex_yoy_change_pct": fin.capex_yoy_change_pct,
            "had_profit_or_eps_dip": bool(fin.net_income_dip_years or fin.eps_dip_years),
            "net_income_dip_years": fin.net_income_dip_years,
            "eps_dip_years": fin.eps_dip_years,
        },
        "warnings": warnings,
        "earnings": (live or {}).get("earnings"),
        "notes": ai or {},
        "filings": filings,
    }


def run_screener(
    settings: Settings,
    rules: dict[str, Any],
    only_tickers: list[str] | None = None,
    limit: int | None = None,
    progress_cb: Any = None,
) -> dict[str, Any]:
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
    log(f"Universe ready: {len(universe)} companies (raw S&P 500: {total_sp500}).")

    edgar = EdgarClient(user_agent=settings.sec_user_agent)
    finnhub = FinnhubClient(settings.finnhub_api_key) if settings.has_finnhub else None
    massive = MassiveLiquidityClient(settings.massive_api_key) if settings.has_massive else None

    news_days = int(rules["earnings_and_news"].get("news_lookback_days", 30))
    years_req = int(rules["financials"].get("years_required", 5))
    min_mcap = float(rules["universe"].get("min_market_cap_usd", 10_000_000_000))
    max_picks = int(rules["output"].get("max_picks", 12))
    max_ai = int(rules["output"].get("max_ai_candidates", 30))

    # --- STAGE 1: SEC EDGAR 5Y Fundamentals & Industry-Aware Dealbreakers ---
    all_fin_metrics_for_medians: list[dict[str, Any]] = []
    stage1_pass: list[tuple[CompanyRef, IndustryProfile, ComputedFinancials, list[dict[str, Any]], float]] = []
    warning_list: list[dict[str, Any]] = []
    hard_rejected: list[dict[str, Any]] = []
    edgar_missing = 0

    for idx, comp in enumerate(universe, start=1):
        if idx % 50 == 0 or idx == len(universe):
            log(f"[Stage 1 SEC] {idx}/{len(universe)} | Pass: {len(stage1_pass)} | Warn: {len(warning_list)} | Hard Reject: {len(hard_rejected)}")
        facts = edgar.get_company_facts(comp.cik10)
        if not facts:
            edgar_missing += 1
            continue
        fin = compute_financials(comp.ticker, facts, years_required=years_req)
        if not fin:
            edgar_missing += 1
            continue

        profile = get_industry_profile(comp.sector)
        all_fin_metrics_for_medians.append(
            {
                "sector": comp.sector,
                "roic_pct": fin.roic_pct,
                "roe_pct": fin.roe_pct,
                "operating_margin_pct": fin.operating_margin_pct,
                "debt_to_ebitda": fin.debt_to_ebitda,
            }
        )

        verdict, hard_issues, warn_issues = _evaluate_stage1_dealbreakers(fin, profile, rules)
        if verdict == "hard_reject":
            hard_rejected.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 1 · Hard Reject",
                    "reasons": [f"{i['rule']}: {i['metric']} = {i['value']} ({i['reason']})" for i in hard_issues],
                    "issues": hard_issues,
                }
            )
            continue

        if verdict == "warning":
            warning_list.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 1 · Warning / Review",
                    "reasons": [f"{i['rule']}: {i['metric']} = {i['value']}" for i in warn_issues],
                    "issues": warn_issues,
                }
            )
            continue

        q_score, _ = compute_scores(
            {
                "revenue_cagr_pct": fin.revenue_cagr_pct,
                "eps_cagr_pct": fin.eps_cagr_pct,
                "roe_pct": fin.roe_pct,
                "roic_pct": fin.roic_pct,
                "operating_margin_pct": fin.operating_margin_pct,
                "net_margin_pct": fin.net_margin_pct,
                "assets_gt_liabilities": fin.assets_gt_liabilities,
                "interest_coverage": fin.interest_coverage,
                "debt_to_ebitda": fin.debt_to_ebitda,
                "ocf_to_net_income": fin.ocf_to_net_income,
                "fcf_to_net_income": fin.fcf_to_net_income,
                "consistently_profitable": fin.consistently_profitable,
                "share_dilution_cagr_pct": fin.share_dilution_cagr_pct,
                "warnings_count": len(warn_issues),
            },
            {},
            profile,
        )
        stage1_pass.append((comp, profile, fin, warn_issues, q_score))

    stage1_pass.sort(key=lambda x: x[4], reverse=True)
    log(f"[Stage 1 Done] Pass: {len(stage1_pass)} | Warnings: {len(warning_list)} | Hard Reject: {len(hard_rejected)}")

    # Compute initial sector medians from full S&P 500 SEC universe
    sector_medians = compute_sector_medians(all_fin_metrics_for_medians)

    # --- STAGE 2: Finnhub Live Valuation, Market Cap ($10B+), Quarterly Earnings & News ---
    earnings_calendar: dict[str, dict[str, Any]] = {}
    if finnhub:
        log("Fetching Finnhub recent earnings calendar...")
        earnings_calendar = finnhub.get_recent_earnings_calendar(lookback_days=news_days)

    # Cap live Stage 2 lookups cleanly at top 45 quality candidates so runs finish fast on free tier
    s2_pool = stage1_pass[:45]
    live_rows_for_val_medians: list[dict[str, Any]] = []
    stage2_pass: list[tuple[CompanyRef, IndustryProfile, ComputedFinancials, list[dict[str, Any]], float, dict[str, Any] | None]] = []

    for comp, profile, fin, warn_issues, q_score in s2_pool:
        if not finnhub:
            stage2_pass.append((comp, profile, fin, warn_issues, q_score, None))
            continue

        log(f"[Stage 2 Finnhub] Checking {comp.ticker}...")
        bundle = finnhub.fetch_stock_bundle(
            comp.ticker,
            lookback_days=news_days,
            eps_cagr_pct=fin.eps_cagr_pct,
            calendar_entry=earnings_calendar.get(comp.ticker),
        )
        mcap = bundle.get("market_cap_usd")
        if mcap is None or mcap < min_mcap:
            hard_rejected.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 2 · Hard Reject",
                    "reasons": [f"Market cap {'unavailable' if mcap is None else f'${mcap/1e9:.1f}B'} < $10B minimum"],
                    "issues": [{"rule": "Min Market Cap", "metric": "Market Cap", "value": f"${mcap/1e9:.1f}B" if mcap else "N/A", "trend": "Live", "reason": "Below $10B USD minimum.", "source": "Finnhub"}],
                }
            )
            continue

        earnings = bundle.get("earnings") or {}
        if earnings.get("beat_any") is False:
            # Single miss = Warning (unless repeated misses!)
            beats_4q = earnings.get("beats_last_4q", 0)
            q_checked = earnings.get("quarters_checked", 0)
            if rules["earnings_and_news"].get("require_quarterly_beat", False) or (q_checked >= 3 and beats_4q <= 1):
                hard_rejected.append(
                    {
                        "ticker": comp.ticker,
                        "name": comp.name,
                        "sector": comp.sector,
                        "stage": "Stage 2 · Hard Reject",
                        "reasons": [f"Repeated quarterly earnings misses ({beats_4q}/{q_checked} beats in last 4Q)"],
                        "issues": [{"rule": "Repeated Earnings Misses", "metric": "Last 4Q Beats", "value": f"{beats_4q}/{q_checked}", "trend": "Quarterly", "reason": "Weak quarterly execution.", "source": "Finnhub"}],
                    }
                )
                continue
            warn_issues.append(
                {
                    "rule": "Latest Quarter Miss",
                    "metric": "Quarterly EPS",
                    "value": f"{earnings.get('eps_actual')} vs {earnings.get('eps_estimate')}",
                    "trend": f"{beats_4q}/{q_checked} beats (4Q)",
                    "reason": "Most recent quarter missed estimate — flagged for review.",
                    "source": "Finnhub",
                }
            )

        latest = fin.years[-1]
        ev_info = compute_ev_and_yields(mcap, latest.total_debt, latest.cash, latest.ebitda, latest.fcf)
        live_rows_for_val_medians.append(
            {
                "sector": comp.sector,
                "pe": (bundle.get("ratios") or {}).get("pe"),
                "ev_to_ebitda": ev_info.get("ev_to_ebitda"),
            }
        )
        stage2_pass.append((comp, profile, fin, warn_issues, q_score, bundle))

    # Merge valuation peer medians (P/E, EV/EBITDA) into sector_medians
    val_medians = compute_sector_medians(live_rows_for_val_medians)
    for sec, d in val_medians.items():
        base = sector_medians.setdefault(sec, {})
        if d.get("pe") is not None:
            base["pe"] = d["pe"]
        if d.get("ev_to_ebitda") is not None:
            base["ev_to_ebitda"] = d["ev_to_ebitda"]

    # --- STAGE 3: SEC Filings + Gemini AI Analysis + Fair Value + Liquidity ---
    ai_pool = stage2_pass[:max_ai]
    log(f"[Stage 2 Done] Advancing {len(ai_pool)} finalists to Stage 3.")

    finalists: list[dict[str, Any]] = []
    for comp, profile, fin, warn_issues, _prelim_q, bundle in ai_pool:
        log(f"[Stage 3 Filings + AI + Fair Value] Inspecting {comp.ticker}...")
        filings = edgar.gather_candidate_filings(comp.cik10, lookback_days=news_days)
        news = (bundle or {}).get("news", [])
        latest = fin.years[-1]

        summary_for_ai = {
            "revenue_cagr_pct": fin.revenue_cagr_pct,
            "net_income_cagr_pct": fin.net_income_cagr_pct,
            "eps_cagr_pct": fin.eps_cagr_pct,
            "net_income_dip_years": fin.net_income_dip_years,
            "eps_dip_years": fin.eps_dip_years,
            "debt_increased": fin.debt_increased,
            "debt_yoy_change_pct": fin.debt_yoy_change_pct,
            "cash_yoy_change_pct": fin.cash_yoy_change_pct,
            "capex_yoy_change_pct": fin.capex_yoy_change_pct,
            "cash_allocation": fin.latest_cash_allocation,
            "earnings": (bundle or {}).get("earnings"),
        }
        ai = analyze_candidate(settings, comp.ticker, comp.name, comp.sector, summary_for_ai, filings, news)

        # Hard Reject on bankruptcy / going-concern / accounting fraud
        if ai.get("bankruptcy_or_fraud_flag"):
            hard_rejected.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 3 · Hard Reject",
                    "reasons": [f"Distress/Fraud Flag: {ai.get('bankruptcy_or_fraud_detail', 'Flagged in filings')}"],
                    "issues": [{"rule": "Going Concern / Fraud", "metric": "Filing Check", "value": "Flagged", "trend": "Latest", "reason": ai.get("bankruptcy_or_fraud_detail", ""), "source": "SEC EDGAR + Gemini"}],
                }
            )
            continue

        # Hard drop on guidance cut + major negative news
        if rules["earnings_and_news"].get("drop_on_guidance_cut", True) and ai.get("guidance_status") == "cut":
            warning_list.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 3 · Warning / Review",
                    "reasons": ["Guidance cut detected in recent filing/news"],
                    "issues": [{"rule": "Guidance Cut", "metric": "Outlook", "value": "Cut", "trend": "Quarterly", "reason": ai.get("negative_news_detail") or "Management lowered outlook.", "source": "News + Gemini"}],
                }
            )
            continue

        if rules["earnings_and_news"].get("drop_on_major_negative_news", True) and ai.get("major_negative_news"):
            warning_list.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 3 · Warning / Review",
                    "reasons": [f"Major negative news: {ai.get('negative_news_detail', 'flagged')}"],
                    "issues": [{"rule": "Major Negative News", "metric": "News Risk", "value": "Flagged", "trend": "Recent", "reason": ai.get("negative_news_detail", ""), "source": "Finnhub + Gemini"}],
                }
            )
            continue

        # Debt surge without documented productive reason -> Warning
        debt_tol = float(rules["balance_sheet"].get("debt_increase_tolerance_pct", 5.0))
        if fin.debt_increased and (fin.debt_yoy_change_pct or 0) > debt_tol and not ai.get("debt_increase_approved", True):
            warn_issues.append(
                {
                    "rule": "Unexplained Debt Increase",
                    "metric": "Debt YoY",
                    "value": f"+{fin.debt_yoy_change_pct}%",
                    "trend": "Latest FY",
                    "reason": ai.get("debt_increase_reason", "Unexplained in excerpts."),
                    "source": "SEC EDGAR + Gemini",
                }
            )

        if ai.get("governance_warning"):
            warn_issues.append(
                {
                    "rule": "Governance / Investigation Warning",
                    "metric": "Governance",
                    "value": "Review",
                    "trend": "Recent",
                    "reason": ai.get("governance_warning"),
                    "source": "Finnhub + Gemini",
                }
            )

        # Liquidity (Stock $10M+ daily dollar volume + Options liquidity shown separately!)
        if massive:
            stock_liq = massive.get_stock_liquidity(comp.ticker)
            options_liq = massive.get_options_liquidity(comp.ticker)
        else:
            stock_liq = unavailable_stock_liquidity()
            options_liq = unavailable_options_liquidity()

        if stock_liq.get("meets_10m_min") is False:
            hard_rejected.append(
                {
                    "ticker": comp.ticker,
                    "name": comp.name,
                    "sector": comp.sector,
                    "stage": "Stage 3 · Hard Reject",
                    "reasons": [f"Avg daily dollar volume ${(stock_liq.get('avg_daily_dollar_volume_usd') or 0)/1e6:.1f}M < $10M minimum"],
                    "issues": [{"rule": "Min Stock Liquidity", "metric": "20D Avg $ Volume", "value": f"${(stock_liq.get('avg_daily_dollar_volume_usd') or 0)/1e6:.1f}M", "trend": "20D", "reason": "Below $10M USD daily dollar volume minimum.", "source": "Massive"}],
                }
            )
            continue

        # Valuation, Fair Value, & Dual Scores (0–100 each!)
        mcap = (bundle or {}).get("market_cap_usd") or fin.sec_public_float_usd
        cur_price = stock_liq.get("last_close_usd") or (bundle or {}).get("current_price_usd")
        ev_data = compute_ev_and_yields(mcap, latest.total_debt, latest.cash, latest.ebitda, latest.fcf)
        fv = compute_fair_value(
            profile=profile,
            current_price=cur_price,
            market_cap_usd=mcap,
            shares_out=fin.latest_shares_out,
            fcf_series=[y.fcf for y in fin.years],
            total_debt=latest.total_debt,
            cash=latest.cash,
            equity=latest.equity,
            roe_pct=fin.roe_pct,
            rev_cagr_pct=fin.revenue_cagr_pct,
            eps_cagr_pct=fin.eps_cagr_pct,
        )

        sec_med = sector_medians.get(comp.sector, {})
        q_score, v_score = compute_scores(
            quality_inputs={
                "revenue_cagr_pct": fin.revenue_cagr_pct,
                "eps_cagr_pct": fin.eps_cagr_pct,
                "roe_pct": fin.roe_pct,
                "roic_pct": fin.roic_pct,
                "operating_margin_pct": fin.operating_margin_pct,
                "net_margin_pct": fin.net_margin_pct,
                "assets_gt_liabilities": fin.assets_gt_liabilities,
                "interest_coverage": fin.interest_coverage,
                "debt_to_ebitda": fin.debt_to_ebitda,
                "ocf_to_net_income": fin.ocf_to_net_income,
                "fcf_to_net_income": fin.fcf_to_net_income,
                "consistently_profitable": fin.consistently_profitable,
                "share_dilution_cagr_pct": fin.share_dilution_cagr_pct,
                "warnings_count": len(warn_issues),
            },
            valuation_inputs={
                "upside_pct": fv.get("upside_pct"),
                "fcf_yield_pct": ev_data.get("fcf_yield_pct"),
                "pe": ((bundle or {}).get("ratios") or {}).get("pe"),
                "ev_to_ebitda": ev_data.get("ev_to_ebitda"),
                "peg": ((bundle or {}).get("ratios") or {}).get("peg"),
            },
            profile=profile,
            sector_median=sec_med,
        )

        filing_links = [{"form": f.form, "filing_date": f.filing_date, "url": f.url} for f in filings]
        rec = _format_company_record(
            comp=comp,
            profile=profile,
            fin=fin,
            live=bundle,
            ai=ai,
            filings=filing_links,
            fair_value=fv,
            ev_data=ev_data,
            stock_liq=stock_liq,
            options_liq=options_liq,
            quality_score=q_score,
            valuation_score=v_score,
            sector_median=sec_med,
            status="pass",
            warnings=warn_issues,
        )
        finalists.append(rec)

    # Sort by Financial Quality Score (never drop great expensive stocks!)
    finalists.sort(key=lambda x: (x["scores"]["quality"], x["scores"]["valuation"]), reverse=True)
    final_picks = finalists[:max_picks]

    # Dashboard specialized views
    below_fair_value = sorted(
        [p for p in final_picks if (p.get("fair_value", {}).get("upside_pct") or -999) > 0],
        key=lambda x: x["fair_value"]["upside_pct"],
        reverse=True,
    )
    strong_but_expensive = sorted(
        [p for p in final_picks if p["scores"]["quality"] >= 65 and (p["scores"]["valuation"] < 45 or (p.get("fair_value", {}).get("upside_pct") or 0) <= -15)],
        key=lambda x: x["scores"]["valuation"],
    )

    notices = []
    if not settings.has_finnhub:
        notices.append("FINNHUB_API_KEY not set — live market cap, P/E, P/S, P/B, PEG, quarterly earnings & news disabled.")
    if not settings.has_ai:
        notices.append("GEMINI_API_KEY not set — filing/debt/cash explanations use keyword heuristics.")
    if not settings.has_massive:
        notices.append("Options & 20-day dollar volume: Add optional MASSIVE_API_KEY (free Basic = EOD volume; paid Options add-on = IV/OI/spread).")

    report: dict[str, Any] = {
        "schema_version": 2,
        "run_date": run_date,
        "generated_at_utc": run_dt.isoformat(),
        "index": rules["universe"]["index_name"],
        "mode": {
            "finnhub_enabled": settings.has_finnhub,
            "massive_enabled": settings.has_massive,
            "fmp_enabled": settings.has_fmp,
            "ai_provider": settings.ai_provider,
            "earnings_mode": "quarterly",
            "notices": notices,
        },
        "rules_snapshot": {
            "min_market_cap_b": round(min_mcap / 1e9, 1),
            "min_daily_dollar_volume_m": round(float(rules["universe"].get("min_avg_daily_dollar_volume_usd", 10_000_000)) / 1e6, 1),
            "years_required": years_req,
            "earnings_mode": "Latest Quarterly Beat",
            "max_picks": max_picks,
        },
        "funnel": {
            "sp500_total": total_sp500,
            "screened_universe": len(universe),
            "edgar_insufficient": edgar_missing,
            "stage1_passed": len(stage1_pass),
            "stage2_passed": len(stage2_pass),
            "stage3_passed": len(finalists),
            "warning_count": len(warning_list),
            "hard_rejected_count": len(hard_rejected),
            "final_count": len(final_picks),
        },
        "picks": final_picks,
        "below_fair_value": [p["ticker"] for p in below_fair_value],
        "strong_but_expensive": [p["ticker"] for p in strong_but_expensive],
        "warnings": warning_list[:80],
        "hard_rejected": hard_rejected[:80],
        "dropped_near_misses": (warning_list + hard_rejected)[:80],
        "industry_benchmarks": list_profiles_summary(),
        "sector_medians": sector_medians,
    }

    prev = load_previous_report(run_date)
    report["weekly_changes"] = compute_weekly_changes(report, prev)
    return report
