from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .backtest import run_fundamental_backtest
from .config import HISTORY_DIR, SITE_DATA_DIR, load_rules, load_settings
from .engine import run_screener
from .notify import dispatch_notifications


def save_report(report: dict[str, Any]) -> Path:
    SITE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    run_date = report["run_date"]
    history_path = HISTORY_DIR / f"{run_date}.json"
    latest_path = SITE_DATA_DIR / "latest.json"
    index_path = SITE_DATA_DIR / "index.json"

    payload = json.dumps(report, indent=2)
    history_path.write_text(payload, encoding="utf-8")
    latest_path.write_text(payload, encoding="utf-8")

    # Rebuild archive index sorted newest-first
    entries: list[dict[str, Any]] = []
    for p in sorted(HISTORY_DIR.glob("*.json"), reverse=True):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            entries.append(
                {
                    "date": data.get("run_date", p.stem),
                    "file": f"data/history/{p.name}",
                    "final_count": data.get("funnel", {}).get("final_count", 0),
                    "screened_universe": data.get("funnel", {}).get("screened_universe", 0),
                    "tickers": [x["ticker"] for x in data.get("picks", [])],
                    "finnhub_enabled": data.get("mode", {}).get("finnhub_enabled", False),
                }
            )
        except json.JSONDecodeError:
            continue

    index_path.write_text(json.dumps({"reports": entries}, indent=2), encoding="utf-8")
    return latest_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Automated S&P 500 Strict Quality Stock Screener")
    parser.add_argument("--tickers", type=str, default="", help="Comma-separated ticker subset for quick testing")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of S&P 500 companies to scan")
    parser.add_argument("--no-notify", action="store_true", help="Skip Telegram/Email notifications")
    parser.add_argument("--dry-run", action="store_true", help="Print summary without writing site data or notifying")
    args = parser.parse_args(argv)

    settings = load_settings()
    rules = load_rules()

    only_tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()] or None
    print(f"Starting S&P 500 screener | Finnhub: {'ON' if settings.has_finnhub else 'OFF (preview mode)'} | AI: {settings.ai_provider}")

    report = run_screener(settings=settings, rules=rules, only_tickers=only_tickers, limit=args.limit)

    f = report["funnel"]
    print(
        f"\nDone! Screened {f['screened_universe']} | Stage1: {f['stage1_passed']} | "
        f"Stage2: {f['stage2_passed']} | Final Passed: {f['final_count']}"
    )
    if report["picks"]:
        print("Passed tickers:", ", ".join(p["ticker"] for p in report["picks"]))
    else:
        print("Passed tickers: NONE (zero padding rule applied)")

    if args.dry_run:
        print("Dry run — skipped writing site/data JSON and notifications.")
        return 0

    out_path = save_report(report)
    print(f"Saved dashboard data to {out_path}")

    bt = run_fundamental_backtest()
    print(f"Updated fundamental backtest: {bt['qualified_group']['count']} qualified vs {bt['rejected_group']['count']} rejected.")

    if not args.no_notify:
        notify_status = dispatch_notifications(settings, report)
        print("Notifications:", notify_status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
