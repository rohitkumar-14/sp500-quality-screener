from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class IndustryProfile:
    key: str
    label: str
    # Valuation & DCF assumptions
    wacc_pct: float
    terminal_growth_pct: float
    fair_value_method: str  # "dcf" or "justified_pb"
    # Quality & rejection benchmarks
    min_interest_coverage_pass: float
    min_interest_coverage_hard: float
    max_debt_to_ebitda_warn: float
    max_debt_to_ebitda_hard: float
    min_current_ratio_warn: float
    min_current_ratio_hard: float
    min_roe_pct: float
    min_roic_pct: float
    min_fcf_margin_pct: float
    # Special structural exceptions
    apply_debt_ebitda: bool = True
    apply_interest_coverage: bool = True
    apply_current_ratio: bool = True
    apply_standard_fcf: bool = True
    notes: str = ""


PROFILES: dict[str, IndustryProfile] = {
    "Information Technology": IndustryProfile(
        key="Information Technology",
        label="Technology",
        wacc_pct=9.5,
        terminal_growth_pct=3.0,
        fair_value_method="dcf",
        min_interest_coverage_pass=5.0,
        min_interest_coverage_hard=1.5,
        max_debt_to_ebitda_warn=3.5,
        max_debt_to_ebitda_hard=6.0,
        min_current_ratio_warn=1.2,
        min_current_ratio_hard=0.6,
        min_roe_pct=15.0,
        min_roic_pct=14.0,
        min_fcf_margin_pct=12.0,
        notes="Asset-light software/semis; watches SBC & dilution closely and allows data-center/AI CapEx spikes.",
    ),
    "Health Care": IndustryProfile(
        key="Health Care",
        label="Healthcare",
        wacc_pct=8.8,
        terminal_growth_pct=2.5,
        fair_value_method="dcf",
        min_interest_coverage_pass=4.5,
        min_interest_coverage_hard=1.5,
        max_debt_to_ebitda_warn=4.0,
        max_debt_to_ebitda_hard=6.5,
        min_current_ratio_warn=1.1,
        min_current_ratio_hard=0.6,
        min_roe_pct=14.0,
        min_roic_pct=11.0,
        min_fcf_margin_pct=10.0,
        notes="High R&D/patent cycles; tracks gross margin stability and acquisition-driven debt.",
    ),
    "Financials": IndustryProfile(
        key="Financials",
        label="Financials",
        wacc_pct=10.0,
        terminal_growth_pct=2.5,
        fair_value_method="justified_pb",
        min_interest_coverage_pass=0.0,
        min_interest_coverage_hard=0.0,
        max_debt_to_ebitda_warn=999.0,
        max_debt_to_ebitda_hard=999.0,
        min_current_ratio_warn=0.0,
        min_current_ratio_hard=0.0,
        min_roe_pct=11.0,
        min_roic_pct=0.0,
        min_fcf_margin_pct=0.0,
        apply_debt_ebitda=False,
        apply_interest_coverage=False,
        apply_current_ratio=False,
        apply_standard_fcf=False,
        notes="Banks/insurers use customer deposits & leverage as core operating model. Judged on ROE, net margin, equity growth, and justified P/B.",
    ),
    "Consumer Discretionary": IndustryProfile(
        key="Consumer Discretionary",
        label="Consumer",
        wacc_pct=9.2,
        terminal_growth_pct=2.5,
        fair_value_method="dcf",
        min_interest_coverage_pass=4.0,
        min_interest_coverage_hard=1.5,
        max_debt_to_ebitda_warn=4.0,
        max_debt_to_ebitda_hard=6.5,
        min_current_ratio_warn=1.0,
        min_current_ratio_hard=0.55,
        min_roe_pct=15.0,
        min_roic_pct=11.0,
        min_fcf_margin_pct=5.0,
        notes="Retail/consumer cycles; focuses on FCF conversion, inventory/margin discipline, and buybacks.",
    ),
    "Consumer Staples": IndustryProfile(
        key="Consumer Staples",
        label="Consumer",
        wacc_pct=7.8,
        terminal_growth_pct=2.2,
        fair_value_method="dcf",
        min_interest_coverage_pass=4.5,
        min_interest_coverage_hard=1.5,
        max_debt_to_ebitda_warn=4.0,
        max_debt_to_ebitda_hard=6.5,
        min_current_ratio_warn=0.85,
        min_current_ratio_hard=0.5,
        min_roe_pct=15.0,
        min_roic_pct=11.0,
        min_fcf_margin_pct=3.0,
        notes="Steady cash generators; thin retail margins (e.g., Costco) are normal when inventory turns and ROIC stay strong.",
    ),
    "Energy": IndustryProfile(
        key="Energy",
        label="Energy",
        wacc_pct=9.5,
        terminal_growth_pct=2.0,
        fair_value_method="dcf",
        min_interest_coverage_pass=4.0,
        min_interest_coverage_hard=1.5,
        max_debt_to_ebitda_warn=3.0,
        max_debt_to_ebitda_hard=5.0,
        min_current_ratio_warn=1.0,
        min_current_ratio_hard=0.6,
        min_roe_pct=12.0,
        min_roic_pct=10.0,
        min_fcf_margin_pct=6.0,
        notes="Commodity-linked cycles; evaluates balance-sheet cushion, FCF yield, and disciplined CapEx.",
    ),
    "Industrials": IndustryProfile(
        key="Industrials",
        label="Industrials",
        wacc_pct=8.8,
        terminal_growth_pct=2.5,
        fair_value_method="dcf",
        min_interest_coverage_pass=4.0,
        min_interest_coverage_hard=1.5,
        max_debt_to_ebitda_warn=4.0,
        max_debt_to_ebitda_hard=6.5,
        min_current_ratio_warn=1.0,
        min_current_ratio_hard=0.6,
        min_roe_pct=14.0,
        min_roic_pct=11.0,
        min_fcf_margin_pct=6.0,
        notes="Manufacturing/transport/services; tracks operating margin expansion, CapEx productivity, and Debt/EBITDA.",
    ),
    "Utilities": IndustryProfile(
        key="Utilities",
        label="Utilities",
        wacc_pct=7.2,
        terminal_growth_pct=2.0,
        fair_value_method="dcf",
        min_interest_coverage_pass=2.5,
        min_interest_coverage_hard=1.2,
        max_debt_to_ebitda_warn=6.0,
        max_debt_to_ebitda_hard=8.5,
        min_current_ratio_warn=0.7,
        min_current_ratio_hard=0.4,
        min_roe_pct=8.5,
        min_roic_pct=5.5,
        min_fcf_margin_pct=0.0,
        apply_standard_fcf=False,
        notes="Regulated capital-intensive utilities naturally carry higher debt & negative FCF during grid upgrades.",
    ),
    "Real Estate": IndustryProfile(
        key="Real Estate",
        label="Real Estate",
        wacc_pct=8.2,
        terminal_growth_pct=2.2,
        fair_value_method="justified_pb",
        min_interest_coverage_pass=2.5,
        min_interest_coverage_hard=1.2,
        max_debt_to_ebitda_warn=6.5,
        max_debt_to_ebitda_hard=9.0,
        min_current_ratio_warn=0.0,
        min_current_ratio_hard=0.0,
        min_roe_pct=6.0,
        min_roic_pct=5.0,
        min_fcf_margin_pct=0.0,
        apply_current_ratio=False,
        apply_standard_fcf=False,
        notes="REITs distribute most earnings as dividends and hold long-lived property assets; standard current ratio and GAAP net-income FCF rules do not apply blindly.",
    ),
    "Communication Services": IndustryProfile(
        key="Communication Services",
        label="Communication Services",
        wacc_pct=9.0,
        terminal_growth_pct=2.5,
        fair_value_method="dcf",
        min_interest_coverage_pass=4.0,
        min_interest_coverage_hard=1.5,
        max_debt_to_ebitda_warn=4.0,
        max_debt_to_ebitda_hard=6.5,
        min_current_ratio_warn=1.0,
        min_current_ratio_hard=0.55,
        min_roe_pct=13.0,
        min_roic_pct=10.0,
        min_fcf_margin_pct=8.0,
        notes="Covers both asset-light platforms (high ROIC) and capital-heavy telecoms (higher debt).",
    ),
    "Materials": IndustryProfile(
        key="Materials",
        label="Materials",
        wacc_pct=8.8,
        terminal_growth_pct=2.2,
        fair_value_method="dcf",
        min_interest_coverage_pass=4.0,
        min_interest_coverage_hard=1.5,
        max_debt_to_ebitda_warn=3.8,
        max_debt_to_ebitda_hard=6.0,
        min_current_ratio_warn=1.1,
        min_current_ratio_hard=0.6,
        min_roe_pct=12.0,
        min_roic_pct=10.0,
        min_fcf_margin_pct=5.0,
        notes="Chemicals/metals/industrial gases; watches cyclicality, Debt/EBITDA, and margin resilience.",
    ),
}

DEFAULT_PROFILE = PROFILES["Industrials"]


def get_industry_profile(gics_sector: str) -> IndustryProfile:
    if gics_sector in PROFILES:
        return PROFILES[gics_sector]
    s = (gics_sector or "").lower()
    if "tech" in s:
        return PROFILES["Information Technology"]
    if "health" in s:
        return PROFILES["Health Care"]
    if "financ" in s or "bank" in s or "insur" in s:
        return PROFILES["Financials"]
    if "staple" in s:
        return PROFILES["Consumer Staples"]
    if "consumer" in s:
        return PROFILES["Consumer Discretionary"]
    if "energy" in s:
        return PROFILES["Energy"]
    if "util" in s:
        return PROFILES["Utilities"]
    if "real" in s or "reit" in s:
        return PROFILES["Real Estate"]
    if "comm" in s or "media" in s or "telecom" in s:
        return PROFILES["Communication Services"]
    if "mater" in s:
        return PROFILES["Materials"]
    return DEFAULT_PROFILE


def list_profiles_summary() -> list[dict[str, Any]]:
    seen = set()
    items = []
    for key, p in PROFILES.items():
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "sector": key,
                "label": p.label,
                "fair_value_method": p.fair_value_method,
                "wacc_pct": p.wacc_pct,
                "min_interest_coverage_pass": p.min_interest_coverage_pass if p.apply_interest_coverage else None,
                "max_debt_to_ebitda_warn": p.max_debt_to_ebitda_warn if p.apply_debt_ebitda else None,
                "min_roe_pct": p.min_roe_pct,
                "min_roic_pct": p.min_roic_pct if p.min_roic_pct > 0 else None,
                "notes": p.notes,
            }
        )
    return items
