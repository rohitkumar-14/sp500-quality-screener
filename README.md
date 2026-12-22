# S&P 500 Automated Quality Screener & Dashboard

Zero-scraping automated weekly stock screener that filters S&P 500 (`$10B+`) companies using **strict financial quality rules** and publishes the results to a **clean static dashboard website** (plus optional Telegram & Email alerts).

- **Zero padding:** Max 12 picks. If only 3 stocks pass (or 0), only 3 (or 0) are shown — never fills weak stocks.
- **No web scraping:** Uses official **SEC EDGAR** APIs (`data.sec.gov`, free & no login) + optional **Finnhub** API + optional **Gemini / OpenAI** lightweight API for filing & news verification.
- **Auto-runs every Sunday morning (08:00 AM IST / 02:30 UTC)** via **GitHub Actions** and updates the dashboard automatically.

---

## Quick Start (NO Login / NO API Keys Required)

Stage 1 (5-year SEC EDGAR financials, growth, debt, cash flow, margins, ROIC/ROE, dilution, and 10-K/10-Q/8-K links) works immediately **without any account or API key**:

```powershell
pip install -r requirements.txt
python -m screener.run --tickers MSFT,AAPL,NVDA,GOOGL,META,V,MA,COST,LIN,INTU
```

Open the interactive dashboard locally:

```powershell
python -m http.server 8000 --directory site
```

Then visit `http://localhost:8000`.

---

## Adding API Keys Later (Full Live Mode)

Copy `.env.example` to `.env` locally (or add these under **GitHub Repo → Settings → Secrets and variables → Actions**):

| Key | Required? | Purpose |
|---|---|---|
| `SEC_USER_AGENT` | Recommended | Contact string SEC requires (e.g. `MyScreener you@gmail.com`) |
| `FINNHUB_API_KEY` | Recommended (free) | Live Market Cap (`$10B+`), P/E, P/S, P/B, PEG, 30-day earnings beat/miss, positive news links |
| `GEMINI_API_KEY` | Optional (free tier) | Reads SEC 10-K/10-Q/8-K excerpts + news to verify *why* profit dipped or debt rose, guidance cuts, and 1-line main risk |
| `OPENAI_API_KEY` | Optional alternative | Used if `GEMINI_API_KEY` is blank (`gpt-4o-mini`) |
| `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID` | Optional (free) | Sunday summary alert with link to dashboard |
| `SMTP_USER`, `SMTP_PASS`, `EMAIL_TO` | Optional | Sunday HTML email report |
| `DASHBOARD_URL` (GitHub Variable) | Optional | Link included inside Telegram/Email notifications |

---

## Customize Rules

All thresholds live in [`config/rules.yaml`](config/rules.yaml):
- `min_market_cap_usd`: `10000000000` (`$10B+`)
- `exclude_sectors`: `["Financials"]` (banks/insurers have structurally different debt/interest coverage; set `[]` to include)
- `min_interest_coverage`: `5.0` (change to `3.0` if desired)
- `min_roe_pct` / `min_roic_pct`: `15.0` / `12.0`
- `max_share_dilution_cagr_pct`: `2.0`
- `lookback_days`: `30` (recent earnings & news window)
- `max_picks`: `12`

---

## Deploy Automated Sunday Runs + Free Website (GitHub Pages)

1. Push this folder to a GitHub repository.
2. Go to **Settings → Pages → Build and deployment → Source** and choose **GitHub Actions**.
3. Go to **Settings → Secrets and variables → Actions** and add your keys (`FINNHUB_API_KEY`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, etc.).
4. Go to **Actions → Weekly S&P 500 Quality Screener → Run workflow** to test immediately.
   After that, it automatically runs every **Sunday at 8:00 AM IST** (`30 2 * * 0` UTC), saves that week's archive under `site/data/history/`, updates the live dashboard, and sends your alert.

> **Privacy Note:** On a free GitHub plan, GitHub Pages URLs are public (only the final report JSON is published — your API keys stay private inside GitHub Secrets). If you want the dashboard password-protected, deploy `site/` to Cloudflare Pages with free Access protection instead.

---

## Run Tests

```powershell
pytest
```

## Project Layout

```
config/rules.yaml                   # All strict screening thresholds
screener/universe.py                # S&P 500 list + official SEC CIK map
screener/edgar.py                   # Rate-limited SEC EDGAR client + filing excerpts
screener/metrics.py                 # 5Y GAAP parser & ratio calculations
screener/finnhub_client.py          # Optional Finnhub live ratios, earnings & news
screener/ai_analyzer.py             # Optional Gemini/OpenAI JSON analyzer + fallback
screener/engine.py                  # Strict 3-stage funnel (zero padding)
screener/notify.py                  # Telegram + SMTP email alerts
screener/run.py                     # CLI entry point
site/                               # Zero-build static dashboard (HTML/CSS/JS + SVG charts)
.github/workflows/weekly-screener.yml
```
