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
    changes = report.get("weekly_changes", {})
    run_date = report.get("run_date", "")

    lines = [
        f"<b>S&amp;P 500 Quality Screener — {html.escape(run_date)}</b>",
        f"Passed: <b>{len(picks)}</b> / {funnel.get('screened_universe', 0)} (max 12 · zero padding)",
    ]

    if changes.get("compared_to_date"):
        new_t = ", ".join(changes.get("newly_qualified", [])) or "None"
        rem_t = ", ".join(x["ticker"] for x in changes.get("removed", [])) or "None"
        lines.append(f"New: {html.escape(new_t)} | Removed: {html.escape(rem_t)}")
    lines.append("")

    if not picks:
        lines.append("No stocks passed all strict rules this week. Cash/patience > weak picks.")
    else:
        for i, p in enumerate(picks, start=1):
            sc = p.get("scores", {})
            fv = p.get("fair_value", {})
            fv_str = f"${fv['fair_value_usd']:.2f} ({fv['upside_pct']:+.1f}%)" if (fv.get("fair_value_usd") and fv.get("upside_pct") is not None) else (f"${fv['fair_value_usd']:.2f}" if fv.get("fair_value_usd") else "N/A")
            lines.append(
                f"{i}. <b>{html.escape(p['ticker'])}</b> ({html.escape(p.get('industry_group', p.get('sector','')))}) — {_fmt_money_b(p.get('market_cap_usd'))}\n"
                f"   Quality: <b>{sc.get('quality','N/A')}</b> | Valuation: <b>{sc.get('valuation','N/A')}</b> | Fair Val: {html.escape(fv_str)}\n"
                f"   Risk: {html.escape(p.get('notes', {}).get('main_risk', ''))[:130]}"
            )
            news_url = p.get("notes", {}).get("positive_news_url", "")
            if news_url:
                lines.append(f"   <a href=\"{html.escape(news_url)}\">News / Filing</a>")

    alerts = changes.get("material_alerts", [])
    if alerts:
        lines.append("")
        lines.append(f"<b>Monitoring Alerts ({len(alerts)}):</b>")
        for a in alerts[:5]:
            lines.append(f"• {html.escape(a['ticker'])} — {html.escape(a['type'])}: {html.escape(a['detail'][:90])}")

    if dashboard_url:
        lines.extend(["", f"<a href=\"{html.escape(dashboard_url)}\">Open Full Dashboard</a>"])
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
    run_date = report.get("run_date", "")
    rows = []
    for p in picks:
        sc = p.get("scores", {})
        fv = p.get("fair_value", {})
        fv_txt = f"${fv['fair_value_usd']:.2f} ({fv['upside_pct']:+.1f}%)" if (fv.get("fair_value_usd") and fv.get("upside_pct") is not None) else "—"
        rows.append(
            f"<tr><td><b>{html.escape(p['ticker'])}</b></td><td>{sc.get('quality','—')}</td><td>{sc.get('valuation','—')}</td><td>{fv_txt}</td><td>{html.escape(p.get('notes',{}).get('main_risk',''))}</td></tr>"
        )
    cta = f"<p><a href='{html.escape(dashboard_url)}'>Open Full Dashboard</a></p>" if dashboard_url else ""
    return f"<html><body style='font-family:Arial,sans-serif'><h2>S&amp;P 500 Quality Screener — {html.escape(run_date)}</h2>{cta}<table border='1' cellpadding='6' cellspacing='0'><tr><th>Stock</th><th>Quality</th><th>Valuation</th><th>Fair Value</th><th>Main Risk</th></tr>{''.join(rows)}</table></body></html>"


def send_email(settings: Settings, report: dict[str, Any]) -> bool:
    if not settings.has_email:
        return False
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"S&P 500 Quality Screener ({report.get('run_date','')}) — {len(report.get('picks',[]))} Passed"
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
    status["telegram"] = ("sent" if send_telegram(settings, report) else "failed") if settings.has_telegram else "skipped (not configured)"
    status["email"] = ("sent" if send_email(settings, report) else "failed") if settings.has_email else "skipped (not configured)"
    return status
