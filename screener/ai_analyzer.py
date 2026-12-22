from __future__ import annotations

import json
import re
from typing import Any

import requests

from .config import Settings
from .edgar import FilingSummary

EXPANSION_RE = re.compile(
    r"(data center|factory|plant|facility|facilities|capital expenditure|capex|expansion|"
    r"capacity|build-out|infrastructure|manufacturing|acquisition|acquired|strategic investment)",
    re.IGNORECASE,
)
REINVESTMENT_RE = re.compile(
    r"(capital expenditure|capex|reinvest|research and development|r&d|data center|"
    r"infrastructure|capacity expansion|depreciation|new product|growth investment)",
    re.IGNORECASE,
)
NEGATIVE_RE = re.compile(
    r"(guidance cut|lowers? guidance|lowered guidance|cuts? outlook|lowered outlook|"
    r"slashes? forecast|sec investigation|doj investigation|accounting restatement|"
    r"material weakness|major recall|bankruptcy|subpoena|downgrade.*miss|misses? expectations)",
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

    return f"""You are a strict institutional equity research analyst.
Evaluate {ticker} ({name}) using ONLY the financial facts, SEC filing excerpts, and news below.
Do NOT invent facts or URLs. Every URL you return MUST be copied verbatim from the provided news list (or empty string if none).

FINANCIAL SUMMARY:
{json.dumps(metrics_summary, indent=2)}

SEC FILING EXCERPTS:
{filings_block}

RECENT NEWS (allowed URLs: {allowed_urls}):
{news_block}

RULES TO CHECK:
1. If profit/EPS dipped in any year (see net_income_dip_years / eps_dip_years), approve ONLY if SEC excerpts clearly show reinvestment, CapEx, R&D, or expansion build-out caused it. Otherwise set profit_dip_approved=false.
2. If total debt increased YoY (debt_increased=true and debt_yoy_change_pct > 2), approve ONLY if SEC excerpts clearly show it funded asset building, factory, data center, capacity expansion, or strategic acquisition. Otherwise set debt_increase_approved=false.
3. Check for guidance cut or major negative news after earnings (lawsuit, investigation, restatement, guidance cut, weak outlook). If present, set major_negative_news=true or guidance_status="cut".
4. Pick the strongest positive news/deal URL strictly from the provided list (or latest SEC 8-K URL if appropriate and no news list exists).
5. Write exactly ONE concise sentence describing the main investment risk.

Return ONLY valid JSON with these exact keys:
{{
  "profit_dip_approved": true,
  "profit_dip_reason": "No dip in last 5 years OR exact short reason cited from filing",
  "debt_increase_approved": true,
  "debt_increase_reason": "Debt flat/declining OR exact short reason why debt increased",
  "guidance_status": "raised | maintained | cut | unknown",
  "major_negative_news": false,
  "negative_news_detail": "",
  "positive_news_headline": "",
  "positive_news_url": "",
  "main_risk": "One concise line explaining the key risk.",
  "confidence": "high | medium | low"
}}"""


def _call_gemini(prompt: str, api_key: str, model: str, timeout: int = 35) -> tuple[dict[str, Any] | None, str]:
    candidates = [model]
    for fb in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest"):
        if fb not in candidates:
            candidates.append(fb)

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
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
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return _extract_json_block(text)
    except (requests.RequestException, KeyError, IndexError):
        return None


def _heuristic_analyze(
    metrics_summary: dict[str, Any],
    filings: list[FilingSummary],
    news: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic fallback when no AI API key is configured yet."""
    all_filing_text = " ".join(f.excerpt for f in filings)
    all_news_text = " ".join(f"{n.get('headline','')} {n.get('summary','')}" for n in news)
    combined = f"{all_filing_text} {all_news_text}"

    # Profit / EPS dip check
    has_dip = bool(metrics_summary.get("net_income_dip_years") or metrics_summary.get("eps_dip_years"))
    if not has_dip:
        profit_ok = True
        profit_reason = "No annual Net Income or EPS dip in the 5-year window."
    else:
        capex_up = (metrics_summary.get("capex_yoy_change_pct") or 0) > 10
        m = REINVESTMENT_RE.search(all_filing_text)
        profit_ok = bool(capex_up or m)
        if profit_ok:
            kw = m.group(0) if m else "higher CapEx"
            profit_reason = f"Minor dip flagged alongside reinvestment signal ('{kw}') — verify exact note with AI key."
        else:
            profit_reason = "Profit/EPS dip detected without clear CapEx/reinvestment mention in excerpt."

    # Debt increase check
    debt_inc = bool(metrics_summary.get("debt_increased")) and (metrics_summary.get("debt_yoy_change_pct") or 0) > 2.0
    if not debt_inc:
        debt_ok = True
        debt_reason = "Total debt remained flat or declined YoY."
    else:
        m = EXPANSION_RE.search(all_filing_text)
        debt_ok = bool(m)
        if m:
            debt_reason = f"Debt rose {metrics_summary.get('debt_yoy_change_pct')}% YoY; filing mentions '{m.group(0)}' (heuristic check — add AI key for exact footnote summary)."
        else:
            debt_reason = f"Debt rose {metrics_summary.get('debt_yoy_change_pct')}% YoY with no clear expansion keyword in excerpt."

    # Negative news / guidance cut check
    neg_match = NEGATIVE_RE.search(all_news_text)
    major_neg = bool(neg_match)
    neg_detail = f"Headline/summary matched risk phrase: '{neg_match.group(0)}'." if neg_match else ""
    guidance_status = "cut" if (neg_match and "guidance" in neg_match.group(0).lower() or (neg_match and "outlook" in neg_match.group(0).lower())) else "unknown"
    if guidance_status == "unknown" and re.search(r"raises?\s+guidance|raised\s+outlook", combined, re.IGNORECASE):
        guidance_status = "raised"

    # Best positive news pick
    pos_headline = ""
    pos_url = ""
    for n in news:
        text = f"{n.get('headline','')} {n.get('summary','')}"
        if POSITIVE_RE.search(text) and not NEGATIVE_RE.search(text):
            pos_headline = n["headline"]
            pos_url = n["url"]
            break
    if not pos_url and filings:
        pos_headline = f"Latest SEC {filings[0].form} filed {filings[0].filing_date}"
        pos_url = filings[0].url

    # Concise risk line derived from actual metrics
    risk_parts = []
    if debt_inc:
        risk_parts.append(f"Debt increased {metrics_summary.get('debt_yoy_change_pct')}% YoY")
    dil = metrics_summary.get("share_dilution_cagr_pct")
    if dil is not None and dil > 0.5:
        risk_parts.append(f"modest share dilution ({dil}%/yr)")
    if not risk_parts:
        risk_parts.append("Valuation/macro multiple compression if growth decelerates")
    main_risk = "; ".join(risk_parts) + " (heuristic note — add AI key for deeper filing risk)."

    return {
        "profit_dip_approved": profit_ok,
        "profit_dip_reason": profit_reason,
        "debt_increase_approved": debt_ok,
        "debt_increase_reason": debt_reason,
        "guidance_status": guidance_status,
        "major_negative_news": major_neg,
        "negative_news_detail": neg_detail,
        "positive_news_headline": pos_headline,
        "positive_news_url": pos_url,
        "main_risk": main_risk,
        "confidence": "low",
        "analysis_mode": "heuristic-fallback (no AI key)",
    }


def analyze_candidate(
    settings: Settings,
    ticker: str,
    name: str,
    metrics_summary: dict[str, Any],
    filings: list[FilingSummary],
    news: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run grounded Gemini/OpenAI analysis when keys exist; otherwise deterministic heuristic."""
    allowed_urls = {n["url"] for n in news if n.get("url")} | {f.url for f in filings if f.url}
    prompt = _build_prompt(ticker, name, metrics_summary, filings, news)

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

    # Guard against fabricated URLs
    returned_url = str(result.get("positive_news_url", "")).strip()
    if returned_url and returned_url not in allowed_urls:
        result["positive_news_url"] = news[0]["url"] if news else (filings[0].url if filings else "")
    result["analysis_mode"] = mode
    return result
