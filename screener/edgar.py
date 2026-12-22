from __future__ import annotations

import json
import re
import time
import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

from .config import CACHE_DIR

COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"
ARCHIVE_DOC_URL = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}"

KEYWORD_GROUPS = {
    "debt": re.compile(
        r"(long-term debt|indebtedness|notes payable|credit facilit|senior notes|"
        r"data center|capital expenditure|expansion|acquisition|factory|facility|build-out|refinanc)",
        re.IGNORECASE,
    ),
    "profit_capex": re.compile(
        r"(capital expenditure|capex|reinvest|research and development|r&d|"
        r"depreciation|infrastructure|data center|net income decreased|operating income decreased|margin)",
        re.IGNORECASE,
    ),
    "guidance_earnings": re.compile(
        r"(guidance|outlook|full[- ]year|fiscal 202\d|raised|lowered|expects|revenue|earnings|"
        r"diluted eps|partnership|agreement|contract|repurchase|dividend|lawsuit|recall|investigation)",
        re.IGNORECASE,
    ),
}


@dataclass
class FilingSummary:
    form: str
    filing_date: str
    report_date: str
    accession: str
    url: str
    excerpt: str


class EdgarClient:
    """Official, free, rate-limited SEC EDGAR API client (no login/API key required)."""

    def __init__(self, user_agent: str, min_interval_sec: float = 0.16, timeout: int = 25):
        self.user_agent = user_agent
        self.min_interval_sec = min_interval_sec  # ~6 req/sec, safely below SEC's 10 req/sec cap
        self.timeout = timeout
        self._last_call = 0.0
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept-Encoding": "gzip, deflate",
            }
        )
        (CACHE_DIR / "companyfacts").mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / "submissions").mkdir(parents=True, exist_ok=True)

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_call
        if elapsed < self.min_interval_sec:
            time.sleep(self.min_interval_sec - elapsed)
        self._last_call = time.monotonic()

    def _get_json(self, url: str) -> dict[str, Any] | None:
        for attempt in range(3):
            self._throttle()
            try:
                resp = self.session.get(url, timeout=self.timeout)
                if resp.status_code == 404:
                    return None
                if resp.status_code in (429, 500, 502, 503, 504):
                    time.sleep(1.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return resp.json()
            except requests.RequestException:
                if attempt == 2:
                    return None
                time.sleep(1.5 * (attempt + 1))
        return None

    def _is_fresh(self, path: Path, ttl_days: float) -> bool:
        if not path.exists():
            return False
        age_sec = time.time() - path.stat().st_mtime
        return age_sec < ttl_days * 86400

    def get_company_facts(self, cik10: str, cache_days: float = 5.0) -> dict[str, Any] | None:
        cache_path = CACHE_DIR / "companyfacts" / f"CIK{cik10}.json"
        if self._is_fresh(cache_path, cache_days):
            try:
                return json.loads(cache_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        data = self._get_json(COMPANYFACTS_URL.format(cik10=cik10))
        if data is not None:
            cache_path.write_text(json.dumps(data), encoding="utf-8")
        return data

    def get_submissions(self, cik10: str, cache_days: float = 2.0) -> dict[str, Any] | None:
        cache_path = CACHE_DIR / "submissions" / f"CIK{cik10}.json"
        if self._is_fresh(cache_path, cache_days):
            try:
                return json.loads(cache_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        data = self._get_json(SUBMISSIONS_URL.format(cik10=cik10))
        if data is not None:
            cache_path.write_text(json.dumps(data), encoding="utf-8")
        return data

    def get_recent_filings_meta(
        self, cik10: str, forms: tuple[str, ...] = ("10-K", "10-Q", "8-K"), max_per_form: int = 2
    ) -> list[dict[str, str]]:
        sub = self.get_submissions(cik10)
        if not sub:
            return []
        recent = sub.get("filings", {}).get("recent", {})
        form_list = recent.get("form", [])
        filing_dates = recent.get("filingDate", [])
        report_dates = recent.get("reportDate", [])
        accessions = recent.get("accessionNumber", [])
        primary_docs = recent.get("primaryDocument", [])
        descriptions = recent.get("primaryDocDescription", [])

        cik_int = str(int(cik10))
        counts: dict[str, int] = {f: 0 for f in forms}
        results: list[dict[str, str]] = []
        for idx, form in enumerate(form_list):
            if form not in counts or counts[form] >= max_per_form:
                continue
            acc = accessions[idx]
            doc = primary_docs[idx]
            acc_nodash = acc.replace("-", "")
            url = ARCHIVE_DOC_URL.format(cik_int=cik_int, acc_nodash=acc_nodash, doc=doc)
            results.append(
                {
                    "form": form,
                    "filing_date": filing_dates[idx],
                    "report_date": report_dates[idx] if idx < len(report_dates) else "",
                    "accession": acc,
                    "description": descriptions[idx] if idx < len(descriptions) else "",
                    "url": url,
                }
            )
            counts[form] += 1
        return results

    def fetch_recent_earnings_8k_date(self, cik10: str, lookback_days: int = 30) -> dict[str, str] | None:
        """Check if company filed an 8-K (often Item 2.02 earnings) within lookback_days."""
        sub = self.get_submissions(cik10)
        if not sub:
            return None
        recent = sub.get("filings", {}).get("recent", {})
        cutoff = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        forms = recent.get("form", [])
        dates = recent.get("filingDate", [])
        items_list = recent.get("items", [])
        accessions = recent.get("accessionNumber", [])
        docs = recent.get("primaryDocument", [])
        cik_int = str(int(cik10))
        for i, form in enumerate(forms):
            if form != "8-K":
                continue
            fdate = dates[i]
            if fdate < cutoff:
                break
            items = items_list[i] if i < len(items_list) else []
            if any("2.02" in str(it) for it in items):
                acc = accessions[i]
                return {
                    "form": "8-K",
                    "filing_date": fdate,
                    "accession": acc,
                    "url": ARCHIVE_DOC_URL.format(cik_int=cik_int, acc_nodash=acc.replace("-", ""), doc=docs[i]),
                    "items": ", ".join(str(x) for x in items),
                }
        return None

    def fetch_filing_excerpt(
        self, url: str, focus: str = "debt", max_chars: int = 3200, max_bytes: int = 2_500_000
    ) -> str:
        """Download a capped slice of an SEC filing and extract keyword-relevant paragraphs."""
        self._throttle()
        try:
            with self.session.get(url, timeout=self.timeout, stream=True) as resp:
                if resp.status_code != 200:
                    return ""
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_content(chunk_size=65536):
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= max_bytes:
                        break
                raw_html = b"".join(chunks).decode("utf-8", errors="ignore")
        except requests.RequestException:
            return ""

        soup = BeautifulSoup(raw_html, "lxml")
        for tag in soup(["script", "style", "table"]):
            tag.decompose()
        text = soup.get_text(separator="\n")
        paragraphs = [
            re.sub(r"\s+", " ", p).strip()
            for p in re.split(r"\n{1,}", text)
        ]
        paragraphs = [p for p in paragraphs if 80 <= len(p) <= 1800]

        pattern = KEYWORD_GROUPS.get(focus, KEYWORD_GROUPS["guidance_earnings"])
        scored: list[tuple[int, str]] = []
        for p in paragraphs:
            matches = pattern.findall(p)
            if matches:
                scored.append((len(set(m.lower() for m in matches)), p))

        scored.sort(key=lambda x: x[0], reverse=True)
        selected: list[str] = []
        seen: set[str] = set()
        used = 0
        for _, p in scored:
            sig = p[:80].lower()
            if sig in seen:
                continue
            seen.add(sig)
            if used + len(p) + 2 > max_chars:
                break
            selected.append(p)
            used += len(p) + 2

        if not selected:
            # Fallback to first few substantive paragraphs
            return " ".join(paragraphs[:4])[:max_chars]
        return "\n".join(selected)

    def gather_candidate_filings(self, cik10: str, lookback_days: int = 30) -> list[FilingSummary]:
        """Gather compact excerpts from the latest 10-K, 10-Q, and recent earnings 8-K."""
        meta = self.get_recent_filings_meta(cik10, forms=("10-K", "10-Q", "8-K"), max_per_form=1)
        summaries: list[FilingSummary] = []
        seen_urls: set[str] = set()

        earnings_8k = self.fetch_recent_earnings_8k_date(cik10, lookback_days=lookback_days)
        if earnings_8k:
            seen_urls.add(earnings_8k["url"])
            excerpt = self.fetch_filing_excerpt(earnings_8k["url"], focus="guidance_earnings", max_chars=2600)
            summaries.append(
                FilingSummary(
                    form="8-K (Earnings)",
                    filing_date=earnings_8k["filing_date"],
                    report_date="",
                    accession=earnings_8k["accession"],
                    url=earnings_8k["url"],
                    excerpt=excerpt,
                )
            )

        for item in meta:
            if item["url"] in seen_urls:
                continue
            form = item["form"]
            focus = "debt" if form == "10-K" else ("profit_capex" if form == "10-Q" else "guidance_earnings")
            excerpt = self.fetch_filing_excerpt(item["url"], focus=focus, max_chars=2600)
            summaries.append(
                FilingSummary(
                    form=form,
                    filing_date=item["filing_date"],
                    report_date=item["report_date"],
                    accession=item["accession"],
                    url=item["url"],
                    excerpt=excerpt,
                )
            )
        return summaries
