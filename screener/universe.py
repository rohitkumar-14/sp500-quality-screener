from __future__ import annotations

import csv
import io
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from .config import CACHE_DIR

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
DEFAULT_CACHE_TTL_SEC = 7 * 24 * 3600  # 7 days


@dataclass
class CompanyRef:
    ticker: str
    name: str
    sector: str
    sub_industry: str
    cik10: str


def _normalize_ticker(symbol: str) -> str:
    # S&P 500 CSV sometimes uses BRK.B while SEC uses BRK-B
    return symbol.strip().upper().replace(".", "-")


def _is_fresh(path: Path, ttl_sec: int = DEFAULT_CACHE_TTL_SEC) -> bool:
    if not path.exists():
        return False
    return (time.time() - path.stat().st_mtime) < ttl_sec


def load_sp500_constituents(csv_url: str, timeout: int = 20) -> list[dict[str, str]]:
    """Fetch S&P 500 list from a maintained public CSV feed (no HTML scraping)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / "sp500_constituents.csv"

    text = ""
    if _is_fresh(cache_path, ttl_sec=3 * 24 * 3600):
        text = cache_path.read_text(encoding="utf-8")
    else:
        try:
            resp = requests.get(csv_url, timeout=timeout)
            resp.raise_for_status()
            text = resp.text
            cache_path.write_text(text, encoding="utf-8")
        except requests.RequestException:
            if cache_path.exists():
                text = cache_path.read_text(encoding="utf-8")
            else:
                raise

    reader = csv.DictReader(io.StringIO(text))
    rows: list[dict[str, str]] = []
    for row in reader:
        symbol = (row.get("Symbol") or row.get("symbol") or "").strip()
        if not symbol:
            continue
        rows.append(
            {
                "ticker": symbol.upper(),
                "sec_ticker": _normalize_ticker(symbol),
                "name": (row.get("Security") or row.get("Name") or symbol).strip(),
                "sector": (row.get("GICS Sector") or row.get("Sector") or "Unknown").strip(),
                "sub_industry": (row.get("GICS Sub-Industry") or "").strip(),
                "cik": (row.get("CIK") or "").strip(),
            }
        )
    return rows


def load_sec_ticker_map(user_agent: str, timeout: int = 20) -> dict[str, str]:
    """Load official SEC ticker -> 10-digit CIK map (free, no login/API key)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / "sec_company_tickers.json"

    data: dict[str, Any]
    if _is_fresh(cache_path):
        data = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        try:
            resp = requests.get(
                SEC_TICKERS_URL,
                headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            cache_path.write_text(json.dumps(data), encoding="utf-8")
        except requests.RequestException:
            if cache_path.exists():
                data = json.loads(cache_path.read_text(encoding="utf-8"))
            else:
                raise

    mapping: dict[str, str] = {}
    for entry in data.values():
        t = str(entry.get("ticker", "")).strip().upper()
        cik = entry.get("cik_str")
        if t and cik is not None:
            mapping[t] = str(cik).zfill(10)
    return mapping


def build_universe(
    csv_url: str,
    user_agent: str,
    exclude_sectors: list[str] | None = None,
    only_tickers: list[str] | None = None,
    limit: int | None = None,
) -> tuple[list[CompanyRef], int]:
    """Return (filtered CompanyRef list, total raw S&P 500 count)."""
    constituents = load_sp500_constituents(csv_url)
    total_raw = len(constituents)
    cik_map = load_sec_ticker_map(user_agent)

    excluded = {s.strip().lower() for s in (exclude_sectors or [])}
    allow_set = {t.strip().upper().replace(".", "-") for t in only_tickers} if only_tickers else None

    companies: list[CompanyRef] = []
    for row in constituents:
        norm = row["sec_ticker"]
        if allow_set is not None and norm not in allow_set and row["ticker"] not in allow_set:
            continue
        if allow_set is None and row["sector"].lower() in excluded:
            continue

        cik10 = cik_map.get(norm) or cik_map.get(row["ticker"]) or ""
        if not cik10 and row["cik"].isdigit():
            cik10 = row["cik"].zfill(10)
        if not cik10:
            continue

        companies.append(
            CompanyRef(
                ticker=norm,
                name=row["name"],
                sector=row["sector"],
                sub_industry=row["sub_industry"],
                cik10=cik10,
            )
        )

    if limit is not None and limit > 0:
        companies = companies[:limit]
    return companies, total_raw
