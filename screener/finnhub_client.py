from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

FINNHUB_BASE = "https://finnhub.io/api/v1"


class FinnhubClient:
    """Official Finnhub REST API client (free tier: 60 calls/min)."""

    def __init__(self, api_key: str, min_interval_sec: float = 1.1, timeout: int = 20):
        self.api_key = api_key
        self.min_interval_sec = min_interval_sec  # ~54 calls/min safely under 60/min cap
        self.timeout = timeout
        self._last_call = 0.0
        self.session = requests.Session()

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_call
        if elapsed < self.min_interval_sec:
            time.sleep(self.min_interval_sec - elapsed)
        self._last_call = time.monotonic()

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        q = dict(params)
        q["token"] = self.api_key
        for attempt in range(3):
            self._throttle()
            try:
                resp = self.session.get(f"{FINNHUB_BASE}{path}", params=q, timeout=self.timeout)
                if resp.status_code == 429:
                    time.sleep(5 * (attempt + 1))
                    continue
                if resp.status_code in (401, 403, 404):
                    return None
                resp.raise_for_status()
                return resp.json()
            except requests.RequestException:
                if attempt == 2:
                    return None
                time.sleep(2 * (attempt + 1))
        return None

    def get_quote(self, ticker: str) -> dict[str, Any]:
        data = self._get("/quote", {"symbol": ticker})
        return data if isinstance(data, dict) else {}

    def get_profile(self, ticker: str) -> dict[str, Any]:
        data = self._get("/stock/profile2", {"symbol": ticker})
        return data if isinstance(data, dict) else {}

    def get_metrics(self, ticker: str) -> dict[str, Any]:
        data = self._get("/stock/metric", {"symbol": ticker, "metric": "all"})
        if isinstance(data, dict):
            return data.get("metric") or {}
        return {}

    def get_recent_earnings_calendar(self, lookback_days: int = 30) -> dict[str, dict[str, Any]]:
        """Fetch earnings calendar covering the last lookback_days (free tier supports ~1 month window)."""
        now = datetime.now(timezone.utc)
        start = (now - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        end = now.strftime("%Y-%m-%d")
        data = self._get("/calendar/earnings", {"from": start, "to": end})
        by_symbol: dict[str, dict[str, Any]] = {}
        if not isinstance(data, dict):
            return by_symbol
        for row in data.get("earningsCalendar", []) or []:
            sym = str(row.get("symbol", "")).upper()
            if not sym:
                continue
            existing = by_symbol.get(sym)
            if existing is None or str(row.get("date", "")) > str(existing.get("date", "")):
                by_symbol[sym] = row
        return by_symbol

    def get_company_earnings(self, ticker: str) -> list[dict[str, Any]]:
        data = self._get("/stock/earnings", {"symbol": ticker, "limit": 4})
        return data if isinstance(data, list) else []

    def get_company_news(self, ticker: str, lookback_days: int = 30, max_items: int = 12) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        start = (now - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        end = now.strftime("%Y-%m-%d")
        data = self._get("/company-news", {"symbol": ticker, "from": start, "to": end})
        if not isinstance(data, list):
            return []
        cleaned: list[dict[str, Any]] = []
        for item in data[: max_items * 2]:
            headline = str(item.get("headline", "")).strip()
            url = str(item.get("url", "")).strip()
            if not headline or not url:
                continue
            ts = item.get("datetime")
            date_str = ""
            if isinstance(ts, (int, float)) and ts > 0:
                date_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
            cleaned.append(
                {
                    "date": date_str,
                    "source": str(item.get("source", "")).strip(),
                    "headline": headline,
                    "summary": str(item.get("summary", "")).strip()[:320],
                    "url": url,
                }
            )
            if len(cleaned) >= max_items:
                break
        return cleaned

    def fetch_stock_bundle(
        self,
        ticker: str,
        lookback_days: int,
        eps_cagr_pct: float | None,
        calendar_entry: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Fetch live market cap, valuation ratios, recent earnings status, and news."""
        profile = self.get_profile(ticker)
        metrics = self.get_metrics(ticker)
        quote = self.get_quote(ticker)
        news = self.get_company_news(ticker, lookback_days=lookback_days)

        # Finnhub profile2 marketCapitalization is in USD millions
        raw_mcap = profile.get("marketCapitalization") or metrics.get("marketCapitalization")
        market_cap_usd = float(raw_mcap) * 1_000_000.0 if raw_mcap else None
        current_price_usd = _safe_float(quote.get("c"))
        if current_price_usd is not None and current_price_usd <= 0:
            current_price_usd = None

        pe = _safe_float(metrics.get("peTTM") or metrics.get("peNormalizedAnnual") or metrics.get("peBasicExclExtraTTM"))
        ps = _safe_float(metrics.get("psTTM") or metrics.get("psAnnual"))
        pb = _safe_float(metrics.get("pbQuarterly") or metrics.get("pbAnnual"))

        # Compute PEG transparently from P/E / 5Y EPS CAGR if both are positive
        peg = None
        if pe is not None and pe > 0 and eps_cagr_pct is not None and eps_cagr_pct > 0:
            peg = round(pe / eps_cagr_pct, 2)

        # Quarterly earnings beat check: ALWAYS inspect the company's MOST RECENT reported quarter
        # (no longer rejects great companies simply because they reported >30 days ago!)
        recent_list = self.get_company_earnings(ticker)
        beats_last_4 = 0
        quarters_checked = 0
        for q in recent_list[:4]:
            qa = _safe_float(q.get("actual"))
            qe = _safe_float(q.get("estimate"))
            if qa is not None and qe is not None:
                quarters_checked += 1
                if qa >= qe:
                    beats_last_4 += 1

        earnings_info: dict[str, Any] = {
            "mode": "quarterly",
            "reported_in_window": bool(calendar_entry),
            "date": "",
            "eps_actual": None,
            "eps_estimate": None,
            "eps_beat": None,
            "revenue_actual": None,
            "revenue_estimate": None,
            "revenue_beat": None,
            "beat_any": None,
            "beats_last_4q": beats_last_4,
            "quarters_checked": quarters_checked,
        }

        if recent_list:
            latest_q = recent_list[0]
            eps_a = _safe_float(latest_q.get("actual"))
            eps_e = _safe_float(latest_q.get("estimate"))
            eps_beat = (eps_a >= eps_e) if (eps_a is not None and eps_e is not None) else None
            earnings_info.update(
                {
                    "date": str(latest_q.get("period", "")),
                    "eps_actual": eps_a,
                    "eps_estimate": eps_e,
                    "eps_beat": eps_beat,
                    "beat_any": eps_beat,
                }
            )

        if calendar_entry:
            rev_a = _safe_float(calendar_entry.get("revenueActual"))
            rev_e = _safe_float(calendar_entry.get("revenueEstimate"))
            rev_beat = (rev_a >= rev_e) if (rev_a is not None and rev_e is not None) else None
            if rev_a is not None:
                earnings_info["revenue_actual"] = rev_a
                earnings_info["revenue_estimate"] = rev_e
                earnings_info["revenue_beat"] = rev_beat
            if earnings_info["beat_any"] is None and rev_beat is not None:
                earnings_info["beat_any"] = rev_beat
            elif earnings_info["eps_beat"] is False and rev_beat is True:
                earnings_info["beat_any"] = True
            if calendar_entry.get("date"):
                earnings_info["date"] = str(calendar_entry.get("date"))

        return {
            "market_cap_usd": market_cap_usd,
            "market_cap_source": "finnhub-live" if market_cap_usd else "unavailable",
            "current_price_usd": current_price_usd,
            "weburl": str(profile.get("weburl", "")).strip(),
            "exchange": str(profile.get("exchange", "")).strip(),
            "logo": str(profile.get("logo", "")).strip(),
            "ratios": {
                "pe": round(pe, 2) if pe is not None else None,
                "ps": round(ps, 2) if ps is not None else None,
                "pb": round(pb, 2) if pb is not None else None,
                "peg": peg,
            },
            "earnings": earnings_info,
            "news": news,
        }


def _safe_float(val: Any) -> float | None:
    try:
        if val is None or val == "":
            return None
        return float(val)
    except (TypeError, ValueError):
        return None
