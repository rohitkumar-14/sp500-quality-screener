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
        "InterestAndDividendIncomeOperating",
        "TotalRevenuesAndOtherIncome",
    ],
    "gross_profit": [
        "GrossProfit",
    ],
    "cost_of_revenue": [
        "CostOfRevenue",
        "CostOfGoodsAndServicesSold",
        "CostOfGoodsSold",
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
    "da": [
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
        "Depreciation",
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
    "acquisitions": [
        "PaymentsToAcquireBusinessesNetOfCashAcquired",
        "PaymentsToAcquireBusinessesGross",
    ],
    "buybacks": [
        "PaymentsForRepurchaseOfCommonStock",
        "PaymentsForRepurchaseOfEquity",
    ],
    "dividends": [
        "PaymentsOfDividendsCommonStock",
        "PaymentsOfDividends",
    ],
    "debt_issued": [
        "ProceedsFromIssuanceOfLongTermDebt",
        "ProceedsFromDebtNetOfIssuanceCosts",
    ],
    "debt_repaid": [
        "RepaymentsOfLongTermDebt",
        "RepaymentsOfDebt",
    ],
    "sbc": [
        "ShareBasedCompensation",
        "AllocatedShareBasedCompensationExpense",
    ],
    "diluted_shares": [
        "WeightedAverageNumberOfDilutedSharesOutstanding",
    ],
}

INSTANT_TAGS: dict[str, list[str]] = {
    "assets": ["Assets"],
    "current_assets": ["AssetsCurrent"],
    "liabilities": ["Liabilities"],
    "current_liabilities": ["LiabilitiesCurrent"],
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
    "accounts_receivable": [
        "AccountsReceivableNetCurrent",
        "ReceivablesNetCurrent",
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
    gross_profit: float | None = None
    net_income: float | None = None
    eps_diluted: float | None = None
    operating_income: float | None = None
    da: float | None = None
    ebitda: float | None = None
    interest_expense: float | None = None
    tax_expense: float | None = None
    pretax_income: float | None = None
    ocf: float | None = None
    capex: float | None = None
    fcf: float | None = None
    acquisitions: float | None = None
    buybacks: float | None = None
    dividends: float | None = None
    debt_issued: float | None = None
    debt_repaid: float | None = None
    sbc: float | None = None
    assets: float | None = None
    current_assets: float | None = None
    noncurrent_assets: float | None = None
    liabilities: float | None = None
    current_liabilities: float | None = None
    noncurrent_liabilities: float | None = None
    equity: float | None = None
    total_debt: float | None = None
    cash: float | None = None
    accounts_receivable: float | None = None
    diluted_shares: float | None = None
    gross_margin_pct: float | None = None
    operating_margin_pct: float | None = None
    net_margin_pct: float | None = None


@dataclass
class ComputedFinancials:
    ticker: str
    entity_name: str
    latest_period_end: str
    data_source: str
    years: list[YearPoint]
    # Balance sheet & liquidity
    assets_gt_liabilities: bool | None
    current_ratio: float | None
    lt_assets_gt_lt_liabilities: bool | None
    negative_equity: bool
    debt_to_equity: float | None
    debt_to_ebitda: float | None
    interest_coverage: float | None
    interest_coverage_note: str
    # Margins & profitability
    gross_margin_pct: float | None
    gross_margin_5y_delta_pp: float | None
    operating_margin_pct: float | None
    operating_margin_5y_delta_pp: float | None
    operating_margin_yoy_delta_pp: float | None
    net_margin_pct: float | None
    roe_pct: float | None
    roic_pct: float | None
    consistently_profitable: bool
    # Cash flow & earnings quality
    ocf_to_net_income: float | None
    fcf_to_net_income: float | None
    fcf_margin_pct: float | None
    negative_ocf_years: int
    negative_fcf_years: int
    sbc_pct_revenue: float | None
    ar_yoy_pct: float | None
    rev_yoy_pct: float | None
    ar_minus_rev_gap_pp: float | None
    share_dilution_cagr_pct: float | None
    # Growth & CAGRs
    revenue_cagr_pct: float | None
    net_income_cagr_pct: float | None
    eps_cagr_pct: float | None
    fcf_cagr_pct: float | None
    revenue_all_growing: bool
    max_consecutive_rev_declines: int
    margin_declining_multi_year: bool
    revenue_dip_years: list[dict[str, Any]]
    net_income_dip_years: list[dict[str, Any]]
    eps_dip_years: list[dict[str, Any]]
    # Debt & cash changes + allocation
    debt_yoy_change_pct: float | None
    debt_increased: bool
    cash_yoy_change_pct: float | None
    capex_yoy_change_pct: float | None
    latest_cash_allocation: dict[str, float | None]
    latest_shares_out: float | None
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
    """Return {end_date: value} for annual (~12-month) 10-K entries using consistent tag selection."""
    per_tag: list[tuple[int, str, int, dict[str, float]]] = []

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
            if e.get("form", "") not in ANNUAL_FORMS:
                continue
            start_s, end_s, val, filed = e.get("start"), e.get("end"), e.get("val"), e.get("filed", "")
            if start_s is None or end_s is None or val is None:
                continue
            start_dt, end_dt = _parse_date(start_s), _parse_date(end_s)
            if not start_dt or not end_dt or not (330 <= (end_dt - start_dt).days <= 400):
                continue
            existing = tag_series.get(end_s)
            if existing is None or filed >= existing[0]:
                tag_series[end_s] = (filed, float(val))

        if tag_series:
            clean = {end: item[1] for end, item in tag_series.items()}
            dates_sorted = sorted(clean.keys())
            recent_count = sum(1 for d in dates_sorted if d >= "2020-01-01")
            per_tag.append((min(recent_count, 6), dates_sorted[-1], -rank, clean))

    if not per_tag:
        return {}
    per_tag.sort(key=lambda x: (x[1][:4], x[0], x[2]), reverse=True)
    return dict(per_tag[0][3])


def _extract_annual_instant(
    us_gaap: dict[str, Any], tags: list[str], preferred_units: tuple[str, ...] = ("USD", "shares")
) -> dict[str, float]:
    """Return {end_date: value} for balance-sheet instant 10-K entries using consistent tag selection."""
    per_tag: list[tuple[int, str, int, dict[str, float]]] = []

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
            if e.get("form", "") not in ANNUAL_FORMS:
                continue
            end_s, val, filed = e.get("end"), e.get("val"), e.get("filed", "")
            if end_s is None or val is None:
                continue
            existing = tag_series.get(end_s)
            if existing is None or filed >= existing[0]:
                tag_series[end_s] = (filed, float(val))

        if tag_series:
            clean = {end: item[1] for end, item in tag_series.items()}
            dates_sorted = sorted(clean.keys())
            recent_count = sum(1 for d in dates_sorted if d >= "2020-01-01")
            per_tag.append((min(recent_count, 6), dates_sorted[-1], -rank, clean))

    if not per_tag:
        return {}
    per_tag.sort(key=lambda x: (x[1][:4], x[0], x[2]), reverse=True)
    return dict(per_tag[0][3])


def _extract_public_float(facts: dict[str, Any]) -> float | None:
    node = facts.get("facts", {}).get("dei", {}).get("EntityPublicFloat")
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
    target_dt = _parse_date(target_end)
    if not target_dt:
        return None
    best_key, best_diff = None, 8
    for k in series:
        k_dt = _parse_date(k)
        if not k_dt:
            continue
        diff = abs((k_dt - target_dt).days)
        if diff < best_diff:
            best_diff, best_key = diff, k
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
            dips.append({"fy": years[i].fy, "prev": round(prev_v, 2), "curr": round(curr_v, 2), "pct_change": round(pct, 2)})
    return dips


def _max_consecutive_declines(years: list[YearPoint], field: str) -> int:
    max_run = 0
    run = 0
    for i in range(1, len(years)):
        p, c = getattr(years[i - 1], field), getattr(years[i], field)
        if p is not None and c is not None and c < p:
            run += 1
            max_run = max(max_run, run)
        else:
            run = 0
    return max_run


def _pct_change(prev: float | None, curr: float | None) -> float | None:
    if prev is None or curr is None or prev <= 0:
        return None
    return round(((curr - prev) / abs(prev)) * 100.0, 2)


def compute_financials(ticker: str, facts: dict[str, Any], years_required: int = 5) -> ComputedFinancials | None:
    """Parse SEC EDGAR companyfacts JSON into clean 5-year financials, cash-allocation & quality ratios."""
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    if not us_gaap:
        return None

    rev = _extract_annual_flow(us_gaap, FLOW_TAGS["revenue"], ("USD",))
    gp = _extract_annual_flow(us_gaap, FLOW_TAGS["gross_profit"], ("USD",))
    cor = _extract_annual_flow(us_gaap, FLOW_TAGS["cost_of_revenue"], ("USD",))
    ni = _extract_annual_flow(us_gaap, FLOW_TAGS["net_income"], ("USD",))
    eps = _extract_annual_flow(us_gaap, FLOW_TAGS["eps_diluted"], ("USD/shares",))
    op_inc = _extract_annual_flow(us_gaap, FLOW_TAGS["operating_income"], ("USD",))
    da = _extract_annual_flow(us_gaap, FLOW_TAGS["da"], ("USD",))
    int_exp = _extract_annual_flow(us_gaap, FLOW_TAGS["interest_expense"], ("USD",))
    pretax = _extract_annual_flow(us_gaap, FLOW_TAGS["income_before_tax"], ("USD",))
    tax = _extract_annual_flow(us_gaap, FLOW_TAGS["tax_expense"], ("USD",))
    ocf = _extract_annual_flow(us_gaap, FLOW_TAGS["ocf"], ("USD",))
    capex = _extract_annual_flow(us_gaap, FLOW_TAGS["capex"], ("USD",))
    acq = _extract_annual_flow(us_gaap, FLOW_TAGS["acquisitions"], ("USD",))
    buybacks = _extract_annual_flow(us_gaap, FLOW_TAGS["buybacks"], ("USD",))
    dividends = _extract_annual_flow(us_gaap, FLOW_TAGS["dividends"], ("USD",))
    debt_iss = _extract_annual_flow(us_gaap, FLOW_TAGS["debt_issued"], ("USD",))
    debt_rep = _extract_annual_flow(us_gaap, FLOW_TAGS["debt_repaid"], ("USD",))
    sbc = _extract_annual_flow(us_gaap, FLOW_TAGS["sbc"], ("USD",))
    dil_shares = _extract_annual_flow(us_gaap, FLOW_TAGS["diluted_shares"], ("shares",))

    assets = _extract_annual_instant(us_gaap, INSTANT_TAGS["assets"], ("USD",))
    cur_assets = _extract_annual_instant(us_gaap, INSTANT_TAGS["current_assets"], ("USD",))
    liab = _extract_annual_instant(us_gaap, INSTANT_TAGS["liabilities"], ("USD",))
    cur_liab = _extract_annual_instant(us_gaap, INSTANT_TAGS["current_liabilities"], ("USD",))
    equity = _extract_annual_instant(us_gaap, INSTANT_TAGS["equity"], ("USD",))
    lt_debt = _extract_annual_instant(us_gaap, INSTANT_TAGS["long_term_debt"], ("USD",))
    st_debt = _extract_annual_instant(us_gaap, INSTANT_TAGS["short_term_debt"], ("USD",))
    cash = _extract_annual_instant(us_gaap, INSTANT_TAGS["cash"], ("USD",))
    ar = _extract_annual_instant(us_gaap, INSTANT_TAGS["accounts_receivable"], ("USD",))
    shares_out = _extract_annual_instant(us_gaap, INSTANT_TAGS["shares_outstanding"], ("shares",))

    anchor_dates = sorted(set(rev.keys()) | set(ni.keys()))
    if not anchor_dates:
        return None

    by_year: dict[int, str] = {}
    for d in anchor_dates:
        dt = _parse_date(d)
        if dt:
            by_year[dt.year] = d

    selected_years = sorted(by_year.items())[-max(years_required, 5) :]
    if len(selected_years) < years_required:
        return None

    year_points: list[YearPoint] = []
    for fy, end_date in selected_years:
        r = _pick_by_end_date(rev, end_date)
        g_val = _pick_by_end_date(gp, end_date)
        if g_val is None and r is not None:
            c_val = _pick_by_end_date(cor, end_date)
            if c_val is not None:
                g_val = r - c_val
        n = _pick_by_end_date(ni, end_date)
        e = _pick_by_end_date(eps, end_date)
        oi = _pick_by_end_date(op_inc, end_date)
        da_v = _pick_by_end_date(da, end_date)
        da_abs = abs(da_v) if da_v is not None else None
        ebitda = (oi + da_abs) if (oi is not None and da_abs is not None) else oi
        ie = _pick_by_end_date(int_exp, end_date)
        pt = _pick_by_end_date(pretax, end_date)
        tx = _pick_by_end_date(tax, end_date)
        o = _pick_by_end_date(ocf, end_date)
        cx = _pick_by_end_date(capex, end_date)
        cx_abs = abs(cx) if cx is not None else None
        fcf = (o - cx_abs) if (o is not None and cx_abs is not None) else o

        a = _pick_by_end_date(assets, end_date)
        ca = _pick_by_end_date(cur_assets, end_date)
        nca = (a - ca) if (a is not None and ca is not None) else None
        l = _pick_by_end_date(liab, end_date)
        cl = _pick_by_end_date(cur_liab, end_date)
        eq = _pick_by_end_date(equity, end_date)
        if l is None and a is not None and eq is not None:
            l = a - eq
        ncl = (l - cl) if (l is not None and cl is not None) else None

        ltd = _pick_by_end_date(lt_debt, end_date)
        std = _pick_by_end_date(st_debt, end_date)
        has_debt = (ltd is not None) or (std is not None)
        total_debt = ((ltd or 0.0) + (std or 0.0)) if has_debt else None

        c_cash = _pick_by_end_date(cash, end_date)
        ar_v = _pick_by_end_date(ar, end_date)
        ds = _pick_by_end_date(dil_shares, end_date)
        if ds is None:
            ds = _pick_by_end_date(shares_out, end_date)

        gm = round((g_val / r) * 100.0, 2) if (g_val is not None and r and r > 0) else None
        om = round((oi / r) * 100.0, 2) if (oi is not None and r and r > 0) else None
        nm = round((n / r) * 100.0, 2) if (n is not None and r and r > 0) else None

        year_points.append(
            YearPoint(
                fy=fy,
                end_date=end_date,
                revenue=r,
                gross_profit=g_val,
                net_income=n,
                eps_diluted=e,
                operating_income=oi,
                da=da_abs,
                ebitda=ebitda,
                interest_expense=abs(ie) if ie is not None else None,
                tax_expense=tx,
                pretax_income=pt,
                ocf=o,
                capex=cx_abs,
                fcf=fcf,
                acquisitions=abs(_pick_by_end_date(acq, end_date)) if _pick_by_end_date(acq, end_date) is not None else None,
                buybacks=abs(_pick_by_end_date(buybacks, end_date)) if _pick_by_end_date(buybacks, end_date) is not None else None,
                dividends=abs(_pick_by_end_date(dividends, end_date)) if _pick_by_end_date(dividends, end_date) is not None else None,
                debt_issued=abs(_pick_by_end_date(debt_iss, end_date)) if _pick_by_end_date(debt_iss, end_date) is not None else None,
                debt_repaid=abs(_pick_by_end_date(debt_rep, end_date)) if _pick_by_end_date(debt_rep, end_date) is not None else None,
                sbc=abs(_pick_by_end_date(sbc, end_date)) if _pick_by_end_date(sbc, end_date) is not None else None,
                assets=a,
                current_assets=ca,
                noncurrent_assets=nca,
                liabilities=l,
                current_liabilities=cl,
                noncurrent_liabilities=ncl,
                equity=eq,
                total_debt=total_debt,
                cash=c_cash,
                accounts_receivable=ar_v,
                diluted_shares=ds,
                gross_margin_pct=gm,
                operating_margin_pct=om,
                net_margin_pct=nm,
            )
        )

    latest, prev, first = year_points[-1], year_points[-2], year_points[0]
    periods = len(year_points) - 1

    assets_gt_liab = (latest.assets > latest.liabilities) if (latest.assets is not None and latest.liabilities is not None) else None
    current_ratio = round(latest.current_assets / latest.current_liabilities, 2) if (latest.current_assets is not None and latest.current_liabilities and latest.current_liabilities > 0) else None
    lt_assets_gt_lt_liab = (latest.noncurrent_assets > latest.noncurrent_liabilities) if (latest.noncurrent_assets is not None and latest.noncurrent_liabilities is not None) else None
    neg_equity = (latest.equity is not None and latest.equity < 0)

    d_to_e = round(latest.total_debt / latest.equity, 2) if (latest.total_debt is not None and latest.equity and latest.equity > 0) else None
    d_to_ebitda = round(latest.total_debt / latest.ebitda, 2) if (latest.total_debt is not None and latest.ebitda and latest.ebitda > 0) else None

    interest_coverage = None
    ic_note = "Operating income unavailable"
    if latest.operating_income is not None:
        if latest.interest_expense is None or latest.interest_expense <= 1.0:
            interest_coverage = 999.0 if latest.operating_income > 0 else 0.0
            ic_note = "Minimal/no interest expense reported"
        else:
            interest_coverage = round(latest.operating_income / latest.interest_expense, 2)
            ic_note = "EBIT / Interest Expense"

    gm_5y = round(latest.gross_margin_pct - first.gross_margin_pct, 2) if (latest.gross_margin_pct is not None and first.gross_margin_pct is not None) else None
    om_5y = round(latest.operating_margin_pct - first.operating_margin_pct, 2) if (latest.operating_margin_pct is not None and first.operating_margin_pct is not None) else None
    om_yoy = round(latest.operating_margin_pct - prev.operating_margin_pct, 2) if (latest.operating_margin_pct is not None and prev.operating_margin_pct is not None) else None

    roe_pct = None
    if latest.net_income is not None and latest.equity is not None and latest.equity > 0:
        avg_eq = (latest.equity + prev.equity) / 2.0 if (prev.equity and prev.equity > 0) else latest.equity
        roe_pct = round((latest.net_income / avg_eq) * 100.0, 2)

    roic_pct = None
    if latest.operating_income is not None and latest.equity is not None:
        eff_tax = 0.21
        if latest.pretax_income and latest.pretax_income > 0 and latest.tax_expense is not None:
            eff_tax = min(max(latest.tax_expense / latest.pretax_income, 0.0), 0.35)
        invested_capital = latest.equity + (latest.total_debt or 0.0) - (latest.cash or 0.0)
        if invested_capital > 0:
            roic_pct = round((latest.operating_income * (1.0 - eff_tax) / invested_capital) * 100.0, 2)

    ocf_to_ni = round(latest.ocf / latest.net_income, 2) if (latest.ocf is not None and latest.net_income and latest.net_income > 0) else None
    fcf_to_ni = round(latest.fcf / latest.net_income, 2) if (latest.fcf is not None and latest.net_income and latest.net_income > 0) else None
    fcf_margin = round((latest.fcf / latest.revenue) * 100.0, 2) if (latest.fcf is not None and latest.revenue and latest.revenue > 0) else None

    neg_ocf_years = sum(1 for y in year_points if y.ocf is not None and y.ocf < 0)
    neg_fcf_years = sum(1 for y in year_points if y.fcf is not None and y.fcf < 0)
    consistently_prof = all(y.net_income is not None and y.net_income > 0 for y in year_points)

    sbc_pct_rev = round((latest.sbc / latest.revenue) * 100.0, 2) if (latest.sbc is not None and latest.revenue and latest.revenue > 0) else None
    ar_yoy = _pct_change(prev.accounts_receivable, latest.accounts_receivable)
    rev_yoy = _pct_change(prev.revenue, latest.revenue)
    ar_gap = round(ar_yoy - rev_yoy, 2) if (ar_yoy is not None and rev_yoy is not None) else None

    debt_yoy_pct = _pct_change(prev.total_debt, latest.total_debt)
    debt_increased = bool(debt_yoy_pct is not None and debt_yoy_pct > 0) or (
        latest.total_debt is not None and prev.total_debt == 0 and latest.total_debt > 0
    )
    if debt_yoy_pct is None and debt_increased:
        debt_yoy_pct = 100.0

    cash_yoy_pct = _pct_change(prev.cash, latest.cash)
    capex_yoy_pct = _pct_change(prev.capex, latest.capex)

    rev_dips = _find_dips(year_points, "revenue")
    ni_dips = _find_dips(year_points, "net_income")
    eps_dips = _find_dips(year_points, "eps_diluted")
    max_consec_rev_down = _max_consecutive_declines(year_points, "revenue")
    margin_declines = _max_consecutive_declines(year_points, "operating_margin_pct")
    ni_declines = _max_consecutive_declines(year_points, "net_income")
    margin_declining_multi = (margin_declines >= 3 and ni_declines >= 2)

    has_full_rev = all(y.revenue is not None and y.revenue > 0 for y in year_points)

    return ComputedFinancials(
        ticker=ticker,
        entity_name=facts.get("entityName", ticker),
        latest_period_end=latest.end_date,
        data_source="SEC EDGAR (10-K XBRL)",
        years=year_points,
        assets_gt_liabilities=assets_gt_liab,
        current_ratio=current_ratio,
        lt_assets_gt_lt_liabilities=lt_assets_gt_lt_liab,
        negative_equity=neg_equity,
        debt_to_equity=d_to_e,
        debt_to_ebitda=d_to_ebitda,
        interest_coverage=interest_coverage,
        interest_coverage_note=ic_note,
        gross_margin_pct=latest.gross_margin_pct,
        gross_margin_5y_delta_pp=gm_5y,
        operating_margin_pct=latest.operating_margin_pct,
        operating_margin_5y_delta_pp=om_5y,
        operating_margin_yoy_delta_pp=om_yoy,
        net_margin_pct=latest.net_margin_pct,
        roe_pct=roe_pct,
        roic_pct=roic_pct,
        consistently_profitable=consistently_prof,
        ocf_to_net_income=ocf_to_ni,
        fcf_to_net_income=fcf_to_ni,
        fcf_margin_pct=fcf_margin,
        negative_ocf_years=neg_ocf_years,
        negative_fcf_years=neg_fcf_years,
        sbc_pct_revenue=sbc_pct_rev,
        ar_yoy_pct=ar_yoy,
        rev_yoy_pct=rev_yoy,
        ar_minus_rev_gap_pp=ar_gap,
        share_dilution_cagr_pct=_cagr(first.diluted_shares, latest.diluted_shares, periods),
        revenue_cagr_pct=_cagr(first.revenue, latest.revenue, periods),
        net_income_cagr_pct=_cagr(first.net_income, latest.net_income, periods),
        eps_cagr_pct=_cagr(first.eps_diluted, latest.eps_diluted, periods),
        fcf_cagr_pct=_cagr(first.fcf, latest.fcf, periods),
        revenue_all_growing=has_full_rev and len(rev_dips) == 0,
        max_consecutive_rev_declines=max_consec_rev_down,
        margin_declining_multi_year=margin_declining_multi,
        revenue_dip_years=rev_dips,
        net_income_dip_years=ni_dips,
        eps_dip_years=eps_dips,
        debt_yoy_change_pct=debt_yoy_pct,
        debt_increased=debt_increased,
        cash_yoy_change_pct=cash_yoy_pct,
        capex_yoy_change_pct=capex_yoy_pct,
        latest_cash_allocation={
            "ocf": latest.ocf,
            "capex": latest.capex,
            "acquisitions": latest.acquisitions,
            "buybacks": latest.buybacks,
            "dividends": latest.dividends,
            "debt_issued": latest.debt_issued,
            "debt_repaid": latest.debt_repaid,
            "net_cash_change_note": "Exact USD cash flows reported on SEC Form 10-K.",
        },
        latest_shares_out=latest.diluted_shares or _pick_by_end_date(shares_out, latest.end_date),
        sec_public_float_usd=_extract_public_float(facts),
    )
