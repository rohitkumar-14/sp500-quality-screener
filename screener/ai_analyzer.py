from __future__ import annotations

import json
import re
from typing import Any

import requests

from .config import Settings
from .edgar import FilingSummary

EXPANSION_RE = re.compile(
    r"(data center|factory|plant|facility|facilities|capital expenditure|capex|expansion|"
    r"capacity|build-out|infrastructure|manufacturing|land|building|equipment|machinery|acquisition|acquired)",
    re.IGNORECASE,
)
REINVESTMENT_RE = re.compile(
    r"(capital expenditure|capex|reinvest|research and development|r&d|data center|"
    r"infrastructure|capacity expansion|depreciation|new product|growth investment|strategic investment)",
    re.IGNORECASE,
)
FRAUD_DISTRESS_RE = re.compile(
    r"(going concern|chapter 11|bankruptcy|debt default|covenant breach|accounting fraud|"
    r"material weakness.*restatement|delisting notice)",
    re.IGNORECASE,
)
GOV_WARN_RE = re.compile(
    r"(sec investigation|doj investigation|subpoena|regulatory investigation|"
    r"ceo resigned|cfo resigned|misconduct|guidance cut|lowers? guidance|lowered guidance|cuts? outlook)",
    re.IGNORECASE,
)
NEGATIVE_RE = re.compile(
    r"(guidance cut|lowers? guidance|lowered guidance|cuts? outlook|lowered outlook|"
    r"slashes? forecast|accounting restatement|major recall|bankruptcy|fraud|lawsuit|disruption|plunge)",
    re.IGNORECASE,
)
POSITIVE_RE = re.compile(
    r"(beats? expectations|raises? guidance|raised outlook|record revenue|partnership|"
    r"strategic deal|multi-year agreement|major contract|expansion|dividend increase|"
    r"share repurchase|buyback|approval|launches?)",
    re.IGNORECASE,
)


def _extract_json_block(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None


def _build_prompt(
    ticker: str,
    name: str,
    sector: str,
    metrics_summary: dict[str, Any],
    filings: list[FilingSummary],
    news: list[dict[str, Any]],
) -> str:
    allowed_urls = [n["url"] for n in news if n.get("url")]
    filings_block = "\n\n".join(
        f"--- {f.form} (filed {f.filing_date}) URL: {f.url} ---\n{f.excerpt[:2400]}"
        for f in filings
    ) or "No filing excerpts available."

    news_block = "\n".join(
        f"- [{n.get('date','')}] ({n.get('source','')}) {n.get('headline','')} | {n.get('summary','')[:180]} | URL: {n.get('url','')}"
        for n in news[:10]
    ) or "No news items available."

    return f"""You are a strict institutional equity analyst evaluating {ticker} ({name}, Sector: {sector}).
Use ONLY the financial disclosures, SEC cash-flow breakdown, filing excerpts, and news below.
NEVER invent reasons or URLs. If disclosures do not explain a debt/cash change, explicitly say "Unexplained in excerpts".

FINANCIAL SUMMARY & EXACT SEC CASH ALLOCATION:
{json.dumps(metrics_summary, indent=2)}

SEC FILING EXCERPTS:
{filings_block}

RECENT NEWS (allowed URLs: {allowed_urls}):
{news_block}

CHECK:
1. Profit/EPS dip: approve ONLY if excerpts clearly attribute it to reinvestment, CapEx, R&D, or expansion.
2. Debt increase: explain EXACT reason (factory, land, data center, equipment, acquisition, refinancing, buybacks, or operating loss). Set debt_increase_approved=true only when productive/strategic.
3. Cash change: explain WHERE cash went using the SEC cash-flow allocation (CapEx, acquisitions, buybacks, dividends, debt repayment).
4. Hard distress check: set bankruptcy_or_fraud_flag=true ONLY if excerpts/news show going-concern warning, bankruptcy, debt default, covenant breach, or confirmed major accounting fraud.
5. Governance / guidance check: set guidance_status="cut" if guidance was lowered. Mention regulatory investigations, executive turnover, or major misconduct in governance_warning.
6. Pick the strongest positive news URL strictly from the allowed URLs list.
7. Write exactly ONE plain-English sentence describing the main business risk.

Return ONLY valid JSON:
{{
  "profit_dip_approved": true,
  "profit_dip_reason": "",
  "debt_increase_approved": true,
  "debt_increase_reason": "",
  "cash_change_reason": "",
  "bankruptcy_or_fraud_flag": false,
  "bankruptcy_or_fraud_detail": "",
  "governance_warning": "",
  "guidance_status": "raised | maintained | cut | unknown",
  "major_negative_news": false,
  "negative_news_detail": "",
  "positive_news_headline": "",
  "positive_news_url": "",
  "main_risk": "",
  "confidence": "high | medium | low"
}}"""


def _call_gemini(prompt: str, api_key: str, model: str, timeout: int = 35) -> tuple[dict[str, Any] | None, str]:
    candidates = [model]
    for fb in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest"):
        if fb not in candidates:
            candidates.append(fb)

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }
    for m in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key}"
        try:
            resp = requests.post(url, json=payload, timeout=timeout)
            if resp.status_code != 200:
                continue
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = _extract_json_block(text)
            if parsed:
                return parsed, m
        except (requests.RequestException, KeyError, IndexError):
            continue
    return None, model


def _call_openai(prompt: str, api_key: str, model: str, timeout: int = 35) -> dict[str, Any] | None:
    url = "https://api.openai.com/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "Return strictly valid JSON only."},
            {"role": "user", "content": prompt},
        ],
    }
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        if resp.status_code != 200:
            return None
        return _extract_json_block(resp.json()["choices"][0]["message"]["content"])
    except (requests.RequestException, KeyError, IndexError):
        return None


def _summarize_cash_allocation(alloc: dict[str, Any] | None) -> str:
    if not alloc:
        return "SEC cash-flow breakdown unavailable."
    parts = []
    for k, label in (
        ("capex", "CapEx"),
        ("acquisitions", "Acquisitions"),
        ("buybacks", "Buybacks"),
        ("dividends", "Dividends"),
        ("debt_repaid", "Debt Repayment"),
    ):
        v = alloc.get(k)
        if v and v > 0:
            parts.append(f"{label}: ${v/1e9:.2f}B" if v >= 1e9 else f"{label}: ${v/1e6:.0f}M")
    return "Verified 10-K uses — " + ", ".join(parts) + "." if parts else "No major outflows itemized in XBRL summary."


def _heuristic_analyze(
    metrics_summary: dict[str, Any],
    filings: list[FilingSummary],
    news: list[dict[str, Any]],
) -> dict[str, Any]:
    all_filing_text = " ".join(f.excerpt for f in filings)
    all_news_text = " ".join(f"{n.get('headline','')} {n.get('summary','')}" for n in news)
    combined = f"{all_filing_text} {all_news_text}"

    has_dip = bool(metrics_summary.get("net_income_dip_years") or metrics_summary.get("eps_dip_years"))
    if not has_dip:
        profit_ok, profit_reason = True, "No Net Income or EPS dip in the 5-year window."
    else:
        m = REINVESTMENT_RE.search(all_filing_text)
        profit_ok = bool((metrics_summary.get("capex_yoy_change_pct") or 0) > 10 or m)
        profit_reason = (
            f"Dip accompanied by reinvestment signal ('{m.group(0) if m else 'higher CapEx'}')."
            if profit_ok
            else "Unexplained dip — no clear CapEx/reinvestment mention in excerpt."
        )

    debt_inc = bool(metrics_summary.get("debt_increased")) and (metrics_summary.get("debt_yoy_change_pct") or 0) > 5.0
    if not debt_inc:
        debt_ok, debt_reason = True, "Total debt remained flat or declined YoY."
    else:
        m = EXPANSION_RE.search(all_filing_text)
        debt_ok = bool(m)
        debt_reason = (
            f"Debt rose {metrics_summary.get('debt_yoy_change_pct')}% YoY; filing mentions '{m.group(0)}'."
            if m
            else f"Debt rose {metrics_summary.get('debt_yoy_change_pct')}% YoY — unexplained in excerpts."
        )

    fraud_m = FRAUD_DISTRESS_RE.search(combined)
    gov_m = GOV_WARN_RE.search(all_news_text)
    neg_m = NEGATIVE_RE.search(all_news_text)
    guidance = "cut" if (gov_m and ("guidance" in gov_m.group(0).lower() or "outlook" in gov_m.group(0).lower())) else (
        "raised" if re.search(r"raises?\s+guidance|raised\s+outlook", combined, re.IGNORECASE) else "unknown"
    )

    pos_headline, pos_url = "", ""
    for n in news:
        txt = f"{n.get('headline','')} {n.get('summary','')}"
        if POSITIVE_RE.search(txt) and not NEGATIVE_RE.search(txt):
            pos_headline, pos_url = n["headline"], n["url"]
            break
    if not pos_url and filings:
        pos_headline, pos_url = f"Latest SEC {filings[0].form} ({filings[0].filing_date})", filings[0].url

    return {
        "profit_dip_approved": profit_ok,
        "profit_dip_reason": profit_reason,
        "debt_increase_approved": debt_ok,
        "debt_increase_reason": debt_reason,
        "cash_change_reason": _summarize_cash_allocation(metrics_summary.get("cash_allocation")),
        "bankruptcy_or_fraud_flag": bool(fraud_m),
        "bankruptcy_or_fraud_detail": f"Matched '{fraud_m.group(0)}'" if fraud_m else "",
        "governance_warning": f"Matched '{gov_m.group(0)}'" if gov_m else "",
        "guidance_status": guidance,
        "major_negative_news": bool(neg_m),
        "negative_news_detail": f"Matched '{neg_m.group(0)}'" if neg_m else "",
        "positive_news_headline": pos_headline,
        "positive_news_url": pos_url,
        "main_risk": "Valuation/macro risk if growth slows (add AI key for filing-specific risk).",
        "confidence": "low",
        "analysis_mode": "heuristic-fallback (no AI key)",
    }


def analyze_candidate(
    settings: Settings,
    ticker: str,
    name: str,
    sector: str,
    metrics_summary: dict[str, Any],
    filings: list[FilingSummary],
    news: list[dict[str, Any]],
) -> dict[str, Any]:
    allowed_urls = {n["url"] for n in news if n.get("url")} | {f.url for f in filings if f.url}
    prompt = _build_prompt(ticker, name, sector, metrics_summary, filings, news)

    result: dict[str, Any] | None = None
    mode = "heuristic-fallback (no AI key)"

    if settings.has_gemini:
        result, used_model = _call_gemini(prompt, settings.gemini_api_key, settings.gemini_model)
        if result:
            mode = f"gemini ({used_model})"
    if result is None and settings.has_openai:
        result = _call_openai(prompt, settings.openai_api_key, settings.openai_model)
        if result:
            mode = f"openai ({settings.openai_model})"

    if result is None:
        return _heuristic_analyze(metrics_summary, filings, news)

    returned_url = str(result.get("positive_news_url", "")).strip()
    if returned_url and returned_url not in allowed_urls:
        result["positive_news_url"] = news[0]["url"] if news else (filings[0].url if filings else "")
    if not result.get("cash_change_reason"):
        result["cash_change_reason"] = _summarize_cash_allocation(metrics_summary.get("cash_allocation"))
    result["analysis_mode"] = mode
    return result
