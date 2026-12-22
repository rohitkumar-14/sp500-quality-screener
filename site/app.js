(() => {
  const state = {
    report: null,
    sortKey: "score",
    sortDir: "desc",
    expanded: new Set(),
  };

  const $ = (id) => document.getElementById(id);

  function esc(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function fmtMoney(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    const n = Number(val);
    const abs = Math.abs(n);
    const sign = n < 0 ? "-" : "";
    if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(2)}T`;
    if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(1)}B`;
    if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(0)}M`;
    return `${sign}$${abs.toFixed(0)}`;
  }

  function fmtNum(val, suffix = "", digits = 2) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    return `${Number(val).toFixed(digits)}${suffix}`;
  }

  function fmtEps(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    return `$${Number(val).toFixed(2)}`;
  }

  function safeUrl(url) {
    if (!url) return "";
    try {
      const u = new URL(url);
      return u.protocol === "https:" || u.protocol === "http:" ? u.href : "";
    } catch {
      return "";
    }
  }

  function buildBarSvg(years, field, color, label) {
    const vals = years.map((y) => (y[field] === null || y[field] === undefined ? 0 : Number(y[field])));
    const maxAbs = Math.max(...vals.map((v) => Math.abs(v)), 1e-6);
    const w = 140;
    const h = 46;
    const barW = Math.floor((w - 16) / Math.max(vals.length, 1)) - 4;

    const bars = vals
      .map((v, i) => {
        const bh = Math.max(3, Math.round((Math.abs(v) / maxAbs) * (h - 10)));
        const x = 8 + i * (barW + 4);
        const y = h - bh - 2;
        const fill = v < 0 ? "var(--danger)" : color;
        return `<rect x="${x}" y="${y}" width="${barW}" height="${bh}" rx="2" fill="${fill}" opacity="${0.55 + (i / Math.max(vals.length - 1, 1)) * 0.45}"><title>FY${years[i].fy}: ${field === "eps" ? fmtEps(years[i][field]) : fmtMoney(years[i][field])}</title></rect>`;
      })
      .join("");

    const lastVal = years[years.length - 1]?.[field];
    const displayLast = field === "eps" ? fmtEps(lastVal) : fmtMoney(lastVal);
    return `
      <div class="mini-chart">
        <div class="mini-chart-title">
          <span>${esc(label)}</span>
          <strong class="mono">${esc(displayLast)}</strong>
        </div>
        <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" aria-label="${esc(label)} 5-year chart">
          ${bars}
        </svg>
      </div>`;
  }

  function renderBanner(report) {
    const stack = $("modeBanner");
    const notices = report.mode?.notices || [];
    if (!notices.length) {
      stack.hidden = true;
      stack.innerHTML = "";
      return;
    }
    stack.hidden = false;
    stack.innerHTML = notices.map((n) => `<div class="banner">${esc(n)}</div>`).join("");
  }

  function renderKpis(report) {
    const f = report.funnel || {};
    $("kpiPassed").textContent = `${f.final_count ?? 0}`;
    $("kpiPassedMeta").textContent =
      (f.final_count ?? 0) === 0
        ? "Zero passed — no padding applied"
        : `Out of ${f.screened_universe ?? 0} screened · max ${report.rules_snapshot?.max_picks ?? 12}`;
    $("kpiUniverse").textContent = `${f.screened_universe ?? 0}`;
    $("kpiUniverseMeta").textContent = `Raw S&P 500: ${f.sp500_total ?? 0}`;
    $("kpiStage1").textContent = `${f.stage1_passed ?? 0}`;
    $("kpiStage2").textContent = `${f.stage2_passed ?? 0}`;
    $("tabCountPicks").textContent = `${(report.picks || []).length}`;
    $("tabCountDropped").textContent = `${(report.dropped_near_misses || []).length}`;
    $("lastUpdatedText").textContent = `Run date: ${report.run_date || "—"} · AI: ${report.mode?.ai_provider || "—"}`;
  }

  function getSortValue(p, key) {
    const r = p.ratios || {};
    const c = p.cagr || {};
    switch (key) {
      case "ticker": return p.ticker || "";
      case "market_cap": return p.market_cap_usd ?? -1;
      case "rev_cagr": return c.revenue_pct ?? -999;
      case "eps_cagr": return c.eps_pct ?? -999;
      case "roic": return r.roic_pct ?? -999;
      case "margin": return r.operating_margin_pct ?? -999;
      case "pe": return r.pe ?? 9999;
      case "ic": return r.interest_coverage ?? -1;
      default: return p.score ?? 0;
    }
  }

  function guidanceBadge(status) {
    const s = String(status || "unknown").toLowerCase();
    if (s === "raised") return `<span class="badge badge-pos">Guidance Raised</span>`;
    if (s === "maintained") return `<span class="badge badge-muted">Maintained</span>`;
    if (s === "cut") return `<span class="badge badge-neg">Guidance Cut</span>`;
    return `<span class="badge badge-muted">Guidance N/A</span>`;
  }

  function renderDetailHtml(p) {
    const years = p.years || [];
    const r = p.ratios || {};
    const n = p.notes || {};
    const e = p.earnings || {};
    const c = p.cagr || {};

    const chartsHtml = `
      <div class="charts-row">
        ${buildBarSvg(years, "revenue", "#38bdf8", "Revenue")}
        ${buildBarSvg(years, "net_income", "#34d399", "Net Income")}
        ${buildBarSvg(years, "eps", "#a78bfa", "Diluted EPS")}
        ${buildBarSvg(years, "fcf", "#2dd4bf", "Free Cash Flow")}
      </div>`;

    const yrRows = years
      .map(
        (y) => `<tr>
          <td class="mono"><strong>FY${y.fy}</strong></td>
          <td class="mono">${fmtMoney(y.revenue)}</td>
          <td class="mono">${fmtMoney(y.net_income)}</td>
          <td class="mono">${fmtEps(y.eps)}</td>
          <td class="mono">${fmtMoney(y.fcf)}</td>
          <td class="mono">${fmtNum(y.operating_margin_pct, "%", 1)}</td>
          <td class="mono">${fmtMoney(y.total_debt)}</td>
        </tr>`
      )
      .join("");

    const ratioItems = [
      ["P/E", r.pe !== null && r.pe !== undefined ? fmtNum(r.pe, "x", 1) : "—"],
      ["P/S", r.ps !== null && r.ps !== undefined ? fmtNum(r.ps, "x", 1) : "—"],
      ["P/B", r.pb !== null && r.pb !== undefined ? fmtNum(r.pb, "x", 1) : "—"],
      ["PEG", r.peg !== null && r.peg !== undefined ? fmtNum(r.peg, "", 2) : "—"],
      ["Debt / Equity", r.debt_to_equity !== null && r.debt_to_equity !== undefined ? fmtNum(r.debt_to_equity, "x", 2) : "—"],
      ["Int. Coverage", r.interest_coverage !== null && r.interest_coverage !== undefined ? (r.interest_coverage >= 999 ? "No Debt" : fmtNum(r.interest_coverage, "x", 1)) : "—"],
      ["ROIC", fmtNum(r.roic_pct, "%", 1)],
      ["ROE", fmtNum(r.roe_pct, "%", 1)],
      ["Op. Margin", fmtNum(r.operating_margin_pct, "%", 1)],
      ["OCF / NI", fmtNum(r.ocf_to_net_income, "x", 2)],
      ["FCF / NI", fmtNum(r.fcf_to_net_income, "x", 2)],
      ["Share Dil./yr", fmtNum(c.share_dilution_pct, "%", 2)],
    ]
      .map(([lbl, val]) => `<div class="ratio-box"><div class="r-label">${esc(lbl)}</div><div class="r-val mono">${esc(val)}</div></div>`)
      .join("");

    const newsUrl = safeUrl(n.positive_news_url);
    const filingLinks = (p.filings || [])
      .map((f) => {
        const u = safeUrl(f.url);
        return u ? `<a class="pill-link" href="${u}" target="_blank" rel="noopener noreferrer">${esc(f.form)} (${esc(f.filing_date)}) ↗</a>` : "";
      })
      .join("");

    const earningsText = e && e.date
      ? `Reported ${esc(e.date)} · EPS ${e.eps_actual ?? "—"} vs est ${e.eps_estimate ?? "—"} (${e.eps_beat ? "BEAT" : e.eps_beat === false ? "MISS" : "N/A"})`
      : "Live earnings data requires FINNHUB_API_KEY.";

    return `
      <div class="detail-grid">
        <div class="sub-card">
          <h3>5-Year Financial History (SEC EDGAR)</h3>
          ${chartsHtml}
          <div class="table-scroll">
            <table class="mini-table">
              <thead><tr><th>Year</th><th>Sales</th><th>Net Inc.</th><th>EPS</th><th>FCF</th><th>Op Mgn</th><th>Total Debt</th></tr></thead>
              <tbody>${yrRows}</tbody>
            </table>
          </div>
          <div class="link-row">
            ${newsUrl ? `<a class="pill-link" href="${newsUrl}" target="_blank" rel="noopener noreferrer">Positive News / Source ↗</a>` : ""}
            ${filingLinks}
          </div>
        </div>
        <div class="sub-card">
          <h3>Key Ratios &amp; Analysis Notes</h3>
          <div class="ratios-grid">${ratioItems}</div>
          <div class="note-list">
            <div class="note-item"><strong>Profit / EPS Dip Note</strong>${esc(n.profit_dip_reason || "No dip noted.")}</div>
            <div class="note-item"><strong>Debt Trend Reason</strong>${esc(n.debt_increase_reason || "Debt flat or declining.")}</div>
            <div class="note-item"><strong>Recent Earnings</strong>${earningsText}</div>
            ${n.positive_news_headline ? `<div class="note-item"><strong>Positive Catalyst</strong>${esc(n.positive_news_headline)}</div>` : ""}
            <div class="note-item risk"><strong>Main Risk (1-Line)</strong>${esc(n.main_risk || "—")}</div>
          </div>
        </div>
      </div>`;
  }

  function renderPicks() {
    const container = $("picksContainer");
    const report = state.report;
    if (!report) return;

    const query = ($("pickSearch").value || "").trim().toLowerCase();
    let picks = (report.picks || []).filter((p) => {
      if (!query) return true;
      return `${p.ticker} ${p.name} ${p.sector} ${p.sub_industry}`.toLowerCase().includes(query);
    });

    picks.sort((a, b) => {
      const av = getSortValue(a, state.sortKey);
      const bv = getSortValue(b, state.sortKey);
      if (typeof av === "string") return state.sortDir === "asc" ? av.localeCompare(bv) : bv.localeCompare(av);
      return state.sortDir === "asc" ? av - bv : bv - av;
    });

    if (!picks.length) {
      container.innerHTML = `
        <div class="empty-state">
          <h3>${(report.picks || []).length === 0 ? "0 Stocks Passed Strict Rules This Week" : "No Matching Stocks"}</h3>
          <p>${(report.picks || []).length === 0 ? "Weak or average companies are never added to pad the list. Check the Dropped Near-Misses tab to see why candidates failed." : "Try clearing the search filter."}</p>
        </div>`;
      return;
    }

    const cols = [
      ["", ""],
      ["ticker", "Stock"],
      ["market_cap", "Mkt Cap"],
      ["rev_cagr", "5Y Rev CAGR"],
      ["eps_cagr", "5Y EPS CAGR"],
      ["roic", "ROIC / ROE"],
      ["margin", "Op. Margin"],
      ["ic", "Int. Cov"],
      ["pe", "P/E"],
      ["status", "Status"],
    ];

    const thead = cols
      .map(([k, lbl]) => {
        if (!k) return `<th></th>`;
        const arrow = state.sortKey === k ? (state.sortDir === "asc" ? " ▲" : " ▼") : "";
        return `<th data-sort="${k}">${lbl}${arrow}</th>`;
      })
      .join("");

    const rows = picks
      .map((p) => {
        const isOpen = state.expanded.has(p.ticker);
        const r = p.ratios || {};
        const c = p.cagr || {};
        const mcapNote = p.market_cap_source === "sec-public-float-estimate" ? ` title="SEC public float estimate (add Finnhub key for live market cap)"` : "";
        return `
          <tr class="pick-row" data-ticker="${esc(p.ticker)}">
            <td><button class="expand-btn" type="button" aria-label="Expand ${esc(p.ticker)}">${isOpen ? "−" : "+"}</button></td>
            <td class="stock-cell">
              <div class="ticker">${esc(p.ticker)}</div>
              <div class="name">${esc(p.name)} · ${esc(p.sector)}</div>
            </td>
            <td class="mono"${mcapNote}>${fmtMoney(p.market_cap_usd)}${p.market_cap_source === "sec-public-float-estimate" ? "*" : ""}</td>
            <td class="mono"><span class="badge badge-pos">+${fmtNum(c.revenue_pct, "%", 1)}</span></td>
            <td class="mono"><span class="badge badge-pos">+${fmtNum(c.eps_pct, "%", 1)}</span></td>
            <td class="mono">${fmtNum(r.roic_pct, "%", 1)} / ${fmtNum(r.roe_pct, "%", 1)}</td>
            <td class="mono">${fmtNum(r.operating_margin_pct, "%", 1)}</td>
            <td class="mono">${r.interest_coverage >= 999 ? "∞" : fmtNum(r.interest_coverage, "x", 1)}</td>
            <td class="mono">${r.pe !== null && r.pe !== undefined ? fmtNum(r.pe, "x", 1) : "—"}</td>
            <td>${guidanceBadge(p.notes?.guidance_status)}</td>
          </tr>
          ${isOpen ? `<tr class="detail-row"><td colspan="10">${renderDetailHtml(p)}</td></tr>` : ""}`;
      })
      .join("");

    container.innerHTML = `<div class="table-scroll"><table class="data-table"><thead><tr>${thead}</tr></thead><tbody>${rows}</tbody></table></div>`;

    container.querySelectorAll("th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.sort;
        if (key === "status") return;
        if (state.sortKey === key) {
          state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        } else {
          state.sortKey = key;
          state.sortDir = key === "ticker" || key === "pe" ? "asc" : "desc";
        }
        renderPicks();
      });
    });

    container.querySelectorAll("tr.pick-row").forEach((tr) => {
      tr.addEventListener("click", () => {
        const t = tr.dataset.ticker;
        if (state.expanded.has(t)) state.expanded.delete(t);
        else state.expanded.add(t);
        renderPicks();
      });
    });
  }

  function renderDropped() {
    const container = $("droppedContainer");
    const report = state.report;
    if (!report) return;

    const query = ($("droppedSearch").value || "").trim().toLowerCase();
    const list = (report.dropped_near_misses || []).filter((d) => {
      if (!query) return true;
      return `${d.ticker} ${d.name} ${d.stage} ${(d.reasons || []).join(" ")}`.toLowerCase().includes(query);
    });

    if (!list.length) {
      container.innerHTML = `<div class="empty-state"><h3>No dropped near-misses recorded</h3><p>This list populates automatically after running the screener.</p></div>`;
      return;
    }

    const rows = list
      .map(
        (d) => `<tr>
          <td class="stock-cell"><div class="ticker">${esc(d.ticker)}</div><div class="name">${esc(d.name)} · ${esc(d.sector)}</div></td>
          <td><span class="badge badge-warn">${esc(d.stage)}</span></td>
          <td>${(d.reasons || []).map((r) => `<div>• ${esc(r)}</div>`).join("")}</td>
        </tr>`
      )
      .join("");

    container.innerHTML = `<div class="table-scroll"><table class="data-table"><thead><tr><th>Stock</th><th>Failed Stage</th><th>Exact Reason(s)</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function renderRules() {
    const rs = state.report?.rules_snapshot || {};
    const cards = [
      {
        title: "1. Universe & Size",
        items: [
          "Must be an active S&P 500 constituent",
          `Market Cap ≥ $${rs.min_market_cap_b ?? 10}B`,
          `Excluded sectors: ${(rs.exclude_sectors || []).length ? rs.exclude_sectors.join(", ") : "None"}`,
          `Max picks: ${rs.max_picks ?? 12} (zero padding if fewer pass)`,
        ],
      },
      {
        title: "2. 5-Year Growth & Balance Sheet",
        items: [
          `${rs.years_required ?? 5} years consecutive Revenue growth`,
          "Net Income & EPS growing (1 minor dip allowed only if CapEx/reinvestment caused it)",
          "Total Assets > Total Liabilities",
          `Interest Coverage ≥ ${rs.min_interest_coverage ?? 5}x`,
          "Any debt increase > 2% YoY requires asset/factory/data center expansion reason",
        ],
      },
      {
        title: "3. Cash Flow, Returns & News Gate",
        items: [
          `OCF / Net Income ≥ ${rs.min_ocf_to_net_income ?? 0.85}x · FCF / Net Income ≥ ${rs.min_fcf_to_net_income ?? 0.7}x`,
          `ROE ≥ ${rs.min_roe_pct ?? 15}% ${rs.roe_roic_mode === "both" ? "AND" : "OR"} ROIC ≥ ${rs.min_roic_pct ?? 12}%`,
          `Share dilution ≤ ${rs.max_share_dilution_cagr_pct ?? 2}% / year`,
          `Earnings beat within last ${rs.earnings_lookback_days ?? 30} days + positive news`,
          "Hard drop on guidance cut or major negative news",
        ],
      },
    ];

    $("rulesContainer").innerHTML = cards
      .map((c) => `<div class="rule-card"><h3>${esc(c.title)}</h3><ul>${c.items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>`)
      .join("");
  }

  async function loadReport(path) {
    try {
      const resp = await fetch(path, { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.report = await resp.json();
      state.expanded.clear();
      // Auto-expand first pick for quick overview when list is small
      if ((state.report.picks || []).length > 0) {
        state.expanded.add(state.report.picks[0].ticker);
      }
      renderBanner(state.report);
      renderKpis(state.report);
      renderPicks();
      renderDropped();
      renderRules();
    } catch {
      $("picksContainer").innerHTML = `
        <div class="empty-state">
          <h3>No report generated yet</h3>
          <p>Run <code>python -m screener.run</code> (or trigger the GitHub Actions workflow) to populate <code>site/data/latest.json</code>.</p>
        </div>`;
    }
  }

  async function loadArchiveIndex() {
    const select = $("weekSelect");
    try {
      const resp = await fetch("data/index.json", { cache: "no-store" });
      if (!resp.ok) throw new Error("no index");
      const data = await resp.json();
      const reports = data.reports || [];
      if (!reports.length) throw new Error("empty");
      select.innerHTML = reports
        .map((r, idx) => `<option value="${esc(r.file)}">${esc(r.date)} (${r.final_count} passed)${idx === 0 ? " · Latest" : ""}</option>`)
        .join("");
      select.addEventListener("change", () => loadReport(select.value));
      await loadReport(reports[0].file);
    } catch {
      select.innerHTML = `<option value="data/latest.json">Latest</option>`;
      await loadReport("data/latest.json");
    }
  }

  function setupTabs() {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.tab;
        document.querySelectorAll(".tab-btn").forEach((b) => {
          const active = b.dataset.tab === target;
          b.classList.toggle("active", active);
          b.setAttribute("aria-selected", String(active));
        });
        document.querySelectorAll(".tab-panel").forEach((panel) => {
          const active = panel.id === `tab-${target}`;
          panel.classList.toggle("active", active);
          panel.hidden = !active;
        });
      });
    });
  }

  function setupTheme() {
    const saved = localStorage.getItem("theme") || "dark";
    document.documentElement.setAttribute("data-theme", saved);
    $("themeIcon").textContent = saved === "dark" ? "☀" : "☾";
    $("themeToggle").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("theme", next);
      $("themeIcon").textContent = next === "dark" ? "☀" : "☾";
    });
  }

  setupTheme();
  setupTabs();
  $("pickSearch").addEventListener("input", renderPicks);
  $("droppedSearch").addEventListener("input", renderDropped);
  loadArchiveIndex();
})();
