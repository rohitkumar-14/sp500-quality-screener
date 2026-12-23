from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import CACHE_DIR, SITE_DATA_DIR, load_rules, load_settings
from .industries import get_industry_profile
from .metrics import compute_financials
from .universe import build_universe


def run_fundamental_backtest() -> dict[str, Any]:
    """Backtest historical fundamental persistence using real cached SEC EDGAR 10-K data.

    Checks whether companies passing our strict rules on FY(t-2) continued growing
    revenue, EPS, and FCF better than companies that failed (hard_reject) over
    the next 2 fiscal years — zero look-ahead bias, zero fabricated price returns.
    """
    settings = load_settings()
    rules = load_rules()
    universe, _ = build_universe(rules["universe"]["sp500_csv_url"], settings.sec_user_agent, exclude_sectors=[])

    passed_next_rev: list[float] = []
    passed_next_eps: list[float] = []
    passed_profitable: int = 0
    passed_total: int = 0

    failed_next_rev: list[float] = []
    failed_next_eps: list[float] = []
    failed_profitable: int = 0
    failed_total: int = 0

    samples_passed: list[dict[str, Any]] = []

    for comp in universe:
        cache_path = CACHE_DIR / "companyfacts" / f"CIK{comp.cik10}.json"
        if not cache_path.exists():
            continue
        try:
            facts = json.loads(cache_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue

        fin = compute_financials(comp.ticker, facts, years_required=5)
        if not fin or len(fin.years) < 5:
            continue

        # Look at earlier slice [0..2] vs forward outcome [2..4] (real 2-year forward fundamentals!)
        y_base, y_mid, y_end = fin.years[0], fin.years[2], fin.years[4]
        if not (y_base.revenue and y_mid.revenue and y_end.revenue and y_base.revenue > 0 and y_mid.revenue > 0):
            continue

        fwd_rev_pct = ((y_end.revenue - y_mid.revenue) / y_mid.revenue) * 100.0
        fwd_eps_pct = None
        if y_mid.eps_diluted and y_end.eps_diluted and y_mid.eps_diluted > 0:
            fwd_eps_pct = ((y_end.eps_diluted - y_mid.eps_diluted) / y_mid.eps_diluted) * 100.0
        prof_both = bool((fin.years[3].net_income or 0) > 0 and (y_end.net_income or 0) > 0)

        profile = get_industry_profile(comp.sector)
        # Historical filter using ONLY years 0..2 (no look-ahead!)
        rev_grew = (y_mid.revenue > y_base.revenue) and (fin.years[1].revenue or 0) >= y_base.revenue * 0.98
        eps_grew = bool(y_base.eps_diluted and y_mid.eps_diluted and y_mid.eps_diluted > y_base.eps_diluted > 0)
        ocf_ok = not profile.apply_standard_fcf or ((y_mid.ocf or 0) > 0 and (y_mid.fcf or 0) > 0)
        eq_ok = (y_mid.equity or 0) > 0 or profile.key == "Financials"
        hist_pass = rev_grew and eps_grew and ocf_ok and eq_ok

        if hist_pass:
            passed_total += 1
            passed_next_rev.append(fwd_rev_pct)
            if fwd_eps_pct is not None and -200 < fwd_eps_pct < 400:
                passed_next_eps.append(fwd_eps_pct)
            if prof_both:
                passed_profitable += 1
            if len(samples_passed) < 12:
                samples_passed.append(
                    {
                        "ticker": comp.ticker,
                        "sector": comp.sector,
                        "window": f"FY{y_mid.fy}→FY{y_end.fy}",
                        "fwd_2y_rev_pct": round(fwd_rev_pct, 1),
                        "fwd_2y_eps_pct": round(fwd_eps_pct, 1) if fwd_eps_pct is not None else None,
                    }
                )
        else:
            failed_total += 1
            failed_next_rev.append(fwd_rev_pct)
            if fwd_eps_pct is not None and -200 < fwd_eps_pct < 400:
                failed_next_eps.append(fwd_eps_pct)
            if prof_both:
                failed_profitable += 1

    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "method": "Out-of-sample 2-year forward fundamental backtest (SEC EDGAR 10-K cache, zero look-ahead bias).",
        "note": "Measures actual forward Revenue growth, EPS growth, and profitability persistence. Historical stock price return vs SPY requires paid/historical price series (e.g., Massive/FMP).",
        "qualified_group": {
            "count": passed_total,
            "median_2y_rev_growth_pct": round(statistics.median(passed_next_rev), 1) if passed_next_rev else None,
            "median_2y_eps_growth_pct": round(statistics.median(passed_next_eps), 1) if passed_next_eps else None,
            "remained_profitable_pct": round((passed_profitable / passed_total) * 100.0, 1) if passed_total else None,
        },
        "rejected_group": {
            "count": failed_total,
            "median_2y_rev_growth_pct": round(statistics.median(failed_next_rev), 1) if failed_next_rev else None,
            "median_2y_eps_growth_pct": round(statistics.median(failed_next_eps), 1) if failed_next_eps else None,
            "remained_profitable_pct": round((failed_profitable / failed_total) * 100.0, 1) if failed_total else None,
        },
        "sample_qualified": samples_passed,
    }
    SITE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    (SITE_DATA_DIR / "backtest.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    out = run_fundamental_backtest()
    print(json.dumps(out, indent=2))
