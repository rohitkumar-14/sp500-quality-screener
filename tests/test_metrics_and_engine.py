from __future__ import annotations

from screener.config import load_rules
from screener.engine import _check_stage1
from screener.metrics import compute_financials
from screener.notify import build_telegram_message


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
    if int_exp_vals is None:
        int_exp_vals = [100.0] * 5
    if shares_vals is None:
        shares_vals = [1000.0, 995.0, 990.0, 985.0, 980.0]

    def flow(vals: list[float], unit: str = "USD") -> dict:
        return {
            "units": {
                unit: [
                    {
                        "start": f"{y}-01-01",
                        "end": f"{y}-12-31",
                        "val": v,
                        "form": "10-K",
                        "filed": f"{y+1}-02-15",
                    }
                    for y, v in zip(years, vals)
                ]
            }
        }

    def instant(vals: list[float]) -> dict:
        return {
            "units": {
                "USD": [
                    {
                        "end": f"{y}-12-31",
                        "val": v,
                        "form": "10-K",
                        "filed": f"{y+1}-02-15",
                    }
                    for y, v in zip(years, vals)
                ]
            }
        }

    op_inc = [r * 0.30 for r in rev_vals]
    assets = [100000.0 + i * 5000.0 for i in range(5)]
    liab = [40000.0 + i * 1000.0 for i in range(5)]
    equity = [a - l for a, l in zip(assets, liab)]

    return {
        "entityName": "Test Quality Corp",
        "facts": {
            "us-gaap": {
                "RevenueFromContractWithCustomerExcludingAssessedTax": flow(rev_vals),
                "NetIncomeLoss": flow(ni_vals),
                "EarningsPerShareDiluted": flow(eps_vals, "USD/shares"),
                "OperatingIncomeLoss": flow(op_inc),
                "InterestExpense": flow(int_exp_vals),
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": flow(op_inc),
                "IncomeTaxExpenseBenefit": flow([x * 0.21 for x in op_inc]),
                "NetCashProvidedByUsedInOperatingActivities": flow(ocf_vals),
                "PaymentsToAcquirePropertyPlantAndEquipment": flow(capex_vals),
                "WeightedAverageNumberOfDilutedSharesOutstanding": flow(shares_vals, "shares"),
                "Assets": instant(assets),
                "Liabilities": instant(liab),
                "StockholdersEquity": instant(equity),
                "LongTermDebtNoncurrent": instant(debt_vals),
                "CashAndCashEquivalentsAtCarryingValue": instant([15000.0] * 5),
            },
            "dei": {
                "EntityPublicFloat": {
                    "units": {"USD": [{"end": "2025-12-31", "val": 250_000_000_000.0}]}
                }
            },
        },
    }


def test_strong_company_passes_stage1():
    facts = _make_sample_facts(
        rev_vals=[40000, 46000, 52000, 60000, 70000],
        ni_vals=[10000, 12000, 14000, 16500, 19500],
        eps_vals=[10.0, 12.1, 14.1, 16.8, 19.9],
        ocf_vals=[12000, 14500, 16500, 19000, 22500],
        capex_vals=[2000, 2200, 2500, 3000, 3500],
        debt_vals=[10000, 9500, 9000, 8500, 8000],
    )
    fin = compute_financials("TEST", facts, years_required=5)
    assert fin is not None
    assert fin.revenue_all_growing is True
    assert fin.assets_gt_liabilities is True
    assert fin.interest_coverage is not None and fin.interest_coverage > 5.0
    assert fin.fcf_to_net_income is not None and fin.fcf_to_net_income > 0.7

    passed, reasons, needs_ai = _check_stage1(fin, load_rules())
    assert passed is True, f"Unexpected failure reasons: {reasons}"
    assert needs_ai is False


def test_minor_dip_and_debt_increase_flag_for_stage3():
    facts = _make_sample_facts(
        rev_vals=[40000, 46000, 52000, 60000, 70000],
        ni_vals=[10000, 12000, 14000, 13000, 15500],  # -7.1% dip in FY2024
        eps_vals=[10.0, 12.0, 14.0, 13.2, 15.8],
        ocf_vals=[12000, 14000, 16000, 16000, 19000],
        capex_vals=[2000, 2200, 2500, 4500, 4800],
        debt_vals=[10000, 10000, 10000, 12000, 14000],  # Debt rose YoY
    )
    fin = compute_financials("DIP", facts, years_required=5)
    assert fin is not None
    passed, reasons, needs_ai = _check_stage1(fin, load_rules())
    assert passed is True, f"Minor dip should advance to AI review: {reasons}"
    assert needs_ai is True
    assert fin.debt_increased is True


def test_weak_coverage_and_revenue_drop_rejected():
    facts = _make_sample_facts(
        rev_vals=[40000, 42000, 38000, 41000, 43000],  # Rev dipped in FY2023
        ni_vals=[8000, 8500, 7000, 7500, 8000],
        eps_vals=[8.0, 8.5, 7.0, 7.5, 8.0],
        ocf_vals=[7000, 7500, 6000, 6500, 7000],
        capex_vals=[3000, 3200, 3000, 3200, 3500],
        debt_vals=[25000] * 5,
        int_exp_vals=[6000] * 5,  # Weak interest coverage (~2.15x)
    )
    fin = compute_financials("WEAK", facts, years_required=5)
    assert fin is not None
    passed, reasons, _ = _check_stage1(fin, load_rules())
    assert passed is False
    assert any("Revenue" in r for r in reasons)
    assert any("Interest coverage" in r for r in reasons)


def test_telegram_zero_padding_message():
    report = {
        "run_date": "2026-12-20",
        "funnel": {"screened_universe": 430},
        "picks": [],
    }
    msg = build_telegram_message(report, "https://example.github.io/screener/")
    assert "Passed: <b>0</b> / 430" in msg
    assert "No stocks passed all strict rules this week" in msg
    assert "https://example.github.io/screener/" in msg
