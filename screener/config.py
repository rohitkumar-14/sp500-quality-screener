from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT_DIR / "config" / "rules.yaml"
CACHE_DIR = ROOT_DIR / "data" / "cache"
SITE_DATA_DIR = ROOT_DIR / "site" / "data"
HISTORY_DIR = SITE_DATA_DIR / "history"


@dataclass
class Settings:
    sec_user_agent: str
    finnhub_api_key: str
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_model: str
    massive_api_key: str
    fmp_api_key: str
    telegram_bot_token: str
    telegram_chat_id: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_pass: str
    email_from: str
    email_to: str
    dashboard_url: str

    @property
    def has_finnhub(self) -> bool:
        return bool(self.finnhub_api_key)

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def has_openai(self) -> bool:
        return bool(self.openai_api_key)

    @property
    def has_ai(self) -> bool:
        return self.has_gemini or self.has_openai

    @property
    def ai_provider(self) -> str:
        if self.has_gemini:
            return f"gemini ({self.gemini_model})"
        if self.has_openai:
            return f"openai ({self.openai_model})"
        return "heuristic-fallback (no AI key)"

    @property
    def has_massive(self) -> bool:
        return bool(self.massive_api_key)

    @property
    def has_fmp(self) -> bool:
        return bool(self.fmp_api_key)

    @property
    def has_telegram(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @property
    def has_email(self) -> bool:
        return bool(self.smtp_host and self.smtp_user and self.smtp_pass and self.email_to)


def load_settings() -> Settings:
    load_dotenv(ROOT_DIR / ".env")
    return Settings(
        sec_user_agent=os.getenv(
            "SEC_USER_AGENT",
            "SP500QualityScreener/1.0 contact@example.com",
        ).strip(),
        finnhub_api_key=os.getenv("FINNHUB_API_KEY", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
        massive_api_key=os.getenv("MASSIVE_API_KEY", "").strip(),
        fmp_api_key=os.getenv("FMP_API_KEY", "").strip(),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        smtp_host=os.getenv("SMTP_HOST", "smtp.gmail.com").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "587").strip() or "587"),
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_pass=os.getenv("SMTP_PASS", "").strip(),
        email_from=os.getenv("EMAIL_FROM", "").strip(),
        email_to=os.getenv("EMAIL_TO", "").strip(),
        dashboard_url=os.getenv("DASHBOARD_URL", "").strip(),
    )


def load_rules(path: Path = RULES_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)
