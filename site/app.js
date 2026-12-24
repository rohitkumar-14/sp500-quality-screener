(() => {
  const GLOSSARY = [
    ["Quality Score (0–100)", "Measures how strong the business is: growth, profitability (ROIC/ROE/margins), debt safety, cash flow quality, and low share dilution. High = durable business."],
    ["Valuation Score (0–100)", "Measures how cheaply the stock trades right now based on DCF Fair Value upside, FCF Yield, P/E & EV/EBITDA vs industry peers, and PEG. Separate from Quality!"],
    ["Fair Value (DCF / P/B)", "Estimated intrinsic value per share. Uses a conservative 5-year Free Cash Flow DCF model for normal businesses, and Justified P/B for Banks & REITs."],
    ["ROE & ROIC", "Return on Equity / Invested Capital — shows how efficiently management turns money invested into actual profit. Higher is better (12–15%+ strong)."],
    ["EV / EBITDA", "Company's total value (including debt minus cash) divided by operating cash earnings. Lets you compare leveraged and debt-free companies fairly."],
    ["FCF Yield", "Free Cash Flow divided by Market Cap. Higher % means you get more real cash generated per dollar invested."],
    ["PEG Ratio", "P/E divided by earnings growth rate. Below 1.5 generally means you are paying a reasonable price for growth."],
    ["Interest Coverage", "Operating profit divided by interest expense. Shows how easily a company pays loan interest (below 1.5x is danger zone for non-banks)."],
    ["Debt / EBITDA", "Years of operating cash profit needed to repay total debt. Above 4x is flagged as high risk for non-financial companies."],
    ["Current Ratio", "Short-term assets divided by short-term bills. Above 1.0 means the company can comfortably pay bills due within 1 year."],
    ["SBC & Dilution", "Stock-Based Compensation — shares given to employees. High SBC increases total share count and shrinks your ownership slice over time."],
    ["Options Liquidity / IV", "Volume, Open Interest, and Bid-Ask spread show how easily options can be bought/sold without losing money to wide spreads. IV = expected price swing."],
  ];

  const state = { report: null, backtest: null, sortKey: "quality", sortDir: "desc", expanded: new Set() };
  const $ = (id) => document.getElementById(id);

  const esc = (s) => String(s ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
  const safeUrl = (u) => { try { const x = new URL(u); return (x.protocol === "https:" || x.protocol === "http:") ? x.href : ""; } catch { return ""; } };
  const fmtMoney = (v) => {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
    const n = Number(v), a = Math.abs(n), sg = n < 0 ? "-" : "";
    if (a >= 1e12) return `${sg}$${(a / 1e12).toFixed(2)}T`;
    if (a >= 1e9) return `${sg}$${(a / 1e9).toFixed(1)}B`;
    if (a >= 1e6) return `${sg}$${(a / 1e6).toFixed(0)}M`;
    return `${sg}$${a.toFixed(0)}`;
  };
  const fmtNum = (v, suf = "", d = 1) => (v === null || v === undefined || Number.isNaN(Number(v))) ? "—" : `${Number(v).toFixed(d)}${suf}`;
  const fmtPrice = (v) => (v === null || v === undefined || Number.isNaN(Number(v))) ? "—" : `$${Number(v).toFixed(2)}`;

  function getQualityScore(p) { return p.scores?.quality ?? p.score ?? 0; }
  function getValScore(p) { return p.scores?.valuation ?? null; }

  function scoreBar(val, color) {
    if (val === null || val === undefined) return `<span class="badge badge-muted">N/A</span>`;
    const pct = Math.max(0, Math.min(100, Number(val)));
    return `
      <div class="score-bar-wrap">
        <div class="score-top mono"><span>${pct.toFixed(0)}</span><span style="color:var(--text-muted);font-weight:400">/100</span></div>
        <div class="score-track"><div class="score-fill" style="width:${pct}%;background:${color};"></div></div>
      </div>`;
  }

  function fvCell(p) {
    const fv = p.fair_value || {};
    if (!fv.fair_value_usd) return `<span class="badge badge-muted">Run v2</span>`;
    const up = fv.upside_pct;
    const cls = up >= 15 ? "badge-pos" : (up <= -15 ? "badge-neg" : "badge-warn");
    return `
      <div class="fv-cell">
        <span class="fv-price mono">${fmtPrice(fv.fair_value_usd)}</span>
        <span class="fv-sub">${up !== null && up !== undefined ? `<span class="badge ${cls}">${up >= 0 ? "+" : ""}${up.toFixed(1)}%</span>` : esc(fv.status || "")}</span>
      </div>`;
  }

  function buildBarSvg(years, field, color, label) {
    const vals = years.map((y) => Number(y[field] ?? 0));
    const maxAbs = Math.max(...vals.map((v) => Math.abs(v)), 1e-6);
    const w = 140, h = 44, bw = Math.floor((w - 16) / Math.max(vals.length, 1)) - 4;
    const bars = vals.map((v, i) => {
      const bh = Math.max(3, Math.round((Math.abs(v) / maxAbs) * (h - 10)));
      const x = 8 + i * (bw + 4), y = h - bh - 2;
      const fill = v < 0 ? "var(--danger)" : color;
      return `<rect x="${x}" y="${y}" width="${bw}" height="${bh}" rx="2" fill="${fill}" opacity="${0.5 + (i / Math.max(vals.length - 1, 1)) * 0.5}"><title>FY${years[i].fy}: ${field === "eps" ? fmtPrice(years[i][field]) : fmtMoney(years[i][field])}</title></rect>`;
    }).join("");
    const last = years[years.length - 1]?.[field];
    return `<div class="mini-chart"><div class="mini-chart-title"><span>${esc(label)}</span><strong class="mono">${field === "eps" ? fmtPrice(last) : fmtMoney(last)}</strong></div><svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}">${bars}</svg></div>`;
  }

  function renderAllocBars(alloc) {
    if (!alloc) return `<div style="font-size:12px;color:var(--text-muted)">Cash allocation available on v2 reports.</div>`;
    const rows = [
      ["Operating CF", alloc.ocf, "#34d399"],
      ["CapEx / Buildout", alloc.capex, "#38bdf8"],
      ["Acquisitions", alloc.acquisitions, "#a78bfa"],
      ["Buybacks", alloc.buybacks, "#2dd4bf"],
      ["Dividends", alloc.dividends, "#fbbf24"],
      ["Debt Issued", alloc.debt_issued, "#f87171"],
      ["Debt Repaid", alloc.debt_repaid, "#60a5fa"],
    ].filter(([, v]) => v && v > 0);
    if (!rows.length) return `<div style="font-size:12px;color:var(--text-muted)">No itemized cash-flow lines in XBRL summary.</div>`;
    const maxV = Math.max(...rows.map(([, v]) => v), 1);
    return `<div class="alloc-list">${rows.map(([lbl, v, col]) => `
      <div class="alloc-row">
        <span>${esc(lbl)}</span>
        <div class="alloc-bar"><span style="width:${Math.round((v / maxV) * 100)}%;background:${col}"></span></div>
        <span class="mono" style="text-align:right">${fmtMoney(v)}</span>
      </div>`).join("")}</div>`;
  }

  function renderDetailHtml(p) {
    const years = p.years || [], r = p.ratios || {}, n = p.notes || {}, e = p.earnings || {}, c = p.cagr || {}, fv = p.fair_value || {};
    const peer = p.peer_comparison || {}, liqS = p.liquidity?.stock || {}, liqO = p.liquidity?.options || {};

    const charts = `<div class="charts-row">
      ${buildBarSvg(years, "revenue", "#38bdf8", "Revenue")}
      ${buildBarSvg(years, "net_income", "#34d399", "Net Income")}
      ${buildBarSvg(years, "eps", "#a78bfa", "Diluted EPS")}
      ${buildBarSvg(years, "fcf", "#2dd4bf", "Free Cash Flow")}
    </div>`;

    const yrRows = years.map((y) => `<tr>
      <td class="mono"><strong>FY${y.fy}</strong></td>
      <td class="mono">${fmtMoney(y.revenue)}</td>
      <td class="mono">${fmtNum(y.gross_margin_pct, "%", 1)}</td>
      <td class="mono">${fmtNum(y.operating_margin_pct, "%", 1)}</td>
      <td class="mono">${fmtNum(y.net_margin_pct, "%", 1)}</td>
      <td class="mono">${fmtPrice(y.eps)}</td>
      <td class="mono">${fmtMoney(y.fcf)}</td>
      <td class="mono">${fmtMoney(y.total_debt)}</td>
      <td class="mono">${fmtMoney(y.cash)}</td>
    </tr>`).join("");

    const ratioBoxes = [
      ["P/E", fmtNum(r.pe, "x", 1), peer.pe ? `Peer: ${peer.pe}x` : ""],
      ["EV / EBITDA", fmtNum(r.ev_to_ebitda, "x", 1), peer.ev_to_ebitda ? `Peer: ${peer.ev_to_ebitda}x` : ""],
      ["FCF Yield", fmtNum(r.fcf_yield_pct, "%", 2), ""],
      ["P/S", fmtNum(r.ps, "x", 1), ""],
      ["P/B", fmtNum(r.pb, "x", 1), ""],
      ["PEG", fmtNum(r.peg, "", 2), ""],
      ["ROIC", fmtNum(r.roic_pct, "%", 1), peer.roic_pct ? `Peer: ${peer.roic_pct}%` : ""],
      ["ROE", fmtNum(r.roe_pct, "%", 1), peer.roe_pct ? `Peer: ${peer.roe_pct}%` : ""],
      ["Debt/EBITDA", fmtNum(r.debt_to_ebitda, "x", 2), peer.debt_to_ebitda ? `Peer: ${peer.debt_to_ebitda}x` : ""],
      ["Int. Coverage", r.interest_coverage >= 999 ? "No Debt" : fmtNum(r.interest_coverage, "x", 1), ""],
      ["Current Ratio", fmtNum(r.current_ratio, "x", 2), ""],
      ["SBC % Rev", fmtNum(r.sbc_pct_revenue, "%", 1), `Dil: ${fmtNum(c.share_dilution_pct, "%/yr", 2)}`],
    ].map(([l, v, pr]) => `<div class="ratio-box"><div class="r-label">${esc(l)}</div><div class="r-val mono">${esc(v)}</div>${pr ? `<div class="r-peer">${esc(pr)}</div>` : ""}</div>`).join("");

    const fvAssump = fv.assumptions ? Object.entries(fv.assumptions).map(([k, v]) => `${k}: ${v}`).join(" · ") : "";
    const newsUrl = safeUrl(n.positive_news_url);
    const filingLinks = (p.filings || []).map((f) => {
      const u = safeUrl(f.url);
      return u ? `<a class="pill-link" href="${u}" target="_blank" rel="noopener noreferrer">${esc(f.form)} (${esc(f.filing_date)}) ↗</a>` : "";
    }).join("");

    const earnTxt = e && e.date
      ? `Latest Quarter (${esc(e.date)}): EPS ${e.eps_actual ?? "—"} vs est ${e.eps_estimate ?? "—"} (${e.eps_beat ? "BEAT" : e.eps_beat === false ? "MISS" : "N/A"})${e.quarters_checked ? ` · ${e.beats_last_4q}/${e.quarters_checked} beats last 4Q` : ""}`
      : "Quarterly earnings require FINNHUB_API_KEY.";

    const stockLabel = `${esc(p.ticker)} · ${esc(p.name)}`;
    const fvUpBadge = (fv.upside_pct !== null && fv.upside_pct !== undefined)
      ? `<span class="badge ${fv.upside_pct >= 15 ? "badge-pos" : fv.upside_pct <= -15 ? "badge-neg" : "badge-warn"}">${fv.upside_pct >= 0 ? "+" : ""}${fv.upside_pct}%</span>`
      : "";

    const detailHeader = `
      <div class="detail-header">
        <div class="detail-header-left">
          <span class="ticker-pill mono">${esc(p.ticker)}</span>
          <div>
            <div class="detail-company">${esc(p.name)}</div>
            <div class="detail-sub">${esc(p.industry_group || p.sector)}${p.sub_industry ? ` · ${esc(p.sub_industry)}` : ""} · ${esc(p.reporting_period || "")}</div>
          </div>
        </div>
        <div class="detail-header-stats">
          <span class="badge badge-muted">Quality ${fmtNum(getQualityScore(p), "/100", 0)}</span>
          <span class="badge badge-muted">Valuation ${getValScore(p) !== null ? fmtNum(getValScore(p), "/100", 0) : "N/A"}</span>
          ${fv.fair_value_usd ? `<span class="badge badge-muted mono">Fair Value ${fmtPrice(fv.fair_value_usd)}</span>${fvUpBadge}` : ""}
        </div>
      </div>`;

    const allNews = Array.isArray(p.recent_news) ? p.recent_news : [];
    const posUrlNorm = safeUrl(n.positive_news_url);
    const newsItemsHtml = [];

    if (n.positive_news_headline) {
      const cardTag = posUrlNorm ? `a href="${posUrlNorm}" target="_blank" rel="noopener noreferrer"` : "div";
      const closeTag = posUrlNorm ? "a" : "div";
      newsItemsHtml.push(`
        <${cardTag} class="news-card featured">
          <div class="news-meta"><span class="badge badge-pos">Top Catalyst</span><span>${esc(p.ticker)}</span>${posUrlNorm ? "<span>Read ↗</span>" : ""}</div>
          <div class="news-headline">${esc(n.positive_news_headline)}</div>
        </${closeTag}>`);
    }

    allNews.forEach((item) => {
      const u = safeUrl(item.url);
      if (!u || (posUrlNorm && u === posUrlNorm)) return;
      newsItemsHtml.push(`
        <a class="news-card" href="${u}" target="_blank" rel="noopener noreferrer">
          <div class="news-meta">
            ${item.source ? `<span class="badge badge-muted">${esc(item.source)}</span>` : ""}
            ${item.date ? `<span class="mono">${esc(item.date)}</span>` : ""}
            <span>↗</span>
          </div>
          <div class="news-headline">${esc(item.headline)}</div>
          ${item.summary ? `<div class="news-summary">${esc(item.summary.slice(0, 170))}${item.summary.length > 170 ? "..." : ""}</div>` : ""}
        </a>`);
    });

    const newsFeedHtml = newsItemsHtml.length
      ? `<div class="news-feed">${newsItemsHtml.slice(0, 6).join("")}</div>`
      : `<div style="font-size:12px;color:var(--text-muted)">No recent news headlines found for ${esc(p.ticker)}.</div>`;

    return `${detailHeader}<div class="detail-grid">
      <div>
        <div class="sub-card">
          <h3><span>5-Year Financial History</span><span class="card-ticker-tag mono">${stockLabel}</span></h3>
          ${charts}
          <div class="table-scroll"><table class="mini-table">
            <thead><tr><th>FY</th><th>Sales</th><th>Gross Mgn</th><th>Op Mgn</th><th>Net Mgn</th><th>EPS</th><th>FCF</th><th>Debt</th><th>Cash</th></tr></thead>
            <tbody>${yrRows}</tbody>
          </table></div>
          <div class="link-row">
            ${filingLinks}
          </div>
          <div style="margin-top:8px;font-size:11px;color:var(--text-muted)">Sources: ${(p.data_sources || ["SEC EDGAR"]).map(esc).join(" · ")}</div>
        </div>

        <div class="sub-card">
          <h3><span>Exact 10-K Cash &amp; Capital Allocation</span><span class="card-ticker-tag mono">${esc(p.ticker)}</span></h3>
          ${renderAllocBars(p.cash_allocation)}
        </div>

        <div class="sub-card">
          <h3><span>Major News &amp; Headlines</span><span class="card-ticker-tag mono">${stockLabel}</span></h3>
          ${newsFeedHtml}
        </div>
      </div>

      <div>
        <div class="sub-card">
          <h3><span>Estimated Fair Value · ${esc(fv.status || "Model")}</span><span class="card-ticker-tag mono">${esc(p.ticker)}</span></h3>
          <div style="display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:6px;">
            <span class="mono" style="font-size:26px;font-weight:700;color:var(--accent)">${fmtPrice(fv.fair_value_usd)}</span>
            <span style="font-size:12.5px;color:var(--text-muted)">vs price <strong class="mono">${fmtPrice(fv.current_price_usd)}</strong></span>
            ${fvUpBadge}
          </div>
          <div style="font-size:11.5px;color:var(--text-muted)">Method: ${esc(fv.method || "N/A")}${fvAssump ? ` · ${esc(fvAssump)}` : ""}</div>
        </div>

        <div class="sub-card">
          <h3><span>Valuation &amp; Health Ratios (vs Sector Median)</span><span class="card-ticker-tag mono">${esc(p.ticker)}</span></h3>
          <div class="ratios-grid">${ratioBoxes}</div>
          <div style="font-size:11px;color:var(--text-muted)">Forward P/E: ${esc(r.forward_pe ?? "Requires paid FMP / consensus API")}</div>
        </div>

        <div class="sub-card">
          <h3><span>Stock &amp; Options Liquidity (Separate)</span><span class="card-ticker-tag mono">${esc(p.ticker)}</span></h3>
          <div class="ratios-grid" style="grid-template-columns:repeat(2,1fr);margin-bottom:0">
            <div class="ratio-box"><div class="r-label">20D Avg $ Volume</div><div class="r-val mono">${fmtMoney(liqS.avg_daily_dollar_volume_usd)}</div><div class="r-peer">${esc(liqS.note || liqS.source || "")}</div></div>
            <div class="ratio-box"><div class="r-label">Options Tier</div><div class="r-val">${esc(liqO.liquidity_tier || "Key Required")}</div><div class="r-peer">${liqO.avg_iv_pct ? `IV ${liqO.avg_iv_pct}% · Spread ${liqO.avg_bid_ask_spread_pct ?? "—"}%` : esc(liqO.note || "")}</div></div>
          </div>
        </div>

        <div class="sub-card">
          <h3><span>Filing Reasons, Earnings &amp; Risk</span><span class="card-ticker-tag mono">${stockLabel}</span></h3>
          <div class="note-list">
            <div class="note-item"><strong>Profit / EPS Dip Note (${esc(p.ticker)})</strong>${esc(n.profit_dip_reason || "No dip.")}</div>
            <div class="note-item"><strong>Debt Change Reason (${esc(p.ticker)})</strong>${esc(n.debt_increase_reason || "Debt flat/declining.")}</div>
            <div class="note-item"><strong>Cash Change Summary (${esc(p.ticker)})</strong>${esc(n.cash_change_reason || "See SEC cash allocation bars.")}</div>
            <div class="note-item"><strong>Quarterly Earnings (${esc(p.ticker)})</strong>${earnTxt}</div>
            <div class="note-item risk"><strong>Main Risk — ${esc(p.ticker)} (1-Line)</strong>${esc(n.main_risk || "—")}</div>
          </div>
        </div>
      </div>
    </div>`;
  }

  function renderStockTable(container, list, allowExpand = true, emptyTitle = "0 Stocks Qualified", emptyBody = "Strict rules enforced — zero padding.") {
    if (!list.length) {
      container.innerHTML = `<div class="empty-state"><h3>${esc(emptyTitle)}</h3><p>${esc(emptyBody)}</p></div>`;
      return;
    }
    const cols = [["", ""], ["ticker", "Stock"], ["quality", "Quality"], ["valuation", "Valuation"], ["fv", "Fair Value"], ["mcap", "Mkt Cap"], ["roic", "ROIC / ROE"], ["pe", "P/E"], ["ev", "EV/EBITDA"], ["opt", "Options"]];
    const thead = cols.map(([k, l]) => k ? `<th data-sort="${k}">${l}${state.sortKey === k ? (state.sortDir === "asc" ? " ▲" : " ▼") : ""}</th>` : `<th></th>`).join("");
    const rows = list.map((p) => {
      const open = allowExpand && state.expanded.has(p.ticker);
      const r = p.ratios || {};
      const opt = p.liquidity?.options?.liquidity_tier || "—";
      const qCol = getQualityScore(p) >= 70 ? "var(--positive)" : (getQualityScore(p) >= 50 ? "var(--warning)" : "var(--danger)");
      const vScore = getValScore(p);
      const vCol = vScore >= 65 ? "var(--positive)" : (vScore >= 45 ? "var(--warning)" : "var(--danger)");
      return `
        <tr class="pick-row${open ? " is-open" : ""}" data-ticker="${esc(p.ticker)}">
          <td><button class="expand-btn" type="button">${open ? "−" : "+"}</button></td>
          <td class="stock-cell"><div class="ticker">${esc(p.ticker)}</div><div class="name">${esc(p.name)} · ${esc(p.industry_group || p.sector)}</div></td>
          <td>${scoreBar(getQualityScore(p), qCol)}</td>
          <td>${scoreBar(vScore, vCol)}</td>
          <td>${fvCell(p)}</td>
          <td class="mono">${fmtMoney(p.market_cap_usd)}</td>
          <td class="mono">${fmtNum(r.roic_pct, "%", 1)} / ${fmtNum(r.roe_pct, "%", 1)}</td>
          <td class="mono">${fmtNum(r.pe, "x", 1)}</td>
          <td class="mono">${fmtNum(r.ev_to_ebitda, "x", 1)}</td>
          <td><span class="badge ${opt === "Active" ? "badge-pos" : "badge-muted"}">${esc(opt)}</span></td>
        </tr>
        ${open ? `<tr class="detail-row"><td colspan="10">${renderDetailHtml(p)}</td></tr>` : ""}`;
    }).join("");
    container.innerHTML = `<div class="table-scroll"><table class="data-table"><thead><tr>${thead}</tr></thead><tbody>${rows}</tbody></table></div>`;

    container.querySelectorAll("th[data-sort]").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.sort;
      if (state.sortKey === k) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      else { state.sortKey = k; state.sortDir = (k === "ticker" || k === "pe" || k === "ev") ? "asc" : "desc"; }
      renderAll();
    }));
    container.querySelectorAll("tr.pick-row").forEach((tr) => tr.addEventListener("click", () => {
      const t = tr.dataset.ticker;
      if (state.expanded.has(t)) state.expanded.delete(t); else state.expanded.add(t);
      renderAll();
    }));
  }

  function sortList(list) {
    const getV = (p, k) => {
      const r = p.ratios || {};
      switch (k) {
        case "ticker": return p.ticker || "";
        case "quality": return getQualityScore(p);
        case "valuation": return getValScore(p) ?? -1;
        case "fv": return p.fair_value?.upside_pct ?? -999;
        case "mcap": return p.market_cap_usd ?? -1;
        case "roic": return r.roic_pct ?? -999;
        case "pe": return r.pe ?? 9999;
        case "ev": return r.ev_to_ebitda ?? 9999;
        default: return getQualityScore(p);
      }
    };
    return [...list].sort((a, b) => {
      const av = getV(a, state.sortKey), bv = getV(b, state.sortKey);
      return typeof av === "string" ? (state.sortDir === "asc" ? av.localeCompare(bv) : bv.localeCompare(av)) : (state.sortDir === "asc" ? av - bv : bv - av);
    });
  }

  function renderIssueTable(container, list, searchVal) {
    const q = (searchVal || "").trim().toLowerCase();
    const filtered = (list || []).filter((d) => !q || `${d.ticker} ${d.name} ${d.sector} ${(d.reasons || []).join(" ")}`.toLowerCase().includes(q));
    if (!filtered.length) { container.innerHTML = `<div class="empty-state"><h3>None found</h3><p>No companies matched this filter.</p></div>`; return; }
    const rows = filtered.map((d) => {
      const detail = (d.issues && d.issues.length)
        ? d.issues.map((i) => `<div style="margin-bottom:5px"><strong>${esc(i.rule)}</strong> · <span class="mono">${esc(i.metric)} = ${esc(i.value)}</span> <span style="color:var(--text-muted)">(${esc(i.source)})</span><div style="font-size:11.5px;color:var(--text-muted)">${esc(i.reason)}${i.trend && i.trend !== "Latest FY" ? ` · Trend: ${esc(i.trend)}` : ""}</div></div>`).join("")
        : (d.reasons || []).map((r) => `<div>• ${esc(r)}</div>`).join("");
      return `<tr><td class="stock-cell"><div class="ticker">${esc(d.ticker)}</div><div class="name">${esc(d.name)} · ${esc(d.sector)}</div></td><td><span class="badge ${d.stage?.includes("Hard") ? "badge-neg" : "badge-warn"}">${esc(d.stage || "")}</span></td><td>${detail}</td></tr>`;
    }).join("");
    container.innerHTML = `<div class="table-scroll"><table class="data-table"><thead><tr><th>Stock</th><th>Category</th><th>Rule, Value, Trend &amp; Source</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function renderChanges(rep) {
    const ch = rep.weekly_changes || {};
    const newList = (ch.newly_qualified || []).map((t) => `<span class="badge badge-pos" style="margin:3px">${esc(t)}</span>`).join("") || "None";
    const remList = (ch.removed || []).map((x) => `<div style="margin-bottom:6px"><strong>${esc(x.ticker)}</strong>: ${esc((x.reasons || []).join("; "))}</div>`).join("") || "None";
    const alerts = (ch.material_alerts || []).map((a) => `<div class="note-item" style="margin-bottom:6px"><strong>${esc(a.ticker)} · ${esc(a.type)}</strong>${esc(a.detail)}</div>`).join("") || "No active monitoring alerts.";
    $("changesContainer").innerHTML = `
      <div class="changes-grid">
        <div class="rule-card"><h3>Newly Qualifying</h3><p>Compared to: ${esc(ch.compared_to_date || "First v2 baseline")}</p><div>${newList}</div></div>
        <div class="rule-card"><h3>Removed From Shortlist</h3><div>${remList}</div></div>
        <div class="rule-card"><h3>Material Alerts</h3><div>${alerts}</div></div>
      </div>`;
  }

  function renderIndustriesAndBacktest(rep) {
    const bt = state.backtest;
    if (bt) {
      const q = bt.qualified_group || {}, rj = bt.rejected_group || {};
      $("backtestContainer").innerHTML = `
        <div class="rule-card">
          <h3>Out-of-Sample 2-Year Fundamental Backtest (SEC EDGAR) <span class="badge badge-pos">No Look-Ahead</span></h3>
          <p>${esc(bt.method)} ${esc(bt.note)}</p>
          <div class="changes-grid" style="margin-top:10px">
            <div class="ratio-box"><div class="r-label">Qualified Group (${q.count})</div><div class="r-val mono">Rev +${q.median_2y_rev_growth_pct}% · EPS +${q.median_2y_eps_growth_pct}%</div><div class="r-peer">Stayed profitable: ${q.remained_profitable_pct}%</div></div>
            <div class="ratio-box"><div class="r-label">Rejected Group (${rj.count})</div><div class="r-val mono">Rev +${rj.median_2y_rev_growth_pct}% · EPS +${rj.median_2y_eps_growth_pct}%</div><div class="r-peer">Stayed profitable: ${rj.remained_profitable_pct}%</div></div>
          </div>
        </div>`;
    } else {
      $("backtestContainer").innerHTML = "";
    }

    const profiles = rep.industry_benchmarks || [];
    const meds = rep.sector_medians || {};
    $("industriesContainer").innerHTML = profiles.map((pr) => {
      const m = meds[pr.sector] || {};
      return `<div class="rule-card">
        <h3>${esc(pr.sector)} <span class="badge badge-muted">${esc(pr.fair_value_method === "justified_pb" ? "Justified P/B" : "DCF")}</span></h3>
        <p>${esc(pr.notes)}</p>
        <ul>
          <li>WACC: <strong>${pr.wacc_pct}%</strong> · Min ROE: <strong>${pr.min_roe_pct}%</strong>${pr.min_roic_pct ? ` · Min ROIC: <strong>${pr.min_roic_pct}%</strong>` : ""}</li>
          <li>Int. Coverage floor: <strong>${pr.min_interest_coverage_pass ? pr.min_interest_coverage_pass + "x" : "Bank Exception"}</strong> · D/EBITDA warn: <strong>${pr.max_debt_to_ebitda_warn ? pr.max_debt_to_ebitda_warn + "x" : "Exception"}</strong></li>
          <li>Live Peer Median — P/E: <strong>${m.pe ?? "—"}</strong> · EV/EBITDA: <strong>${m.ev_to_ebitda ?? "—"}</strong> · ROIC: <strong>${m.roic_pct ?? "—"}%</strong></li>
        </ul>
      </div>`;
    }).join("");
  }

  function renderAll() {
    const rep = state.report;
    if (!rep) return;

    const notices = rep.mode?.notices || [];
    $("modeBanner").hidden = !notices.length;
    $("modeBanner").innerHTML = notices.map((x) => `<div class="banner">${esc(x)}</div>`).join("");

    const picks = rep.picks || [];
    const underSet = new Set(rep.below_fair_value || []);
    const expSet = new Set(rep.strong_but_expensive || []);
    const under = picks.filter((p) => underSet.has(p.ticker) || (p.fair_value?.upside_pct ?? -1) > 0);
    const exp = picks.filter((p) => expSet.has(p.ticker) || ((p.fair_value?.upside_pct ?? 0) <= -15));
    const warns = rep.warnings || [];
    const rejs = rep.hard_rejected || rep.dropped_near_misses || [];
    const ch = rep.weekly_changes || {};

    $("kpiPassed").textContent = `${picks.length}`;
    $("kpiPassedMeta").textContent = `Out of ${rep.funnel?.screened_universe ?? 0} screened · max 12`;
    $("kpiBelowFv").textContent = `${under.length}`;
    $("kpiWarnings").textContent = `${rep.funnel?.warning_count ?? warns.length}`;
    $("kpiRejected").textContent = `${rep.funnel?.hard_rejected_count ?? rejs.length}`;

    $("cntPicks").textContent = `${picks.length}`;
    $("cntUnder").textContent = `${under.length}`;
    $("cntExp").textContent = `${exp.length}`;
    $("cntWarn").textContent = `${warns.length}`;
    $("cntRej").textContent = `${rejs.length}`;
    $("cntChanges").textContent = `${(ch.newly_qualified?.length || 0) + (ch.removed?.length || 0) + (ch.material_alerts?.length || 0)}`;
    $("lastUpdatedText").textContent = `Run: ${rep.run_date} · Earnings: ${rep.mode?.earnings_mode || "quarterly"} · AI: ${rep.mode?.ai_provider || "—"}`;

    const pq = ($("pickSearch").value || "").trim().toLowerCase();
    const filteredPicks = picks.filter((p) => !pq || `${p.ticker} ${p.name} ${p.sector} ${p.industry_group || ""}`.toLowerCase().includes(pq));
    renderStockTable($("picksContainer"), sortList(filteredPicks));
    renderStockTable($("underContainer"), sortList(under), true, "No shortlisted stocks currently below Fair Value", "Strong stocks are currently fairly valued or expensive — see Strong · Expensive.");
    renderStockTable($("expContainer"), sortList(exp), true, "No expensive outliers", "High-quality stocks trading above intrinsic estimate appear here without being rejected.");
    renderChanges(rep);
    renderIssueTable($("warnContainer"), warns, $("warnSearch").value);
    renderIssueTable($("rejContainer"), rejs, $("rejSearch").value);
    renderIndustriesAndBacktest(rep);
  }

  async function loadReport(path) {
    try {
      const r = await fetch(path, { cache: "no-store" });
      if (!r.ok) throw new Error("missing");
      state.report = await r.json();
      state.expanded.clear();
      if ((state.report.picks || []).length) state.expanded.add(state.report.picks[0].ticker);
      renderAll();
    } catch {
      $("picksContainer").innerHTML = `<div class="empty-state"><h3>No report yet</h3><p>Run <code>python -m screener.run</code>.</p></div>`;
    }
  }

  async function init() {
    $("glossaryBody").innerHTML = GLOSSARY.map(([t, d]) => `<div class="g-item"><strong>${esc(t)}</strong>${esc(d)}</div>`).join("");
    $("glossaryBtn").addEventListener("click", () => { $("glossaryModal").hidden = false; });
    $("glossaryClose").addEventListener("click", () => { $("glossaryModal").hidden = true; });
    $("glossaryCloseBg").addEventListener("click", () => { $("glossaryModal").hidden = true; });

    const saved = localStorage.getItem("theme") || "dark";
    document.documentElement.setAttribute("data-theme", saved);
    $("themeIcon").textContent = saved === "dark" ? "☀" : "☾";
    $("themeToggle").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("theme", next);
      $("themeIcon").textContent = next === "dark" ? "☀" : "☾";
    });

    document.querySelectorAll(".tab-btn").forEach((btn) => btn.addEventListener("click", () => {
      const t = btn.dataset.tab;
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === t));
      document.querySelectorAll(".tab-panel").forEach((p) => { const a = p.id === `tab-${t}`; p.classList.toggle("active", a); p.hidden = !a; });
    }));

    ["pickSearch", "warnSearch", "rejSearch"].forEach((id) => $(id).addEventListener("input", renderAll));

    try {
      const btResp = await fetch("data/backtest.json", { cache: "no-store" });
      if (btResp.ok) state.backtest = await btResp.json();
    } catch {}

    const sel = $("weekSelect");
    try {
      const r = await fetch("data/index.json", { cache: "no-store" });
      const idx = await r.json();
      const reps = idx.reports || [];
      sel.innerHTML = reps.map((x, i) => `<option value="${esc(x.file)}">${esc(x.date)} (${x.final_count} passed)${i === 0 ? " · Latest" : ""}</option>`).join("");
      sel.addEventListener("change", () => loadReport(sel.value));
      await loadReport(reps[0]?.file || "data/latest.json");
    } catch {
      sel.innerHTML = `<option value="data/latest.json">Latest</option>`;
      await loadReport("data/latest.json");
    }
  }

  init();
})();
