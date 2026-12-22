from __future__ import annotations

import html
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

import requests

from .config import Settings


def _fmt_money_b(val: float | None) -> str:
    if val is None:
        return "N/A"
    if abs(val) >= 1e12:
        return f"${val/1e12:.2f}T"
    if abs(val) >= 1e9:
        return f"${val/1e9:.1f}B"
    return f"${val/1e6:.0f}M"


def build_telegram_message(report: dict[str, Any], dashboard_url: str = "") -> str:
    picks = report.get("picks", [])
    funnel = report.get("funnel", {})
    run_date = report.get("run_date", "")

    lines = [
        f"<b>S&amp;P 500 Quality Screener — {html.escape(run_date)}</b>",
        f"Passed: <b>{len(picks)}</b> / {funnel.get('screened_universe', 0)} screened (strict rules, zero padding)",
        "",
    ]

    if not picks:
        lines.append("No stocks passed all strict rules this week. Cash/patience > weak picks.")
    else:
        for i, p in enumerate(picks, start=1):
            r = p.get("ratios", {})
            c = p.get("cagr", {})
            mcap = _fmt_money_b(p.get("market_cap_usd"))
            lines.append(
                f"{i}. <b>{html.escape(p['ticker'])}</b> ({html.escape(p['name'])}) — {mcap}\n"
                f"   Rev CAGR {c.get('revenue_pct', 'N/A')}% | EPS CAGR {c.get('eps_pct', 'N/A')}% | "
                f"ROIC {r.get('roic_pct', 'N/A')}% | P/E {r.get('pe', 'N/A')}\n"
                f"   Risk: {html.escape(p.get('notes', {}).get('main_risk', ''))[:140]}"
            )
            news_url = p.get("notes", {}).get("positive_news_url", "")
            if news_url:
                lines.append(f"   <a href=\"{html.escape(news_url)}\">Latest News / Filing</a>")

    if dashboard_url:
        lines.extend(["", f"<a href=\"{html.escape(dashboard_url)}\">Open Full Interactive Dashboard</a>"])
    return "\n".join(lines)[:4000]


def send_telegram(settings: Settings, report: dict[str, Any]) -> bool:
    if not settings.has_telegram:
        return False
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    msg = build_telegram_message(report, settings.dashboard_url)
    try:
        resp = requests.post(
            url,
            json={
                "chat_id": settings.telegram_chat_id,
                "text": msg,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=20,
        )
        return resp.status_code == 200
    except requests.RequestException:
        return False


def build_email_html(report: dict[str, Any], dashboard_url: str = "") -> str:
    picks = report.get("picks", [])
    funnel = report.get("funnel", {})
    run_date = report.get("run_date", "")

    rows = []
    for p in picks:
        r = p.get("ratios", {})
        c = p.get("cagr", {})
        notes = p.get("notes", {})
        news_link = (
            f"<a href='{html.escape(notes['positive_news_url'])}'>Link</a>"
            if notes.get("positive_news_url")
            else "—"
        )
        rows.append(
            f"""<tr>
              <td style='padding:8px;border-bottom:1px solid #e5e7eb;'><b>{html.escape(p['ticker'])}</b><br><span style='color:#6b7280;font-size:12px;'>{html.escape(p['name'])}</span></td>
              <td style='padding:8px;border-bottom:1px solid #e5e7eb;'>{_fmt_money_b(p.get('market_cap_usd'))}</td>
              <td style='padding:8px;border-bottom:1px solid #e5e7eb;'>{c.get('revenue_pct', 'N/A')}%</td>
              <td style='padding:8px;border-bottom:1px solid #e5e7eb;'>{c.get('eps_pct', 'N/A')}%</td>
              <td style='padding:8px;border-bottom:1px solid #e5e7eb;'>{r.get('roic_pct', 'N/A')}% / {r.get('roe_pct', 'N/A')}%</td>
              <td style='padding:8px;border-bottom:1px solid #e5e7eb;'>{r.get('pe', 'N/A')}</td>
              <td style='padding:8px;border-bottom:1px solid #e5e7eb;'>{r.get('interest_coverage', 'N/A')}x</td>
              <td style='padding:8px;border-bottom:1px solid #e5e7eb;'>{news_link}</td>
              <td style='padding:8px;border-bottom:1px solid #e5e7eb;font-size:12px;'>{html.escape(notes.get('main_risk',''))}</td>
            </tr>"""
        )

    table_html = (
        f"""<table style='width:100%;border-collapse:collapse;font-family:Arial,sans-serif;font-size:13px;'>
          <thead><tr style='background:#f3f4f6;text-align:left;'>
            <th style='padding:8px;'>Stock</th><th style='padding:8px;'>Mkt Cap</th>
            <th style='padding:8px;'>5Y Rev</th><th style='padding:8px;'>5Y EPS</th>
            <th style='padding:8px;'>ROIC/ROE</th><th style='padding:8px;'>P/E</th>
            <th style='padding:8px;'>Int Cov</th><th style='padding:8px;'>News</th>
            <th style='padding:8px;'>Main Risk</th>
          </tr></thead>
          <tbody>{''.join(rows)}</tbody>
        </table>"""
        if picks
        else "<p style='font-family:Arial,sans-serif;'>No stocks passed all strict rules this week. Zero padding applied.</p>"
    )

    cta = (
        f"<p><a href='{html.escape(dashboard_url)}' style='display:inline-block;padding:10px 16px;background:#0f766e;color:#fff;text-decoration:none;border-radius:6px;'>Open Full Dashboard</a></p>"
        if dashboard_url
        else ""
    )

    return f"""<html><body style='font-family:Arial,sans-serif;color:#111827;max-width:960px;margin:0 auto;padding:16px;'>
      <h2>S&amp;P 500 Quality Screener — {html.escape(run_date)}</h2>
      <p><b>{len(picks)}</b> stocks passed strict rules out of <b>{funnel.get('screened_universe', 0)}</b> screened (zero padding).</p>
      {cta}
      {table_html}
      <p style='color:#6b7280;font-size:11px;margin-top:20px;'>Automated weekly report. Not financial advice.</p>
    </body></html>"""


def send_email(settings: Settings, report: dict[str, Any]) -> bool:
    if not settings.has_email:
        return False
    picks = report.get("picks", [])
    subject = f"S&P 500 Quality Screener ({report.get('run_date','')}) — {len(picks)} Passed"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.email_from or settings.smtp_user
    msg["To"] = settings.email_to
    msg.attach(MIMEText(build_email_html(report, settings.dashboard_url), "html", "utf-8"))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
            server.starttls()
            server.login(settings.smtp_user, settings.smtp_pass)
            server.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError):
        return False


def dispatch_notifications(settings: Settings, report: dict[str, Any]) -> dict[str, str]:
    status: dict[str, str] = {}
    if settings.has_telegram:
        ok = send_telegram(settings, report)
        status["telegram"] = "sent" if ok else "failed"
    else:
        status["telegram"] = "skipped (not configured)"

    if settings.has_email:
        ok = send_email(settings, report)
        status["email"] = "sent" if ok else "failed"
    else:
        status["email"] = "skipped (not configured)"
    return status
