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
    ["Gross / Operating / Net Margin", "Shows how much profit stays from every $100 of sales after direct costs, operating expenses, and taxes/interest. Stable or rising margins = pricing power."],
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

  const getQualityScore = (p) => p.scores?.quality ?? p.score ?? 0;
  const getValScore = (p) => p.scores?.valuation ?? null;
  const hasAnyLiveLiquidity = (rep) => (rep?.picks || []).some((p) => (p.liquidity?.stock?.source && p.liquidity.stock.source !== "Unavailable") || (p.liquidity?.options?.source && p.liquidity.options.source !== "Unavailable"));

  function scoreBar(val, color) {
    if (val === null || val === undefined) return `<span class="badge badge-muted">N/A</span>`;
    const pct = Math.max(0, Math.min(100, Number(val)));
    return `
      <div class="score-bar-wrap">
        <div class="score-top mono"><span>${pct.toFixed(0)}</span><span style="color:var(--text-muted);font-weight:400">/100</span></div>
        <div class="score-track"><div class="score-fill fill-anim" style="width:${pct}%;background:${color};"></div></div>
      </div>`;
  }

  function scoreRingSvg(val, label, color) {
    const score = (val === null || val === undefined) ? 0 : Math.max(0, Math.min(100, Number(val)));
    const r = 19, circ = 2 * Math.PI * r;
    const offset = circ * (1 - score / 100);
    const tier = score >= 75 ? "Strong" : score >= 50 ? "Solid" : "Cautious";
    const disp = (val === null || val === undefined) ? "—" : score.toFixed(0);
    return `
      <div class="score-ring">
        <svg width="46" height="46" viewBox="0 0 46 46" aria-label="${esc(label)} ${disp}">
          <circle cx="23" cy="23" r="${r}" fill="none" stroke="var(--surface-2)" stroke-width="4.5" />
          <circle cx="23" cy="23" r="${r}" fill="none" stroke="${color}" stroke-width="4.5"
            stroke-linecap="round" stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}"
            transform="rotate(-90 23 23)" style="transition:stroke-dashoffset 0.7s ease" />
          <text x="23" y="27" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="700" class="mono">${disp}</text>
        </svg>
        <div class="ring-meta"><strong>${esc(label)}</strong><span style="color:${color}">${val === null ? "N/A" : tier}</span></div>
      </div>`;
  }

  function fvCell(p) {
    const fv = p.fair_value || {};
    if (!fv.fair_value_usd) return `<span class="badge badge-muted">—</span>`;
    const up = fv.upside_pct;
    const cls = up >= 15 ? "badge-pos" : (up <= -15 ? "badge-neg" : "badge-warn");
    return `
      <div class="fv-cell">
        <span class="fv-price mono">${fmtPrice(fv.fair_value_usd)}</span>
        <span class="fv-sub">${up !== null && up !== undefined ? `<span class="badge ${cls}">${up >= 0 ? "+" : ""}${up.toFixed(1)}%</span>` : esc(fv.status || "")}</span>
      </div>`;
  }

  function renderScatterPlot(picks) {
    const wrap = $("scatterChart");
    if (!picks.length) { wrap.innerHTML = `<div class="empty-state" style="padding:24px"><p>No picks to plot this week.</p></div>`; return; }
    const W = 560, H = 260, padL = 44, padR = 20, padT = 18, padB = 36;
    const iw = W - padL - padR, ih = H - padT - padB;
    const qs = picks.map((p) => getQualityScore(p));
    const minQ = Math.max(0, Math.floor((Math.min(...qs) - 5) / 5) * 5);
    const maxQ = 100;
    const xOf = (q) => padL + ((Math.max(minQ, Math.min(maxQ, q)) - minQ) / Math.max(maxQ - minQ, 1)) * iw;
    const yOf = (v) => padT + ih - (Math.max(0, Math.min(100, v)) / 100) * ih;

    const midY = yOf(50);
    const midX = xOf((minQ + maxQ) / 2);

    const gridLines = [0, 25, 50, 75, 100].map((v) => {
      const y = yOf(v);
      return `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--border)" stroke-dasharray="${v === 50 ? "4 4" : "2 4"}" opacity="0.7" />
              <text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="10" fill="var(--text-muted)" class="mono">${v}</text>`;
    }).join("");

    const dots = picks.map((p, idx) => {
      const q = getQualityScore(p);
      const v = getValScore(p) ?? 50;
      const cx = xOf(q), cy = yOf(v);
      const up = p.fair_value?.upside_pct;
      const col = (up !== null && up !== undefined && up > 0) ? "var(--positive)" : ((up !== null && up !== undefined && up <= -15) ? "var(--danger)" : "var(--warning)");
      const labelY = cy < padT + 18 ? cy + 16 : cy - 11;
      return `
        <g class="scatter-dot" data-ticker="${esc(p.ticker)}" style="--d:${idx * 35}ms">
          <title>${esc(p.ticker)} (${esc(p.name)}) — Quality: ${q}, Valuation: ${v}${up !== null && up !== undefined ? `, Fair Value: ${up >= 0 ? "+" : ""}${up}%` : ""}</title>
          <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="7.5" fill="${col}" fill-opacity="0.88" stroke="var(--surface)" stroke-width="1.8" />
          <text x="${cx.toFixed(1)}" y="${labelY.toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" fill="var(--text)" class="mono">${esc(p.ticker)}</text>
        </g>`;
    }).join("");

    wrap.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Quality versus Valuation scatter plot">
        <rect x="${midX}" y="${padT}" width="${W - padR - midX}" height="${midY - padT}" fill="var(--positive)" opacity="0.06" rx="4" />
        <text x="${W - padR - 6}" y="${padT + 13}" text-anchor="end" font-size="9.5" font-weight="700" fill="var(--positive)" opacity="0.85">BEST ZONE · STRONG &amp; CHEAP</text>
        <text x="${W - padR - 6}" y="${H - padB - 6}" text-anchor="end" font-size="9.5" fill="var(--text-muted)" opacity="0.7">STRONG · EXPENSIVE</text>
        ${gridLines}
        <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${H - padB}" stroke="var(--border-bright)" />
        <line x1="${padL}" y1="${H - padB}" x2="${W - padR}" y2="${H - padB}" stroke="var(--border-bright)" />
        <text x="${(padL + W - padR) / 2}" y="${H - 8}" text-anchor="middle" font-size="10.5" fill="var(--text-muted)">Financial Quality Score (${minQ}–100) →</text>
        <text x="13" y="${(padT + H - padB) / 2}" text-anchor="middle" font-size="10.5" fill="var(--text-muted)" transform="rotate(-90 13 ${(padT + H - padB) / 2})">Valuation Score →</text>
        ${dots}
      </svg>`;

    wrap.querySelectorAll(".scatter-dot").forEach((g) => g.addEventListener("click", () => {
      const t = g.dataset.ticker;
      document.querySelector('.tab-btn[data-tab="picks"]').click();
      state.expanded.add(t);
      renderAll();
      setTimeout(() => {
        const row = document.querySelector(`tr.pick-row[data-ticker="${t}"]`);
        if (row) row.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 60);
    }));
  }

  function renderFunnelChart(f) {
    const total = Math.max(f.screened_universe || f.sp500_total || 1, 1);
    const stages = [
      ["S&P 500 Screened", f.screened_universe || 0, "var(--accent-2)"],
      ["Stage 1 · SEC 5Y", f.stage1_passed || 0, "#818cf8"],
      ["Stage 2 · Live Gate", f.stage2_passed || 0, "var(--warning)"],
      ["Final Shortlist", f.final_count || 0, "var(--positive)"],
    ];
    $("funnelChart").innerHTML = `<div class="funnel-list">${stages.map(([lbl, val, col], i) => {
      const pct = Math.max(val > 0 ? 4 : 0, Math.round((val / total) * 100));
      return `<div class="h-bar-row">
        <span>${esc(lbl)}</span>
        <div class="h-bar-track"><span class="h-bar-fill fill-anim" style="width:${pct}%;background:${col};--d:${i * 70}ms"></span></div>
        <span class="h-bar-val mono">${val}</span>
      </div>`;
    }).join("")}</div>`;
  }

  function renderSectorChart(picks) {
    if (!picks.length) { $("sectorChart").innerHTML = `<div style="font-size:12px;color:var(--text-muted)">No passing sectors yet.</div>`; return; }
    const counts = {};
    picks.forEach((p) => { const s = p.industry_group || p.sector || "Other"; counts[s] = (counts[s] || 0) + 1; });
    const palette = ["var(--accent)", "var(--accent-2)", "#a78bfa", "var(--positive)", "var(--warning)", "#f472b6"];
    const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
    $("sectorChart").innerHTML = `<div class="sector-list">${entries.map(([sec, cnt], i) => {
      const pct = Math.round((cnt / picks.length) * 100);
      return `<div class="h-bar-row">
        <span title="${esc(sec)}">${esc(sec.length > 15 ? sec.slice(0, 14) + "…" : sec)}</span>
        <div class="h-bar-track"><span class="h-bar-fill fill-anim" style="width:${pct}%;background:${palette[i % palette.length]};--d:${i * 60}ms"></span></div>
        <span class="h-bar-val mono">${cnt}</span>
      </div>`;
    }).join("")}</div>`;
  }

  function buildBarSvg(years, field, color, label, cagrPct) {
    const vals = years.map((y) => Number(y[field] ?? 0));
    const maxAbs = Math.max(...vals.map((v) => Math.abs(v)), 1e-6);
    const w = 148, h = 58, plotH = 38, bw = Math.floor((w - 16) / Math.max(vals.length, 1)) - 4;
    const bars = vals.map((v, i) => {
      const bh = Math.max(4, Math.round((Math.abs(v) / maxAbs) * plotH));
      const x = 8 + i * (bw + 4), y = 42 - bh;
      const fill = v < 0 ? "var(--danger)" : color;
      const yrLbl = String(years[i].fy).slice(-2);
      return `
        <rect class="bar-anim" x="${x}" y="${y}" width="${bw}" height="${bh}" rx="3" fill="${fill}" opacity="${0.52 + (i / Math.max(vals.length - 1, 1)) * 0.48}" style="--d:${i * 55}ms">
          <title>FY${years[i].fy}: ${field === "eps" ? fmtPrice(years[i][field]) : fmtMoney(years[i][field])}</title>
        </rect>
        <text x="${x + bw / 2}" y="54" text-anchor="middle" font-size="8.5" fill="var(--text-muted)" class="mono">'${yrLbl}</text>`;
    }).join("");
    const last = years[years.length - 1]?.[field];
    const cagrBadge = (cagrPct !== null && cagrPct !== undefined)
      ? `<span class="badge ${cagrPct >= 0 ? "badge-pos" : "badge-neg"}" style="font-size:9.5px;padding:1px 5px">5Y ${cagrPct >= 0 ? "+" : ""}${cagrPct}%/yr</span>`
      : "";
    return `
      <div class="mini-chart">
        <div class="mini-chart-title"><span>${esc(label)}</span><strong class="mono">${field === "eps" ? fmtPrice(last) : fmtMoney(last)}</strong></div>
        <div class="mini-chart-cagr">${cagrBadge}</div>
        <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}">${bars}</svg>
      </div>`;
  }

  function buildMarginLineSvg(years, ticker) {
    const series = [
      ["Gross %", "gross_margin_pct", "#38bdf8"],
      ["Operating %", "operating_margin_pct", "#2dd4bf"],
      ["Net %", "net_margin_pct", "#a78bfa"],
    ].map(([lbl, key, col]) => ({ lbl, key, col, vals: years.map((y) => y[key]) }))
     .filter((s) => s.vals.some((v) => v !== null && v !== undefined));
    if (!series.length) return "";

    const allV = series.flatMap((s) => s.vals.filter((v) => v !== null && v !== undefined));
    const minV = Math.floor(Math.min(...allV, 0) / 5) * 5;
    const maxV = Math.ceil((Math.max(...allV, 10) + 5) / 5) * 5;
    const W = 440, H = 96, padL = 34, padR = 14, padT = 10, padB = 20;
    const iw = W - padL - padR, ih = H - padT - padB;
    const xOf = (i) => padL + (i / Math.max(years.length - 1, 1)) * iw;
    const yOf = (v) => padT + ih - ((v - minV) / Math.max(maxV - minV, 1)) * ih;

    const lines = series.map((s) => {
      const pts = s.vals.map((v, i) => (v !== null && v !== undefined) ? `${xOf(i).toFixed(1)},${yOf(v).toFixed(1)}` : null).filter(Boolean);
      const dots = s.vals.map((v, i) => (v !== null && v !== undefined) ? `<circle cx="${xOf(i).toFixed(1)}" cy="${yOf(v).toFixed(1)}" r="3" fill="${s.col}"><title>${s.lbl} FY${years[i].fy}: ${v.toFixed(1)}%</title></circle>` : "").join("");
      return `<polyline class="line-anim" fill="none" stroke="${s.col}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" points="${pts.join(" ")}" />${dots}`;
    }).join("");

    const xTicks = years.map((y, i) => `<text x="${xOf(i).toFixed(1)}" y="${H - 4}" text-anchor="middle" font-size="9" fill="var(--text-muted)" class="mono">FY${String(y.fy).slice(-2)}</text>`).join("");
    const legend = series.map((s) => `<span><i style="background:${s.col}"></i>${s.lbl}</span>`).join("");
    return `
      <div class="margin-chart-box">
        <div class="margin-chart-head">
          <strong>Profit Margin Trend (%) — ${esc(ticker)}</strong>
          <div class="legend-inline">${legend}</div>
        </div>
        <svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}">
          <line x1="${padL}" y1="${yOf(minV)}" x2="${W - padR}" y2="${yOf(minV)}" stroke="var(--border)" />
          <line x1="${padL}" y1="${yOf(maxV)}" x2="${W - padR}" y2="${yOf(maxV)}" stroke="var(--border)" stroke-dasharray="3 4" opacity="0.6" />
          <text x="${padL - 5}" y="${yOf(maxV) + 4}" text-anchor="end" font-size="8.5" fill="var(--text-muted)" class="mono">${maxV}%</text>
          <text x="${padL - 5}" y="${yOf(minV) + 3}" text-anchor="end" font-size="8.5" fill="var(--text-muted)" class="mono">${minV}%</text>
          ${lines}${xTicks}
        </svg>
      </div>`;
  }

  function renderAllocBars(alloc) {
    if (!alloc) return `<div style="font-size:12px;color:var(--text-muted)">Cash allocation unavailable.</div>`;
    const rows = [
      ["Operating CF", alloc.ocf, "#34d399"],
      ["CapEx / Buildout", alloc.capex, "#38bdf8"],
      ["Acquisitions", alloc.acquisitions, "#a78bfa"],
      ["Buybacks", alloc.buybacks, "#2dd4bf"],
      ["Dividends", alloc.dividends, "#fbbf24"],
      ["Debt Issued", alloc.debt_issued, "#f87171"],
      ["Debt Repaid", alloc.debt_repaid, "#60a5fa"],
    ].filter(([, v]) => v && v > 0);
    if (!rows.length) return `<div style="font-size:12px;color:var(--text-muted)">No itemized cash-flow lines reported.</div>`;
    const maxV = Math.max(...rows.map(([, v]) => v), 1);
    return `<div class="alloc-list">${rows.map(([lbl, v, col], i) => `
      <div class="alloc-row">
        <span>${esc(lbl)}</span>
        <div class="alloc-bar"><span class="fill-anim" style="width:${Math.round((v / maxV) * 100)}%;background:${col};--d:${i * 55}ms"></span></div>
        <span class="mono" style="text-align:right">${fmtMoney(v)}</span>
      </div>`).join("")}</div>`;
  }

  function renderDetailHtml(p) {
    const years = p.years || [], r = p.ratios || {}, n = p.notes || {}, e = p.earnings || {}, c = p.cagr || {}, fv = p.fair_value || {};
    const peer = p.peer_comparison || {}, liqS = p.liquidity?.stock || {}, liqO = p.liquidity?.options || {};
    const stockLabel = `${esc(p.ticker)} · ${esc(p.name)}`;
    const showLiq = (liqS.source && liqS.source !== "Unavailable") || (liqO.source && liqO.source !== "Unavailable");

    const fvUpBadge = (fv.upside_pct !== null && fv.upside_pct !== undefined)
      ? `<span class="badge ${fv.upside_pct >= 15 ? "badge-pos" : fv.upside_pct <= -15 ? "badge-neg" : "badge-warn"}">${fv.upside_pct >= 0 ? "+" : ""}${fv.upside_pct}%</span>`
      : "";

    // Position of current price relative to Fair Value gauge (0% = super cheap, 50% = fair, 100% = very expensive)
    const gaugePct = (fv.upside_pct !== null && fv.upside_pct !== undefined)
      ? Math.max(4, Math.min(96, 50 - fv.upside_pct * 0.6))
      : 50;

    const detailHeader = `
      <div class="detail-header">
        <div class="detail-header-left">
          <span class="ticker-pill mono">${esc(p.ticker)}</span>
          <div>
            <div class="detail-company">${esc(p.name)}</div>
            <div class="detail-sub">${esc(p.industry_group || p.sector)}${p.sub_industry ? ` · ${esc(p.sub_industry)}` : ""} · ${esc(p.reporting_period || "")}</div>
          </div>
        </div>
        <div class="rings-group">
          ${scoreRingSvg(getQualityScore(p), "Quality", getQualityScore(p) >= 70 ? "var(--positive)" : "var(--warning)")}
          ${scoreRingSvg(getValScore(p), "Valuation", (getValScore(p) ?? 0) >= 65 ? "var(--positive)" : ((getValScore(p) ?? 0) >= 45 ? "var(--warning)" : "var(--danger)"))}
        </div>
      </div>`;

    const charts = `<div class="charts-row">
      ${buildBarSvg(years, "revenue", "#38bdf8", "Revenue", c.revenue_pct)}
      ${buildBarSvg(years, "net_income", "#34d399", "Net Income", c.net_income_pct)}
      ${buildBarSvg(years, "eps", "#a78bfa", "Diluted EPS", c.eps_pct)}
      ${buildBarSvg(years, "fcf", "#2dd4bf", "Free Cash Flow", c.fcf_pct)}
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
    const filingLinks = (p.filings || []).map((f) => {
      const u = safeUrl(f.url);
      return u ? `<a class="pill-link" href="${u}" target="_blank" rel="noopener noreferrer">${esc(f.form)} (${esc(f.filing_date)}) ↗</a>` : "";
    }).join("");

    const allNews = Array.isArray(p.recent_news) ? p.recent_news : [];
    const posUrlNorm = safeUrl(n.positive_news_url);
    const newsItemsHtml = [];
    if (n.positive_news_headline) {
      const tag = posUrlNorm ? `a href="${posUrlNorm}" target="_blank" rel="noopener noreferrer"` : "div";
      const end = posUrlNorm ? "a" : "div";
      newsItemsHtml.push(`<${tag} class="news-card featured"><div class="news-meta"><span class="badge badge-pos">Top Catalyst</span><span>${esc(p.ticker)}</span>${posUrlNorm ? "<span>Read ↗</span>" : ""}</div><div class="news-headline">${esc(n.positive_news_headline)}</div></${end}>`);
    }
    allNews.forEach((item) => {
      const u = safeUrl(item.url);
      if (!u || (posUrlNorm && u === posUrlNorm)) return;
      newsItemsHtml.push(`<a class="news-card" href="${u}" target="_blank" rel="noopener noreferrer"><div class="news-meta">${item.source ? `<span class="badge badge-muted">${esc(item.source)}</span>` : ""}${item.date ? `<span class="mono">${esc(item.date)}</span>` : ""}<span>↗</span></div><div class="news-headline">${esc(item.headline)}</div>${item.summary ? `<div class="news-summary">${esc(item.summary.slice(0, 165))}${item.summary.length > 165 ? "..." : ""}</div>` : ""}</a>`);
    });
    const newsFeedHtml = newsItemsHtml.length
      ? `<div class="news-feed">${newsItemsHtml.slice(0, 6).join("")}</div>`
      : `<div style="font-size:12px;color:var(--text-muted)">No recent news headlines found for ${esc(p.ticker)}.</div>`;

    const liqCard = showLiq ? `
      <div class="sub-card">
        <h3><span>Stock &amp; Options Liquidity</span><span class="card-ticker-tag mono">${esc(p.ticker)}</span></h3>
        <div class="ratios-grid" style="grid-template-columns:repeat(2,1fr);margin-bottom:0">
          <div class="ratio-box"><div class="r-label">20D Avg $ Volume</div><div class="r-val mono">${fmtMoney(liqS.avg_daily_dollar_volume_usd)}</div><div class="r-peer">${esc(liqS.source || "")}</div></div>
          <div class="ratio-box"><div class="r-label">Options Tier</div><div class="r-val">${esc(liqO.liquidity_tier || "—")}</div><div class="r-peer">${liqO.avg_iv_pct ? `IV ${liqO.avg_iv_pct}% · Spread ${liqO.avg_bid_ask_spread_pct ?? "—"}%` : ""}</div></div>
        </div>
      </div>` : "";

    const earnTxt = e && e.date
      ? `Latest Quarter (${esc(e.date)}): EPS ${e.eps_actual ?? "—"} vs est ${e.eps_estimate ?? "—"} (${e.eps_beat ? "BEAT" : e.eps_beat === false ? "MISS" : "N/A"})${e.quarters_checked ? ` · ${e.beats_last_4q}/${e.quarters_checked} beats last 4Q` : ""}`
      : "Quarterly earnings unavailable.";

    return `${detailHeader}<div class="detail-grid">
      <div>
        <div class="sub-card">
          <h3><span>5-Year Financial History</span><span class="card-ticker-tag mono">${stockLabel}</span></h3>
          ${charts}
          ${buildMarginLineSvg(years, p.ticker)}
          <div class="table-scroll"><table class="mini-table">
            <thead><tr><th>FY</th><th>Sales</th><th>Gross Mgn</th><th>Op Mgn</th><th>Net Mgn</th><th>EPS</th><th>FCF</th><th>Debt</th><th>Cash</th></tr></thead>
            <tbody>${yrRows}</tbody>
          </table></div>
          <div class="link-row">${filingLinks}</div>
          <div style="margin-top:8px;font-size:11px;color:var(--text-muted)">Sources: ${(p.data_sources || ["SEC EDGAR"]).filter((s) => !String(s).includes("Unavailable")).map(esc).join(" · ")}</div>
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
          <div style="display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;">
            <span class="mono" style="font-size:28px;font-weight:800;color:var(--accent)">${fmtPrice(fv.fair_value_usd)}</span>
            <span style="font-size:12.5px;color:var(--text-muted)">vs price <strong class="mono">${fmtPrice(fv.current_price_usd)}</strong></span>
            ${fvUpBadge}
          </div>
          ${fv.upside_pct !== null && fv.upside_pct !== undefined ? `
            <div class="fv-gauge">
              <div class="fv-track"><div class="fv-marker" style="left:${gaugePct.toFixed(1)}%" title="Current price position vs Fair Value"></div></div>
              <div class="fv-labels"><span>Undervalued</span><span>Fair Value</span><span>Expensive</span></div>
            </div>` : ""}
          <div style="font-size:11.5px;color:var(--text-muted)">Method: ${esc(fv.method || "N/A")}${fvAssump ? ` · ${esc(fvAssump)}` : ""}</div>
        </div>

        <div class="sub-card">
          <h3><span>Valuation &amp; Health Ratios (vs Sector Median)</span><span class="card-ticker-tag mono">${esc(p.ticker)}</span></h3>
          <div class="ratios-grid">${ratioBoxes}</div>
        </div>

        ${liqCard}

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
    const showOptCol = hasAnyLiveLiquidity(state.report);
    const cols = [["", ""], ["ticker", "Stock"], ["quality", "Quality"], ["valuation", "Valuation"], ["fv", "Fair Value"], ["mcap", "Mkt Cap"], ["roic", "ROIC / ROE"], ["pe", "P/E"], ["ev", "EV/EBITDA"]];
    if (showOptCol) cols.push(["opt", "Options"]);
    const colSpan = cols.length;
    const thead = cols.map(([k, l]) => k ? `<th data-sort="${k}">${l}${state.sortKey === k ? (state.sortDir === "asc" ? " ▲" : " ▼") : ""}</th>` : `<th></th>`).join("");
    const rows = list.map((p) => {
      const open = allowExpand && state.expanded.has(p.ticker);
      const r = p.ratios || {};
      const qCol = getQualityScore(p) >= 70 ? "var(--positive)" : (getQualityScore(p) >= 50 ? "var(--warning)" : "var(--danger)");
      const vScore = getValScore(p);
      const vCol = vScore >= 65 ? "var(--positive)" : (vScore >= 45 ? "var(--warning)" : "var(--danger)");
      const optCell = showOptCol ? `<td><span class="badge ${p.liquidity?.options?.liquidity_tier === "Active" ? "badge-pos" : "badge-muted"}">${esc(p.liquidity?.options?.liquidity_tier || "—")}</span></td>` : "";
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
          ${optCell}
        </tr>
        ${open ? `<tr class="detail-row"><td colspan="${colSpan}">${renderDetailHtml(p)}</td></tr>` : ""}`;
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

  function renderBtBars(label, qVal, rVal, suf = "%") {
    const maxV = Math.max(qVal || 0, rVal || 0, 1);
    return `
      <div class="bt-metric">
        <h4>${esc(label)}</h4>
        <div class="alloc-list">
          <div class="h-bar-row" style="grid-template-columns:68px 1fr 48px">
            <span>Qualified</span>
            <div class="h-bar-track"><span class="h-bar-fill fill-anim" style="width:${Math.max(4, Math.round(((qVal || 0) / maxV) * 100))}%;background:var(--positive)"></span></div>
            <span class="mono" style="color:var(--positive)">${qVal ?? "—"}${suf}</span>
          </div>
          <div class="h-bar-row" style="grid-template-columns:68px 1fr 48px">
            <span>Rejected</span>
            <div class="h-bar-track"><span class="h-bar-fill fill-anim" style="width:${Math.max(4, Math.round(((rVal || 0) / maxV) * 100))}%;background:var(--danger)"></span></div>
            <span class="mono">${rVal ?? "—"}${suf}</span>
          </div>
        </div>
      </div>`;
  }

  function renderIndustriesAndBacktest(rep) {
    const bt = state.backtest;
    if (bt) {
      const q = bt.qualified_group || {}, rj = bt.rejected_group || {};
      $("backtestContainer").innerHTML = `
        <div class="rule-card">
          <h3>Out-of-Sample 2-Year Fundamental Backtest (SEC EDGAR) <span class="badge badge-pos">No Look-Ahead</span></h3>
          <p>${esc(bt.method)} (${q.count} qualified vs ${rj.count} rejected)</p>
          <div class="bt-bars">
            ${renderBtBars("Stayed Profitable (2Y)", q.remained_profitable_pct, rj.remained_profitable_pct, "%")}
            ${renderBtBars("Median 2Y Rev Growth", q.median_2y_rev_growth_pct, rj.median_2y_rev_growth_pct, "%")}
            ${renderBtBars("Median 2Y EPS Growth", q.median_2y_eps_growth_pct, rj.median_2y_eps_growth_pct, "%")}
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

    // Always strip optional Massive notices even on older history archives
    const notices = (rep.mode?.notices || []).filter((x) => !String(x).toUpperCase().includes("MASSIVE"));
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

    renderScatterPlot(picks);
    renderFunnelChart(rep.funnel || {});
    renderSectorChart(picks);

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
