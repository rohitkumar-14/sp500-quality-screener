from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

# Ordered by preference: SEC EDGAR XBRL US-GAAP tags vary across S&P 500 companies.
FLOW_TAGS: dict[str, list[str]] = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "TotalRevenuesAndOtherIncome",
    ],
    "net_income": [
        "NetIncomeLoss",
        "ProfitLoss",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
    ],
    "eps_diluted": [
        "EarningsPerShareDiluted",
    ],
    "operating_income": [
        "OperatingIncomeLoss",
    ],
    "interest_expense": [
        "InterestExpense",
        "InterestExpenseDebt",
        "InterestAndDebtExpense",
    ],
    "income_before_tax": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic",
    ],
    "tax_expense": [
        "IncomeTaxExpenseBenefit",
    ],
    "ocf": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "CapitalExpendituresIncurredButNotYetPaid",
    ],
    "diluted_shares": [
        "WeightedAverageNumberOfDilutedSharesOutstanding",
    ],
}

INSTANT_TAGS: dict[str, list[str]] = {
    "assets": ["Assets"],
    "liabilities": ["Liabilities"],
    "equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ],
    "long_term_debt": [
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligations",
    ],
    "short_term_debt": [
        "ShortTermBorrowings",
        "LongTermDebtCurrent",
        "DebtCurrent",
        "CommercialPaper",
    ],
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsAndShortTermInvestments",
    ],
    "shares_outstanding": [
        "CommonStockSharesOutstanding",
        "EntityCommonStockSharesOutstanding",
    ],
}

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A"}


@dataclass
class YearPoint:
    fy: int
    end_date: str
    revenue: float | None = None
    net_income: float | None = None
    eps_diluted: float | None = None
    operating_income: float | None = None
    interest_expense: float | None = None
    tax_expense: float | None = None
    pretax_income: float | None = None
    ocf: float | None = None
    capex: float | None = None
    fcf: float | None = None
    assets: float | None = None
    liabilities: float | None = None
    equity: float | None = None
    total_debt: float | None = None
    cash: float | None = None
    diluted_shares: float | None = None
    operating_margin_pct: float | None = None


@dataclass
class ComputedFinancials:
    ticker: str
    entity_name: str
    years: list[YearPoint]
    # Summary ratios (latest fiscal year)
    assets_gt_liabilities: bool | None
    debt_to_equity: float | None
    interest_coverage: float | None
    interest_coverage_note: str
    operating_margin_pct: float | None
    operating_margin_5y_delta_pp: float | None
    operating_margin_yoy_delta_pp: float | None
    roe_pct: float | None
    roic_pct: float | None
    ocf_to_net_income: float | None
    fcf_to_net_income: float | None
    share_dilution_cagr_pct: float | None
    revenue_cagr_pct: float | None
    net_income_cagr_pct: float | None
    eps_cagr_pct: float | None
    fcf_cagr_pct: float | None
    # Trend flags for Stage 3 AI verification
    revenue_all_growing: bool
    revenue_dip_years: list[dict[str, Any]]
    net_income_dip_years: list[dict[str, Any]]
    eps_dip_years: list[dict[str, Any]]
    debt_yoy_change_pct: float | None
    debt_increased: bool
    capex_yoy_change_pct: float | None
    sec_public_float_usd: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_date(date_str: str) -> datetime | None:
    try:
        return datetime.strptime(date_str, "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _extract_annual_flow(
    us_gaap: dict[str, Any], tags: list[str], preferred_units: tuple[str, ...] = ("USD", "USD/shares", "shares")
) -> dict[str, float]:
    """Return {end_date: value} for annual (~12-month) 10-K entries.

    Picks the single most complete & up-to-date tag as the primary series so
    we never splice incompatible GAAP definitions across consecutive years.
    """
    per_tag: list[tuple[int, str, int, dict[str, float]]] = []  # (coverage_recent, max_end, -rank, series)

    for rank, tag in enumerate(tags):
        node = us_gaap.get(tag)
        if not node:
            continue
        units = node.get("units", {})
        entries: list[dict[str, Any]] | None = None
        for u in preferred_units:
            if u in units:
                entries = units[u]
                break
        if not entries:
            continue

        tag_series: dict[str, tuple[str, float]] = {}
        for e in entries:
            form = e.get("form", "")
            if form not in ANNUAL_FORMS:
                continue
            start_s = e.get("start")
            end_s = e.get("end")
            val = e.get("val")
            filed = e.get("filed", "")
            if start_s is None or end_s is None or val is None:
                continue
            start_dt = _parse_date(start_s)
            end_dt = _parse_date(end_s)
            if not start_dt or not end_dt:
                continue
            duration = (end_dt - start_dt).days
            if not (330 <= duration <= 400):
                continue

            existing = tag_series.get(end_s)
            if existing is None or filed >= existing[0]:
                tag_series[end_s] = (filed, float(val))

        if tag_series:
            clean = {end: item[1] for end, item in tag_series.items()}
            dates_sorted = sorted(clean.keys())
            max_end = dates_sorted[-1]
            recent_count = sum(1 for d in dates_sorted if d >= "2020-01-01")
            per_tag.append((min(recent_count, 6), max_end, -rank, clean))

    if not per_tag:
        return {}

    # Prefer tag with best recent coverage, then latest reported year, then configured preference rank
    per_tag.sort(key=lambda x: (x[1][:4], x[0], x[2]), reverse=True)
    primary = dict(per_tag[0][3])
    return primary


def _extract_annual_instant(
    us_gaap: dict[str, Any], tags: list[str], preferred_units: tuple[str, ...] = ("USD", "shares")
) -> dict[str, float]:
    """Return {end_date: value} for balance-sheet instant 10-K entries."""
    merged: dict[str, tuple[int, str, float]] = {}

    for rank, tag in enumerate(tags):
        node = us_gaap.get(tag)
        if not node:
            continue
        units = node.get("units", {})
        entries: list[dict[str, Any]] | None = None
        for u in preferred_units:
            if u in units:
                entries = units[u]
                break
        if not entries:
            continue

        for e in entries:
            form = e.get("form", "")
            if form not in ANNUAL_FORMS:
                continue
            end_s = e.get("end")
            val = e.get("val")
            filed = e.get("filed", "")
            if end_s is None or val is None:
                continue
            existing = merged.get(end_s)
            if existing is None:
                merged[end_s] = (rank, filed, float(val))
            else:
                ex_rank, ex_filed, _ = existing
                if rank == ex_rank and filed >= ex_filed:
                    merged[end_s] = (rank, filed, float(val))
                elif rank < ex_rank:
                    merged[end_s] = (rank, filed, float(val))

    return {end: item[2] for end, item in merged.items()}


def _extract_public_float(facts: dict[str, Any]) -> float | None:
    dei = facts.get("facts", {}).get("dei", {})
    node = dei.get("EntityPublicFloat")
    if not node:
        return None
    entries = node.get("units", {}).get("USD", [])
    if not entries:
        return None
    entries = sorted(entries, key=lambda x: x.get("end", ""), reverse=True)
    val = entries[0].get("val")
    return float(val) if val is not None else None


def _pick_by_end_date(series: dict[str, float], target_end: str) -> float | None:
    if target_end in series:
        return series[target_end]
    # Allow small fiscal-calendar shift (±7 days) across tags
    target_dt = _parse_date(target_end)
    if not target_dt:
        return None
    best_key = None
    best_diff = 8
    for k in series:
        k_dt = _parse_date(k)
        if not k_dt:
            continue
        diff = abs((k_dt - target_dt).days)
        if diff < best_diff:
            best_diff = diff
            best_key = k
    return series[best_key] if best_key else None


def _cagr(start: float | None, end: float | None, periods: int) -> float | None:
    if start is None or end is None or periods <= 0 or start <= 0 or end <= 0:
        return None
    return round(((end / start) ** (1.0 / periods) - 1.0) * 100.0, 2)


def _find_dips(years: list[YearPoint], field: str) -> list[dict[str, Any]]:
    dips: list[dict[str, Any]] = []
    for i in range(1, len(years)):
        prev_v = getattr(years[i - 1], field)
        curr_v = getattr(years[i], field)
        if prev_v is None or curr_v is None:
            continue
        if prev_v <= 0:
            if curr_v <= prev_v:
                dips.append({"fy": years[i].fy, "prev": prev_v, "curr": curr_v, "pct_change": -100.0})
            continue
        pct = ((curr_v - prev_v) / abs(prev_v)) * 100.0
        if pct < -0.05:
            dips.append(
                {
                    "fy": years[i].fy,
                    "prev": round(prev_v, 2),
                    "curr": round(curr_v, 2),
                    "pct_change": round(pct, 2),
                }
            )
    return dips


def compute_financials(ticker: str, facts: dict[str, Any], years_required: int = 5) -> ComputedFinancials | None:
    """Parse SEC EDGAR companyfacts JSON into clean 5-year financials and key ratios."""
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    if not us_gaap:
        return None

    rev = _extract_annual_flow(us_gaap, FLOW_TAGS["revenue"], ("USD",))
    ni = _extract_annual_flow(us_gaap, FLOW_TAGS["net_income"], ("USD",))
    eps = _extract_annual_flow(us_gaap, FLOW_TAGS["eps_diluted"], ("USD/shares",))
    op_inc = _extract_annual_flow(us_gaap, FLOW_TAGS["operating_income"], ("USD",))
    int_exp = _extract_annual_flow(us_gaap, FLOW_TAGS["interest_expense"], ("USD",))
    pretax = _extract_annual_flow(us_gaap, FLOW_TAGS["income_before_tax"], ("USD",))
    tax = _extract_annual_flow(us_gaap, FLOW_TAGS["tax_expense"], ("USD",))
    ocf = _extract_annual_flow(us_gaap, FLOW_TAGS["ocf"], ("USD",))
    capex = _extract_annual_flow(us_gaap, FLOW_TAGS["capex"], ("USD",))
    dil_shares = _extract_annual_flow(us_gaap, FLOW_TAGS["diluted_shares"], ("shares",))

    assets = _extract_annual_instant(us_gaap, INSTANT_TAGS["assets"], ("USD",))
    liab = _extract_annual_instant(us_gaap, INSTANT_TAGS["liabilities"], ("USD",))
    equity = _extract_annual_instant(us_gaap, INSTANT_TAGS["equity"], ("USD",))
    lt_debt = _extract_annual_instant(us_gaap, INSTANT_TAGS["long_term_debt"], ("USD",))
    st_debt = _extract_annual_instant(us_gaap, INSTANT_TAGS["short_term_debt"], ("USD",))
    cash = _extract_annual_instant(us_gaap, INSTANT_TAGS["cash"], ("USD",))

    # Pick anchor fiscal-year end dates from revenue & net income
    anchor_dates = sorted(set(rev.keys()) | set(ni.keys()))
    if not anchor_dates:
        return None

    # Deduplicate same fiscal calendar year (keep latest end_date per year if 52/53-week shift creates duplicates)
    by_year: dict[int, str] = {}
    for d in anchor_dates:
        dt = _parse_date(d)
        if not dt:
            continue
        fy = dt.year
        by_year[fy] = d

    selected_years = sorted(by_year.items())[-max(years_required, 5) :]
    if len(selected_years) < years_required:
        return None

    year_points: list[YearPoint] = []
    for fy, end_date in selected_years:
        r = _pick_by_end_date(rev, end_date)
        n = _pick_by_end_date(ni, end_date)
        e = _pick_by_end_date(eps, end_date)
        oi = _pick_by_end_date(op_inc, end_date)
        ie = _pick_by_end_date(int_exp, end_date)
        pt = _pick_by_end_date(pretax, end_date)
        tx = _pick_by_end_date(tax, end_date)
        o = _pick_by_end_date(ocf, end_date)
        cx = _pick_by_end_date(capex, end_date)
        cx_abs = abs(cx) if cx is not None else None
        fcf = (o - cx_abs) if (o is not None and cx_abs is not None) else None

        a = _pick_by_end_date(assets, end_date)
        l = _pick_by_end_date(liab, end_date)
        eq = _pick_by_end_date(equity, end_date)
        # If total liabilities missing but assets and equity exist, derive cleanly
        if l is None and a is not None and eq is not None:
            l = a - eq

        ltd = _pick_by_end_date(lt_debt, end_date) or 0.0
        std = _pick_by_end_date(st_debt, end_date) or 0.0
        has_debt_tag = (_pick_by_end_date(lt_debt, end_date) is not None) or (
            _pick_by_end_date(st_debt, end_date) is not None
        )
        total_debt = (ltd + std) if has_debt_tag else None
        c = _pick_by_end_date(cash, end_date)
        ds = _pick_by_end_date(dil_shares, end_date)
        margin = round((oi / r) * 100.0, 2) if (oi is not None and r is not None and r > 0) else None

        year_points.append(
            YearPoint(
                fy=fy,
                end_date=end_date,
                revenue=r,
                net_income=n,
                eps_diluted=e,
                operating_income=oi,
                interest_expense=abs(ie) if ie is not None else None,
                tax_expense=tx,
                pretax_income=pt,
                ocf=o,
                capex=cx_abs,
                fcf=fcf,
                assets=a,
                liabilities=l,
                equity=eq,
                total_debt=total_debt,
                cash=c,
                diluted_shares=ds,
                operating_margin_pct=margin,
            )
        )

    latest = year_points[-1]
    prev = year_points[-2]
    first = year_points[0]
    periods = len(year_points) - 1

    # Balance sheet checks
    assets_gt_liab: bool | None = None
    if latest.assets is not None and latest.liabilities is not None:
        assets_gt_liab = latest.assets > latest.liabilities

    debt_to_equity: float | None = None
    if latest.total_debt is not None and latest.equity is not None and latest.equity > 0:
        debt_to_equity = round(latest.total_debt / latest.equity, 2)

    # Interest coverage = EBIT / Interest Expense
    interest_coverage: float | None = None
    ic_note = ""
    if latest.operating_income is not None:
        if latest.interest_expense is None or latest.interest_expense <= 1.0:
            interest_coverage = 999.0 if latest.operating_income > 0 else 0.0
            ic_note = "Minimal/no interest expense reported"
        else:
            interest_coverage = round(latest.operating_income / latest.interest_expense, 2)
            ic_note = "EBIT / Interest Expense"
    else:
        ic_note = "Operating income unavailable"

    # Operating margin deltas
    margin_5y = (
        round(latest.operating_margin_pct - first.operating_margin_pct, 2)
        if (latest.operating_margin_pct is not None and first.operating_margin_pct is not None)
        else None
    )
    margin_yoy = (
        round(latest.operating_margin_pct - prev.operating_margin_pct, 2)
        if (latest.operating_margin_pct is not None and prev.operating_margin_pct is not None)
        else None
    )

    # ROE (using average equity when available)
    roe_pct: float | None = None
    if latest.net_income is not None and latest.equity is not None:
        avg_eq = (
            (latest.equity + prev.equity) / 2.0
            if (prev.equity is not None and prev.equity > 0 and latest.equity > 0)
            else latest.equity
        )
        if avg_eq and avg_eq > 0:
            roe_pct = round((latest.net_income / avg_eq) * 100.0, 2)

    # ROIC = NOPAT / Invested Capital (Debt + Equity - Cash)
    roic_pct: float | None = None
    if latest.operating_income is not None and latest.equity is not None:
        eff_tax = 0.21
        if latest.pretax_income and latest.pretax_income > 0 and latest.tax_expense is not None:
            eff_tax = min(max(latest.tax_expense / latest.pretax_income, 0.0), 0.35)
        nopat = latest.operating_income * (1.0 - eff_tax)
        invested_capital = latest.equity + (latest.total_debt or 0.0) - (latest.cash or 0.0)
        if invested_capital > 0:
            roic_pct = round((nopat / invested_capital) * 100.0, 2)

    # Cash conversion
    ocf_to_ni = (
        round(latest.ocf / latest.net_income, 2)
        if (latest.ocf is not None and latest.net_income is not None and latest.net_income > 0)
        else None
    )
    fcf_to_ni = (
        round(latest.fcf / latest.net_income, 2)
        if (latest.fcf is not None and latest.net_income is not None and latest.net_income > 0)
        else None
    )

    # Debt & CapEx YoY changes
    debt_yoy_pct: float | None = None
    debt_increased = False
    if latest.total_debt is not None and prev.total_debt is not None:
        if prev.total_debt > 0:
            debt_yoy_pct = round(((latest.total_debt - prev.total_debt) / prev.total_debt) * 100.0, 2)
            debt_increased = debt_yoy_pct > 0
        elif latest.total_debt > prev.total_debt:
            debt_yoy_pct = 100.0
            debt_increased = True

    capex_yoy_pct: float | None = None
    if latest.capex is not None and prev.capex is not None and prev.capex > 0:
        capex_yoy_pct = round(((latest.capex - prev.capex) / prev.capex) * 100.0, 2)

    rev_dips = _find_dips(year_points, "revenue")
    ni_dips = _find_dips(year_points, "net_income")
    eps_dips = _find_dips(year_points, "eps_diluted")

    # Require non-null revenue/NI/EPS across window for strict check
    has_full_rev = all(y.revenue is not None and y.revenue > 0 for y in year_points)

    return ComputedFinancials(
        ticker=ticker,
        entity_name=facts.get("entityName", ticker),
        years=year_points,
        assets_gt_liabilities=assets_gt_liab,
        debt_to_equity=debt_to_equity,
        interest_coverage=interest_coverage,
        interest_coverage_note=ic_note,
        operating_margin_pct=latest.operating_margin_pct,
        operating_margin_5y_delta_pp=margin_5y,
        operating_margin_yoy_delta_pp=margin_yoy,
        roe_pct=roe_pct,
        roic_pct=roic_pct,
        ocf_to_net_income=ocf_to_ni,
        fcf_to_net_income=fcf_to_ni,
        share_dilution_cagr_pct=_cagr(first.diluted_shares, latest.diluted_shares, periods),
        revenue_cagr_pct=_cagr(first.revenue, latest.revenue, periods),
        net_income_cagr_pct=_cagr(first.net_income, latest.net_income, periods),
        eps_cagr_pct=_cagr(first.eps_diluted, latest.eps_diluted, periods),
        fcf_cagr_pct=_cagr(first.fcf, latest.fcf, periods),
        revenue_all_growing=has_full_rev and len(rev_dips) == 0,
        revenue_dip_years=rev_dips,
        net_income_dip_years=ni_dips,
        eps_dip_years=eps_dips,
        debt_yoy_change_pct=debt_yoy_pct,
        debt_increased=debt_increased,
        capex_yoy_change_pct=capex_yoy_pct,
        sec_public_float_usd=_extract_public_float(facts),
    )
