from __future__ import annotations

from screener.config import load_rules
from screener.engine import _evaluate_stage1_dealbreakers
from screener.industries import get_industry_profile
from screener.metrics import compute_financials
from screener.notify import build_telegram_message
from screener.valuation import compute_ev_and_yields, compute_fair_value, compute_scores


def _make_sample_facts(
    rev_vals: list[float],
    ni_vals: list[float],
    eps_vals: list[float],
    ocf_vals: list[float],
    capex_vals: list[float],
    debt_vals: list[float],
    int_exp_vals: list[float] | None = None,
    shares_vals: list[float] | None = None,
) -> dict:
    years = [2021, 2022, 2023, 2024, 2025]
    int_exp_vals = int_exp_vals or [100.0] * 5
    shares_vals = shares_vals or [1000.0, 995.0, 990.0, 985.0, 980.0]

    def flow(vals: list[float], unit: str = "USD") -> dict:
        return {"units": {unit: [{"start": f"{y}-01-01", "end": f"{y}-12-31", "val": v, "form": "10-K", "filed": f"{y+1}-02-15"} for y, v in zip(years, vals)]}}

    def instant(vals: list[float]) -> dict:
        return {"units": {"USD": [{"end": f"{y}-12-31", "val": v, "form": "10-K", "filed": f"{y+1}-02-15"} for y, v in zip(years, vals)]}}

    op_inc = [r * 0.30 for r in rev_vals]
    assets = [100000.0 + i * 5000.0 for i in range(5)]
    liab = [40000.0 + i * 1000.0 for i in range(5)]
    equity = [a - l for a, l in zip(assets, liab)]

    return {
        "entityName": "Test Quality Corp",
        "facts": {
            "us-gaap": {
                "RevenueFromContractWithCustomerExcludingAssessedTax": flow(rev_vals),
                "GrossProfit": flow([r * 0.65 for r in rev_vals]),
                "NetIncomeLoss": flow(ni_vals),
                "EarningsPerShareDiluted": flow(eps_vals, "USD/shares"),
                "OperatingIncomeLoss": flow(op_inc),
                "DepreciationAndAmortization": flow([2000.0] * 5),
                "InterestExpense": flow(int_exp_vals),
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": flow(op_inc),
                "IncomeTaxExpenseBenefit": flow([x * 0.21 for x in op_inc]),
                "NetCashProvidedByUsedInOperatingActivities": flow(ocf_vals),
                "PaymentsToAcquirePropertyPlantAndEquipment": flow(capex_vals),
                "WeightedAverageNumberOfDilutedSharesOutstanding": flow(shares_vals, "shares"),
                "Assets": instant(assets),
                "AssetsCurrent": instant([30000.0] * 5),
                "Liabilities": instant(liab),
                "LiabilitiesCurrent": instant([15000.0] * 5),
                "StockholdersEquity": instant(equity),
                "LongTermDebtNoncurrent": instant(debt_vals),
                "CashAndCashEquivalentsAtCarryingValue": instant([15000.0] * 5),
            },
            "dei": {"EntityPublicFloat": {"units": {"USD": [{"end": "2025-12-31", "val": 250_000_000_000.0}]}}},
        },
    }


def test_strong_tech_company_passes_with_dual_scores_and_dcf():
    facts = _make_sample_facts(
        [40000, 46000, 52000, 60000, 70000],
        [10000, 12000, 14000, 16500, 19500],
        [10.0, 12.1, 14.1, 16.8, 19.9],
        [12000, 14500, 16500, 19000, 22500],
        [2000, 2200, 2500, 3000, 3500],
        [10000, 9500, 9000, 8500, 8000],
    )
    fin = compute_financials("TEST", facts)
    assert fin is not None
    profile = get_industry_profile("Information Technology")
    verdict, hard, warn = _evaluate_stage1_dealbreakers(fin, profile, load_rules())
    assert verdict == "pass", f"Unexpected verdict {verdict}: {hard} {warn}"

    fv = compute_fair_value(profile, 350.0, 343_000.0, 980.0, [y.fcf for y in fin.years], 8000.0, 15000.0, 76000.0, fin.roe_pct, fin.revenue_cagr_pct, fin.eps_cagr_pct)
    assert fv["fair_value_usd"] is not None and fv["fair_value_usd"] > 0
    ev = compute_ev_and_yields(343_000.0, 8000.0, 15000.0, fin.years[-1].ebitda, fin.years[-1].fcf)
    q, v = compute_scores(
        {"revenue_cagr_pct": fin.revenue_cagr_pct, "eps_cagr_pct": fin.eps_cagr_pct, "roe_pct": fin.roe_pct, "roic_pct": fin.roic_pct, "operating_margin_pct": fin.operating_margin_pct, "assets_gt_liabilities": True, "interest_coverage": fin.interest_coverage, "debt_to_ebitda": fin.debt_to_ebitda, "ocf_to_net_income": fin.ocf_to_net_income, "fcf_to_net_income": fin.fcf_to_net_income, "consistently_profitable": True, "share_dilution_cagr_pct": fin.share_dilution_cagr_pct},
        {"upside_pct": fv["upside_pct"], "fcf_yield_pct": ev["fcf_yield_pct"], "pe": 18.0, "ev_to_ebitda": ev["ev_to_ebitda"], "peg": 1.2},
        profile,
    )
    assert 0 <= q <= 100 and 0 <= v <= 100
    assert q >= 75


def test_bank_uses_financials_exception_not_debt_ebitda():
    facts = _make_sample_facts(
        [40000, 44000, 48000, 52000, 56000],
        [10000, 11000, 12000, 13000, 14000],
        [10.0, 11.1, 12.1, 13.2, 14.3],
        [9000, 9500, 10000, 11000, 12000],
        [1000] * 5,
        [250000] * 5,   # Huge bank funding/debt
        [18000] * 5,    # High interest expense (normal for banks!)
    )
    fin = compute_financials("BANK", facts)
    assert fin is not None
    profile = get_industry_profile("Financials")
    verdict, hard, _ = _evaluate_stage1_dealbreakers(fin, profile, load_rules())
    assert verdict == "pass", f"Banks must not be hard-rejected for debt/interest coverage: {hard}"
    fv = compute_fair_value(profile, 100.0, 98_000.0, 980.0, [y.fcf for y in fin.years], 250000.0, 15000.0, 76000.0, fin.roe_pct, fin.revenue_cagr_pct, fin.eps_cagr_pct)
    assert "Justified P/B" in fv["method"]


def test_3yr_revenue_decline_and_low_coverage_hard_rejected():
    facts = _make_sample_facts(
        [50000, 48000, 44000, 40000, 36000],  # 4 consecutive years declining!
        [8000, 7000, 5000, 3000, 2000],
        [8.0, 7.0, 5.0, 3.0, 2.0],
        [-1000, -1500, 1000, 1000, 1000],
        [2000] * 5,
        [80000] * 5,
        [10000] * 5,  # Interest coverage ~1.08x < 1.5x!
    )
    fin = compute_financials("BAD", facts)
    assert fin is not None
    profile = get_industry_profile("Industrials")
    verdict, hard, _ = _evaluate_stage1_dealbreakers(fin, profile, load_rules())
    assert verdict == "hard_reject"
    rules_hit = {i["rule"] for i in hard}
    assert "3+ Yrs Revenue Decline" in rules_hit
    assert "Critical Interest Coverage" in rules_hit


def test_telegram_zero_padding_and_v2_fields():
    report = {
        "run_date": "2026-12-23",
        "funnel": {"screened_universe": 503},
        "picks": [],
        "weekly_changes": {},
    }
    msg = build_telegram_message(report, "https://rohitkumar-14.github.io/sp500/")
    assert "Passed: <b>0</b> / 503" in msg
    assert "No stocks passed all strict rules" in msg
