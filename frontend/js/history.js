/**
 * Prediction History page controller.
 * Matches history.html: KPI cards, charts, filters + quick chips, bulk select,
 * compare, delete confirm, pagination, detail modal and re-run.
 */
(async function initHistoryPage() {
  const shell = await initAuthenticatedShell("history");
  if (!shell) return;

  const $ = (id) => document.getElementById(id);
  const PAGE_SIZE = 15;
  const RISK_RANK = { Low: 1, Medium: 2, High: 3 };
  const PERIOD_LABEL = { current: "Today", "24h_forecast": "Next 24h", "7d_outlook": "Next 7 Days" };
  const PERIOD_CLASS = { current: "p-current", "24h_forecast": "p-24h", "7d_outlook": "p-7d" };

  const locFilter = $("histLocation");
  const banner = $("histBanner");

  let records = []; // rows returned by the API for the server-side filters
  let view = []; // records after client filters (period) + sort
  let page = 1;
  let selected = new Set();
  let pendingConfirm = null;
  let detailRecord = null;
  let donutChart = null;
  let barChart = null;

  /* ------------------------------ helpers ------------------------------ */
  function setBanner(msg, type = "info") {
    if (!msg) {
      banner.className = "status-banner";
      banner.textContent = "";
      return;
    }
    banner.className = `status-banner visible ${type}`;
    banner.textContent = msg;
  }

  function css(name, fallback) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
  }

  function num(v) {
    return v === null || v === undefined || v === "" || Number.isNaN(Number(v)) ? null : Number(v);
  }

  function envOf(p) {
    const w = (p.input_summary && p.input_summary.weather) || {};
    const aq = (p.input_summary && p.input_summary.air_quality) || {};
    return {
      temp: num(w.temperature_mean),
      hum: num(w.relative_humidity),
      rain: num(w.precipitation),
      aqi: num(aq.us_aqi),
    };
  }

  function fillLocationFilter(locations, selectedId) {
    locFilter.innerHTML =
      `<option value="">All Locations</option>` +
      locations.map((l) => `<option value="${l.id}">${escapeHtml(l.display_name)}</option>`).join("");
    if (selectedId && locations.some((l) => l.id === selectedId)) {
      locFilter.value = String(selectedId);
    }
  }

  // Start on the location the user just searched / selected, so History matches what they ran.
  fillLocationFilter(shell.locations, shell.selectedLocationId);

  /* --------------------------- quick filter chips --------------------------- */
  function syncChips() {
    const risk = $("histRisk").value;
    const period = $("histPeriod").value;
    let active = null;
    if (!risk && !period) active = "all";
    else if (risk === "High" && !period) active = "high";
    else if (period === "current" && !risk) active = "current";
    else if (period === "7d_outlook" && !risk) active = "7d_outlook";
    document.querySelectorAll(".hist-chip").forEach((chip) => {
      chip.classList.toggle("active", chip.dataset.quick === active);
    });
  }

  document.querySelectorAll(".hist-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const q = chip.dataset.quick;
      $("histRisk").value = q === "high" ? "High" : "";
      $("histPeriod").value = q === "current" || q === "7d_outlook" ? q : "";
      syncChips();
      loadHistory();
    });
  });

  /* ------------------------------ data loading ------------------------------ */
  async function loadHistory() {
    const params = new URLSearchParams();
    const search = $("histSearch").value.trim();
    const disease = $("histDisease").value;
    const loc = locFilter.value;
    const risk = $("histRisk").value;
    const from = $("histDateFrom").value;
    const to = $("histDateTo").value;

    if (search) params.set("search", search);
    if (disease) params.set("disease", disease);
    if (loc) params.set("location_id", loc);
    if (risk) params.set("risk_level", risk);
    if (from) params.set("date_from", from);
    if (to) params.set("date_to", to);
    params.set("limit", "500");

    $("historyTableBody").innerHTML =
      `<tr><td colspan="8"><div class="empty-state">Loading prediction history...</div></td></tr>`;
    try {
      records = await apiRequest(`/api/history?${params.toString()}`);
      page = 1;
      applyView();
    } catch (err) {
      records = [];
      view = [];
      applyView();
      setBanner(err.message, "error");
    }
  }

  function applyView() {
    const period = $("histPeriod").value;
    const sort = $("histSort").value;

    view = records.filter((p) => !period || p.prediction_period === period);

    const byDate = (a, b) => new Date(b.created_at) - new Date(a.created_at) || b.id - a.id;
    view.sort((a, b) => {
      switch (sort) {
        case "oldest":
          return -byDate(a, b);
        case "risk_desc":
          return (RISK_RANK[b.risk_level] || 0) - (RISK_RANK[a.risk_level] || 0) || byDate(a, b);
        case "risk_asc":
          return (RISK_RANK[a.risk_level] || 0) - (RISK_RANK[b.risk_level] || 0) || byDate(a, b);
        case "disease_asc":
          return String(a.disease_name).localeCompare(String(b.disease_name)) || byDate(a, b);
        case "location_asc":
          return String(a.location_name).localeCompare(String(b.location_name)) || byDate(a, b);
        default:
          return byDate(a, b);
      }
    });

    const visibleIds = new Set(view.map((p) => p.id));
    selected = new Set([...selected].filter((id) => visibleIds.has(id)));

    renderMeta();
    renderKpis();
    renderCharts();
    renderTable();
    syncChips();
  }

  /* -------------------------------- rendering -------------------------------- */
  function renderMeta() {
    const n = view.length;
    const place = locFilter.value
      ? (locFilter.options[locFilter.selectedIndex]?.text || "").split(",")[0]
      : "All locations";
    $("histResultMeta").textContent = `${n} record${n === 1 ? "" : "s"} • ${place}`;
    $("clearFilteredBtn").style.display = n > 0 ? "" : "none";
  }

  function renderKpis() {
    const total = view.length;
    const today = view.filter((p) => p.prediction_period === "current").length;
    const high = view.filter((p) => p.risk_level === "High");

    $("kpiTotal").textContent = total;
    $("kpiTotalSub").textContent = `${today} today • ${total - today} forecast`;
    $("kpiHigh").textContent = high.length;
    $("kpiHighSub").textContent = `${total ? Math.round((high.length / total) * 100) : 0}% of filtered records`;

    // Most flagged disease = most frequent High (fallback: Medium) risk disease
    let pool = high;
    let label = "high-risk";
    if (!pool.length) {
      pool = view.filter((p) => p.risk_level === "Medium");
      label = "medium-risk";
    }
    if (pool.length) {
      const counts = {};
      pool.forEach((p) => {
        counts[p.disease_name] = (counts[p.disease_name] || 0) + 1;
      });
      const [name, c] = Object.entries(counts).sort((a, b) => b[1] - a[1])[0];
      $("kpiTopDisease").textContent = name;
      $("kpiTopDiseaseSub").textContent = `${c} ${label} check${c === 1 ? "" : "s"}`;
    } else {
      $("kpiTopDisease").textContent = "--";
      $("kpiTopDiseaseSub").textContent = total ? "No elevated risk flags" : "No records yet";
    }

    const ml = view.filter((p) => num(p.confidence_score) !== null);
    if (ml.length) {
      const avg = ml.reduce((s, p) => s + Number(p.confidence_score), 0) / ml.length;
      $("kpiAvgConf").textContent = `${(avg * 100).toFixed(1)}%`;
    } else {
      $("kpiAvgConf").textContent = "--";
    }
    $("kpiAvgConfSub").textContent = `${ml.length} ML • ${total - ml.length} Advisory`;
  }

  function renderCharts() {
    const counts = { Low: 0, Medium: 0, High: 0 };
    view.forEach((p) => {
      if (counts[p.risk_level] !== undefined) counts[p.risk_level] += 1;
    });
    $("donutCenterTotal").textContent = view.length;
    $("legLow").textContent = counts.Low;
    $("legMed").textContent = counts.Medium;
    $("legHigh").textContent = counts.High;

    if (typeof Chart === "undefined") return; // CDN blocked / offline

    const colors = {
      Low: css("--low", "#2FA67F"),
      Medium: css("--med", "#F0A93B"),
      High: css("--high", "#D9534F"),
    };

    const donutData = [counts.Low, counts.Medium, counts.High];
    if (!donutChart) {
      donutChart = new Chart($("riskDonutChart"), {
        type: "doughnut",
        data: {
          labels: ["Low", "Medium", "High"],
          datasets: [
            { data: donutData, backgroundColor: [colors.Low, colors.Medium, colors.High], borderWidth: 0 },
          ],
        },
        options: { responsive: true, maintainAspectRatio: false, cutout: "68%", plugins: { legend: { display: false } } },
      });
    } else {
      donutChart.data.datasets[0].data = donutData;
      donutChart.update();
    }

    const byDisease = {};
    view.forEach((p) => {
      if (!byDisease[p.disease_name]) byDisease[p.disease_name] = { Low: 0, Medium: 0, High: 0, total: 0 };
      const d = byDisease[p.disease_name];
      if (d[p.risk_level] !== undefined) d[p.risk_level] += 1;
      d.total += 1;
    });
    const top = Object.entries(byDisease).sort((a, b) => b[1].total - a[1].total).slice(0, 6);
    const labels = top.map(([name]) => name);
    const series = ["Low", "Medium", "High"].map((risk) => ({
      label: risk,
      data: top.map(([, d]) => d[risk]),
      backgroundColor: colors[risk],
      borderRadius: 3,
    }));

    if (!barChart) {
      barChart = new Chart($("diseaseBarChart"), {
        type: "bar",
        data: { labels, datasets: series },
        options: {
          indexAxis: "y",
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            x: { stacked: true, beginAtZero: true, ticks: { precision: 0 } },
            y: { stacked: true },
          },
          plugins: { legend: { position: "bottom", labels: { boxWidth: 10, usePointStyle: true } } },
        },
      });
    } else {
      barChart.data.labels = labels;
      barChart.data.datasets.forEach((ds, i) => {
        ds.data = series[i].data;
      });
      barChart.update();
    }
  }

  function envChips(p) {
    const e = envOf(p);
    const chips = [];
    if (e.temp !== null) chips.push(`Temp ${formatTemp(e.temp)}`);
    if (e.hum !== null) chips.push(`RH ${Math.round(e.hum)}%`);
    if (e.rain !== null) chips.push(`Rain ${e.rain} mm`);
    if (e.aqi !== null) chips.push(`AQI ${Math.round(e.aqi)}`);
    if (!chips.length) return `<span class="hist-loc-sub">Environmental inputs</span>`;
    return `<div class="hist-env-chips">${chips.map((c) => `<span class="hist-env-chip">${escapeHtml(c)}</span>`).join("")}</div>`;
  }

  function renderTable() {
    const tbody = $("historyTableBody");
    const pager = $("histPagination");

    if (!view.length) {
      tbody.innerHTML = `<tr><td colspan="8"><div class="empty-state">No prediction history for this selection yet. Run a prediction, or choose "All Locations" in the filter.</div></td></tr>`;
      pager.style.display = "none";
      $("selectAllRows").checked = false;
      $("selectAllRows").indeterminate = false;
      updateBulkBar();
      return;
    }

    const totalPages = Math.max(1, Math.ceil(view.length / PAGE_SIZE));
    if (page > totalPages) page = totalPages;
    const start = (page - 1) * PAGE_SIZE;
    const rows = view.slice(start, start + PAGE_SIZE);

    tbody.innerHTML = rows
      .map((p) => {
        const parts = String(p.location_name || "").split(",").map((s) => s.trim());
        const shortName = parts[0] || "--";
        const subName = parts.slice(1, 3).join(", ");
        const conf = num(p.confidence_score);
        const confPct = conf === null ? null : Math.round(conf * 100);
        const isML = conf !== null;
        const risk = String(p.risk_level || "");
        return `
          <tr class="${selected.has(p.id) ? "hist-row-selected" : ""}">
            <td><input type="checkbox" class="row-check" data-id="${p.id}" ${selected.has(p.id) ? "checked" : ""} aria-label="Select record ${p.id}" /></td>
            <td>${escapeHtml(formatDateTime(p.created_at))}</td>
            <td>
              <div class="hist-loc-cell" title="${escapeHtml(p.location_name)}">${escapeHtml(shortName)}</div>
              <div class="hist-loc-sub">${escapeHtml(subName)}</div>
            </td>
            <td>
              <div class="hist-disease-wrap">
                <strong>${escapeHtml(p.disease_name)}</strong>
                <span class="hist-model-tag ${isML ? "is-ml" : ""}">${isML ? "ML model" : "Advisory rules"}</span>
              </div>
            </td>
            <td><span class="hist-period-pill ${PERIOD_CLASS[p.prediction_period] || ""}">${escapeHtml(PERIOD_LABEL[p.prediction_period] || p.prediction_period)}</span></td>
            <td>
              <div class="hist-conf-wrap">
                <span class="badge ${riskBadgeClass(risk)}">${escapeHtml(risk)}</span>
                ${
                  isML
                    ? `<div class="hist-conf-bar"><div class="hist-conf-fill risk-${risk.toLowerCase()}" style="width:${confPct}%"></div></div>
                       <span class="hist-conf-text">${confPct}% confidence</span>`
                    : `<span class="hist-conf-text">Rule-based</span>`
                }
              </div>
            </td>
            <td>${envChips(p)}</td>
            <td>
              <div class="hist-row-actions">
                <button class="pill-btn" data-action="view" data-id="${p.id}" type="button">View</button>
                <button class="pill-btn btn-rerun" data-action="rerun" data-id="${p.id}" type="button">Re-run</button>
                <button class="pill-btn btn-danger-soft" data-action="delete" data-id="${p.id}" type="button">Delete</button>
              </div>
            </td>
          </tr>`;
      })
      .join("");

    pager.style.display = "flex";
    $("histPageInfo").textContent = `Showing ${start + 1}–${start + rows.length} of ${view.length}`;
    $("histPageNum").textContent = `Page ${page} / ${totalPages}`;
    $("prevPageBtn").disabled = page <= 1;
    $("nextPageBtn").disabled = page >= totalPages;

    const allChecked = rows.every((p) => selected.has(p.id));
    const anyChecked = rows.some((p) => selected.has(p.id));
    $("selectAllRows").checked = allChecked;
    $("selectAllRows").indeterminate = anyChecked && !allChecked;
    updateBulkBar();
  }

  function updateBulkBar() {
    const n = selected.size;
    $("histBulkBar").classList.toggle("visible", n > 0);
    $("histSelectedCount").textContent = `${n} selected`;
    const cmp = $("compareSelectedBtn");
    cmp.disabled = n !== 2;
    cmp.textContent = n === 2 ? "Compare Selected" : "Compare (Select 2)";
  }

  /* ------------------------------ table events ------------------------------ */
  $("historyTableBody").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    const action = btn.dataset.action;
    if (action === "view") openDetailModal(id);
    if (action === "rerun") rerun(records.find((r) => r.id === id), btn);
    if (action === "delete") {
      askConfirm("Delete record", `Delete prediction record #${id}? This cannot be undone.`, "Delete", () => deleteMany([id]));
    }
  });

  $("historyTableBody").addEventListener("change", (e) => {
    const box = e.target.closest(".row-check");
    if (!box) return;
    const id = Number(box.dataset.id);
    if (box.checked) selected.add(id);
    else selected.delete(id);
    box.closest("tr").classList.toggle("hist-row-selected", box.checked);
    renderTable();
  });

  $("selectAllRows").addEventListener("change", (e) => {
    const start = (page - 1) * PAGE_SIZE;
    view.slice(start, start + PAGE_SIZE).forEach((p) => {
      if (e.target.checked) selected.add(p.id);
      else selected.delete(p.id);
    });
    renderTable();
  });

  $("clearSelectionBtn").addEventListener("click", () => {
    selected.clear();
    renderTable();
  });

  $("deleteSelectedBtn").addEventListener("click", () => {
    const ids = [...selected];
    if (!ids.length) return;
    askConfirm("Delete selected", `Delete ${ids.length} selected record${ids.length === 1 ? "" : "s"}? This cannot be undone.`, "Delete", () => deleteMany(ids));
  });

  $("clearFilteredBtn").addEventListener("click", () => {
    const ids = view.map((p) => p.id);
    if (!ids.length) return;
    askConfirm("Clear filtered records", `Delete all ${ids.length} record${ids.length === 1 ? "" : "s"} currently shown by the filters? This cannot be undone.`, "Delete all", () => deleteMany(ids));
  });

  $("prevPageBtn").addEventListener("click", () => {
    if (page > 1) {
      page -= 1;
      renderTable();
    }
  });
  $("nextPageBtn").addEventListener("click", () => {
    if (page < Math.ceil(view.length / PAGE_SIZE)) {
      page += 1;
      renderTable();
    }
  });

  /* --------------------------------- delete --------------------------------- */
  function askConfirm(title, message, okLabel, onOk) {
    $("confirmTitle").textContent = title;
    $("confirmMessage").textContent = message;
    $("confirmOkBtn").textContent = okLabel;
    pendingConfirm = onOk;
    $("confirmModal").classList.add("open");
  }

  $("confirmOkBtn").addEventListener("click", async () => {
    const fn = pendingConfirm;
    pendingConfirm = null;
    $("confirmModal").classList.remove("open");
    if (fn) await fn();
  });
  $("confirmCancelBtn").addEventListener("click", () => {
    pendingConfirm = null;
    $("confirmModal").classList.remove("open");
  });

  async function deleteMany(ids) {
    let ok = 0;
    let fail = 0;
    for (const id of ids) {
      try {
        await apiRequest(`/api/history/${id}`, { method: "DELETE" });
        selected.delete(id);
        ok += 1;
      } catch {
        fail += 1;
      }
    }
    setBanner(
      fail ? `${ok} deleted, ${fail} failed.` : `${ok} record${ok === 1 ? "" : "s"} deleted.`,
      fail ? "error" : "success"
    );
    $("histModal").classList.remove("open");
    await loadHistory();
  }

  /* --------------------------------- re-run --------------------------------- */
  async function rerun(p, btn) {
    if (!p) return;
    const modalBtn = $("modalRerunBtn");
    const original = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Running...";
    }
    modalBtn.disabled = true;
    setBanner(`Re-running ${p.disease_name} for ${String(p.location_name).split(",")[0]} with live data...`, "info");
    try {
      await apiRequest("/api/predictions/run", {
        method: "POST",
        body: JSON.stringify({
          location_id: p.location_id,
          disease_name: p.disease_name,
          prediction_period: p.prediction_period,
        }),
      });
      $("histModal").classList.remove("open");
      setBanner("Live check completed and saved to history.", "success");
      await loadHistory();
    } catch (err) {
      setBanner(err.message, "error");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = original;
      }
      modalBtn.disabled = false;
    }
  }

  /* ------------------------------ detail modal ------------------------------ */
  async function openDetailModal(id) {
    try {
      const p = await apiRequest(`/api/history/${id}`);
      detailRecord = p;
      const e = envOf(p);
      const conf = num(p.confidence_score);

      $("modalHistTitle").textContent = `${p.disease_name} — ${String(p.location_name).split(",")[0]}`;
      $("modalHistSubtitle").textContent =
        `${p.location_name} • ${PERIOD_LABEL[p.prediction_period] || p.prediction_period} • ${formatDateTime(p.created_at)}`;

      const tile = (label, value) =>
        `<div class="hist-metric-tile"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`;

      $("modalHistBody").innerHTML = `
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
          <span class="badge ${riskBadgeClass(p.risk_level)}">${escapeHtml(p.risk_level)} Risk</span>
          <span class="badge badge-neutral">${escapeHtml(p.model_used)}</span>
        </div>
        <div class="hist-detail-metrics">
          ${tile("Confidence", conf === null ? "Rule-based" : `${(conf * 100).toFixed(1)}%`)}
          ${tile("Avg Temp", e.temp === null ? "--" : formatTemp(e.temp))}
          ${tile("Humidity", e.hum === null ? "--" : `${Math.round(e.hum)}%`)}
          ${tile("Rain", e.rain === null ? "--" : `${e.rain} mm`)}
          ${tile("AQI", e.aqi === null ? "--" : String(Math.round(e.aqi)))}
          ${tile("Period", PERIOD_LABEL[p.prediction_period] || p.prediction_period)}
          ${tile("Epidemiology data", p.epidemiological_available ? "Available" : "Not available")}
          ${tile("Record ID", `#${p.id}`)}
        </div>
        <div><strong>Explanation:</strong><p style="margin-top:4px;">${escapeHtml(p.explanation)}</p></div>
        <div>
          <strong>Contributing Factors:</strong>
          <div class="hist-factor-list">
            ${(p.contributing_factors || [])
              .map(
                (f) => `<div class="hist-factor-row">
                  <span><strong>${escapeHtml(f.feature)}</strong> <em style="color:#64748B;">${escapeHtml(f.impact)}</em></span>
                  <strong>${escapeHtml(f.value)}</strong>
                </div>`
              )
              .join("")}
          </div>
        </div>
        <div>
          <strong>Recommendations:</strong>
          <ul style="padding-left:18px;margin-top:4px;">
            ${(p.recommendations || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("")}
          </ul>
        </div>
        <div class="status-banner visible info" style="margin-bottom:0;">${escapeHtml(p.data_limitations)}</div>
      `;
      $("histModal").classList.add("open");
    } catch (err) {
      setBanner(err.message, "error");
    }
  }

  $("modalPrintBtn").addEventListener("click", () => window.print());
  $("modalRerunBtn").addEventListener("click", () => rerun(detailRecord, null));

  /* ------------------------------ compare modal ------------------------------ */
  $("compareSelectedBtn").addEventListener("click", () => {
    const [a, b] = [...selected].map((id) => records.find((r) => r.id === id)).filter(Boolean);
    if (!a || !b) return;
    const ea = envOf(a);
    const eb = envOf(b);

    const diff = (x, y, unit = "", digits = 1, higherIsWorse = false) => {
      if (x === null || y === null) return `<span class="compare-diff">--</span>`;
      const d = y - x;
      if (Math.abs(d) < 1e-9) return `<span class="compare-diff">No change</span>`;
      const cls = higherIsWorse ? (d > 0 ? "worse" : "better") : "";
      return `<span class="compare-diff ${cls}">${d > 0 ? "+" : ""}${d.toFixed(digits)}${unit}</span>`;
    };
    const val = (v, fmt) => (v === null ? "--" : fmt(v));
    const ca = num(a.confidence_score);
    const cb = num(b.confidence_score);
    const rankDiff =
      a.risk_level === b.risk_level
        ? `<span class="compare-diff">No change</span>`
        : `<span class="compare-diff ${RISK_RANK[b.risk_level] > RISK_RANK[a.risk_level] ? "worse" : "better"}">${escapeHtml(a.risk_level)} → ${escapeHtml(b.risk_level)}</span>`;

    const row = (label, va, vb, change = "") =>
      `<tr><th scope="row">${escapeHtml(label)}</th><td>${va}</td><td>${vb}</td><td>${change}</td></tr>`;

    $("compareModalBody").innerHTML = `
      <table class="compare-table">
        <thead><tr><th>Metric</th><th>Record A (#${a.id})</th><th>Record B (#${b.id})</th><th>Change</th></tr></thead>
        <tbody>
          ${row("Disease", escapeHtml(a.disease_name), escapeHtml(b.disease_name))}
          ${row("Location", escapeHtml(String(a.location_name).split(",")[0]), escapeHtml(String(b.location_name).split(",")[0]))}
          ${row("Period", escapeHtml(PERIOD_LABEL[a.prediction_period] || a.prediction_period), escapeHtml(PERIOD_LABEL[b.prediction_period] || b.prediction_period))}
          ${row("Checked", escapeHtml(formatDateTime(a.created_at)), escapeHtml(formatDateTime(b.created_at)))}
          ${row("Risk level", `<span class="badge ${riskBadgeClass(a.risk_level)}">${escapeHtml(a.risk_level)}</span>`, `<span class="badge ${riskBadgeClass(b.risk_level)}">${escapeHtml(b.risk_level)}</span>`, rankDiff)}
          ${row("Confidence", val(ca, (v) => `${(v * 100).toFixed(1)}%`), val(cb, (v) => `${(v * 100).toFixed(1)}%`), ca !== null && cb !== null ? diff(ca * 100, cb * 100, " pts") : "")}
          ${row("Avg temperature", val(ea.temp, formatTemp), val(eb.temp, formatTemp), diff(ea.temp, eb.temp, "°"))}
          ${row("Humidity", val(ea.hum, (v) => `${Math.round(v)}%`), val(eb.hum, (v) => `${Math.round(v)}%`), diff(ea.hum, eb.hum, "%", 0))}
          ${row("Rainfall", val(ea.rain, (v) => `${v} mm`), val(eb.rain, (v) => `${v} mm`), diff(ea.rain, eb.rain, " mm"))}
          ${row("AQI", val(ea.aqi, (v) => String(Math.round(v))), val(eb.aqi, (v) => String(Math.round(v))), diff(ea.aqi, eb.aqi, "", 0, true))}
        </tbody>
      </table>`;
    $("compareModal").classList.add("open");
  });

  /* ------------------------------ modal closing ------------------------------ */
  [["histModal", "closeHistModal"], ["compareModal", "closeCompareModal"]].forEach(([modalId, closeId]) => {
    const m = $(modalId);
    $(closeId).addEventListener("click", () => m.classList.remove("open"));
    m.addEventListener("click", (e) => {
      if (e.target === m) m.classList.remove("open");
    });
  });
  $("confirmModal").addEventListener("click", (e) => {
    if (e.target === $("confirmModal")) {
      pendingConfirm = null;
      $("confirmModal").classList.remove("open");
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      ["histModal", "compareModal", "confirmModal"].forEach((id) => $(id).classList.remove("open"));
      pendingConfirm = null;
    }
  });

  /* ------------------------------ filter controls ------------------------------ */
  $("applyHistBtn").addEventListener("click", loadHistory);
  $("histSearch").addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadHistory();
  });
  // Period + sort are handled in the browser, so they apply instantly
  $("histPeriod").addEventListener("change", () => {
    page = 1;
    applyView();
  });
  $("histSort").addEventListener("change", () => {
    page = 1;
    applyView();
  });

  $("resetHistBtn").addEventListener("click", () => {
    $("histSearch").value = "";
    $("histDisease").value = "";
    locFilter.value = ""; // All Locations
    $("histRisk").value = "";
    $("histPeriod").value = "";
    $("histDateFrom").value = "";
    $("histDateTo").value = "";
    $("histSort").value = "newest";
    selected.clear();
    loadHistory();
  });

  // Searching / switching location in the header updates History too.
  window.addEventListener("app:location-changed", async (e) => {
    try {
      const locs = await apiRequest("/api/locations");
      fillLocationFilter(locs, e.detail?.locationId);
      selected.clear();
      await loadHistory();
    } catch (err) {
      setBanner(err.message, "error");
    }
  });

  await loadHistory();
})();
