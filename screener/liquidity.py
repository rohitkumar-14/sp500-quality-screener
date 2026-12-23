from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

MASSIVE_BASE = "https://api.polygon.io"


class MassiveLiquidityClient:
    """Optional Massive (formerly Polygon.io) client for stock & options liquidity.

    Free Basic plan: 5 req/min, EOD stock bars & volume (2Y history).
    Options IV/Greeks/full-chain snapshots may require a paid options add-on.
    """

    def __init__(self, api_key: str, min_interval_sec: float = 12.2, timeout: int = 20):
        self.api_key = api_key
        self.min_interval_sec = min_interval_sec  # Respect 5 req/min free Basic cap
        self.timeout = timeout
        self._last_call = 0.0
        self.session = requests.Session()

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_call
        if elapsed < self.min_interval_sec:
            time.sleep(self.min_interval_sec - elapsed)
        self._last_call = time.monotonic()

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        q = dict(params or {})
        q["apiKey"] = self.api_key
        self._throttle()
        try:
            resp = self.session.get(f"{MASSIVE_BASE}{path}", params=q, timeout=self.timeout)
            if resp.status_code in (401, 403, 404, 429):
                return None
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            return None

    def get_stock_liquidity(self, ticker: str) -> dict[str, Any]:
        """Compute 20-trading-day avg daily volume and avg daily dollar volume (EOD)."""
        end = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        start = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%Y-%m-%d")
        data = self._get(
            f"/v2/aggs/ticker/{ticker}/range/1/day/{start}/{end}",
            {"adjusted": "true", "sort": "desc", "limit": 25},
        )
        results = (data or {}).get("results") or []
        if not results:
            return unavailable_stock_liquidity("No Massive bars returned (check MASSIVE_API_KEY tier)")
        bars = results[:20]
        avg_vol = sum(float(b.get("v", 0)) for b in bars) / len(bars)
        avg_dollar_vol = sum(float(b.get("v", 0)) * float(b.get("c", 0)) for b in bars) / len(bars)
        last_close = float(bars[0].get("c", 0))
        return {
            "source": "Massive (EOD)",
            "days_sampled": len(bars),
            "last_close_usd": round(last_close, 2),
            "avg_daily_volume": round(avg_vol, 0),
            "avg_daily_dollar_volume_usd": round(avg_dollar_vol, 0),
            "meets_10m_min": avg_dollar_vol >= 10_000_000.0,
        }

    def get_options_liquidity(self, ticker: str) -> dict[str, Any]:
        """Attempt Massive options snapshot; honestly reports tier gating if free key lacks snapshot."""
        data = self._get(f"/v3/snapshot/options/{ticker}", {"limit": 50})
        results = (data or {}).get("results") or []
        if not results:
            return unavailable_options_liquidity("Requires Massive paid Options add-on (free tier gated)")

        vols = []
        ois = []
        spreads = []
        ivs = []
        for c in results:
            day = c.get("day") or {}
            quote = c.get("last_quote") or {}
            if day.get("volume") is not None:
                vols.append(float(day["volume"]))
            if c.get("open_interest") is not None:
                ois.append(float(c["open_interest"]))
            bid = quote.get("bid")
            ask = quote.get("ask")
            if bid and ask and ask > bid and (bid + ask) > 0:
                mid = (bid + ask) / 2.0
                spreads.append(((ask - bid) / mid) * 100.0)
            if c.get("implied_volatility") is not None:
                ivs.append(float(c["implied_volatility"]) * 100.0)

        tot_vol = sum(vols)
        tot_oi = sum(ois)
        avg_spread = (sum(spreads) / len(spreads)) if spreads else None
        avg_iv = (sum(ivs) / len(ivs)) if ivs else None
        tier = "Low"
        if tot_vol >= 5000 and tot_oi >= 20000 and (avg_spread is None or avg_spread <= 8.0):
            tier = "Active"
        elif tot_vol >= 1000 and tot_oi >= 5000:
            tier = "Moderate"

        return {
            "source": "Massive Options",
            "contracts_sampled": len(results),
            "options_volume": round(tot_vol, 0),
            "open_interest": round(tot_oi, 0),
            "avg_bid_ask_spread_pct": round(avg_spread, 2) if avg_spread is not None else None,
            "avg_iv_pct": round(avg_iv, 1) if avg_iv is not None else None,
            "liquidity_tier": tier,
        }


def unavailable_stock_liquidity(note: str = "Add MASSIVE_API_KEY (free) for 20-day dollar volume") -> dict[str, Any]:
    return {
        "source": "Unavailable",
        "days_sampled": 0,
        "last_close_usd": None,
        "avg_daily_volume": None,
        "avg_daily_dollar_volume_usd": None,
        "meets_10m_min": None,
        "note": note,
    }


def unavailable_options_liquidity(note: str = "Add MASSIVE_API_KEY (Options tier) for IV/OI/spread") -> dict[str, Any]:
    return {
        "source": "Unavailable",
        "contracts_sampled": 0,
        "options_volume": None,
        "open_interest": None,
        "avg_bid_ask_spread_pct": None,
        "avg_iv_pct": None,
        "liquidity_tier": "Key Required",
        "note": note,
    }
