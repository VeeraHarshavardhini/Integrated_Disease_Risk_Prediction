/**
 * Early Warnings and Alerts page controller.
 * Pick a location -> see every disease for that location with its alert status.
 */
(async function initAlertsPage() {
  const shell = await initAuthenticatedShell("alerts");
  if (!shell) return;

  const $ = (id) => document.getElementById(id);
  const locSelect = $("alertLocation");
  const banner = $("alertsBanner");
  const modal = $("alertModal");
  const list = $("alertsList");

  const GROUPS = [
    { name: "Mosquito-borne", items: ["Dengue", "Malaria", "Chikungunya"] },
    { name: "Water-borne", items: ["Cholera", "Acute Diarrheal Diseases"] },
    { name: "Respiratory", items: ["Influenza", "Respiratory Infections", "COVID-19", "RSV", "HMPV", "Asthma/COPD risk"] },
    { name: "Other", items: ["Nipah", "Mpox", "Heat-related illness"] },
  ];
  const KNOWN = GROUPS.flatMap((g) => g.items);
  const RANK = { Low: 1, Medium: 2, High: 3 };

  let alerts = [];
  let selected = null; // selected disease name or null for all

  function setBanner(msg, type = "info") {
    if (!msg) {
      banner.className = "status-banner";
      banner.textContent = "";
      return;
    }
    banner.className = `status-banner visible ${type}`;
    banner.textContent = msg;
  }

  const sevKey = (s) => (["low", "medium", "high"].includes(String(s).toLowerCase()) ? String(s).toLowerCase() : "medium");
  const SEV_ICONS = {
    high: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#D9534F" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M12 8v5M12 16h.01"/></svg>`,
    medium: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#E2A12B" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/></svg>`,
    low: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#2E9D75" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/></svg>`,
  };

  function locName() {
    const opt = locSelect.options[locSelect.selectedIndex];
    return opt ? opt.textContent.split(",")[0].trim() : "this location";
  }

  function populateLocations(locations, activeId) {
    populateGroupedLocationSelect(locSelect, locations, activeId);
  }
  populateLocations(shell.locations, shell.selectedLocationId);

  /* ---------- load ---------- */
  async function loadAlerts() {
    const locId = parseInt(locSelect.value, 10);
    if (!locId) {
      alerts = [];
      render();
      return;
    }
    try {
      alerts = await apiRequest(`/api/alerts?location_id=${locId}&limit=500`);
      setBanner("");
    } catch (err) {
      alerts = [];
      setBanner(err.message, "error");
    }
    render();
  }

  function byDisease(name) {
    const n = name.toLowerCase();
    return alerts.filter((a) => String(a.disease_or_factor).toLowerCase() === n);
  }

  /* ---------- render ---------- */
  function render() {
    renderCounts();
    renderDiseaseGrid();
    renderList();
  }

  function renderCounts() {
    const c = { High: 0, Medium: 0, Low: 0 };
    alerts.forEach((a) => { if (c[a.severity] !== undefined) c[a.severity] += 1; });
    $("alertCounts").innerHTML = alerts.length
      ? `<span class="al-count total">${alerts.length} alerts</span>
         <span class="al-count high">${c.High} High</span>
         <span class="al-count medium">${c.Medium} Medium</span>
         <span class="al-count low">${c.Low} Low</span>`
      : `<span class="al-count total">No alerts yet</span>`;
  }

  function diseaseCard(name) {
    const items = byDisease(name);
    const top = items.reduce((m, a) => (RANK[a.severity] > (RANK[m] || 0) ? a.severity : m), "");
    const k = items.length ? sevKey(top) : "none";
    const unread = items.filter((a) => !a.is_read).length;
    const latest = items[0];
    return `
      <button type="button" class="dz ${k} ${selected === name ? "selected" : ""}" data-disease="${escapeHtml(name)}">
        <div class="dz-top">
          <b>${escapeHtml(name)}</b>
          ${items.length ? `<span class="badge ${riskBadgeClass(top)}">${escapeHtml(top)}</span>` : `<span class="badge badge-neutral">No alert</span>`}
        </div>
        <div class="dz-mid">
          ${items.length
            ? `${items.length} alert${items.length > 1 ? "s" : ""}${unread ? `<span class="dz-new">${unread} new</span>` : ""}`
            : "No warnings for this location"}
        </div>
        <div class="dz-foot">
          <span>${latest ? escapeHtml(formatDateTime(latest.created_at)) : "&nbsp;"}</span>
          <a href="/prediction.html?disease=${encodeURIComponent(name)}" onclick="event.stopPropagation()">Check risk →</a>
        </div>
      </button>`;
  }

  function renderDiseaseGrid() {
    $("dzTitle").textContent = `Diseases in ${locName()}`;
    const extras = [...new Set(alerts.map((a) => a.disease_or_factor))].filter(
      (d) => !KNOWN.some((k) => k.toLowerCase() === String(d).toLowerCase())
    );
    const groups = extras.length ? [...GROUPS, { name: "Other factors", items: extras }] : GROUPS;

    $("diseaseGrid").innerHTML = groups
      .map(
        (g) => `
        <div class="dz-group">
          <h3>${escapeHtml(g.name)}</h3>
          <div class="dz-grid">${g.items.map(diseaseCard).join("")}</div>
        </div>`
      )
      .join("");

    $("diseaseGrid").querySelectorAll(".dz").forEach((btn) => {
      btn.addEventListener("click", () => {
        const d = btn.dataset.disease;
        selected = selected === d ? null : d;
        renderDiseaseGrid();
        renderList();
        if (selected) $("listTitle").scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
  }

  function renderList() {
    const shown = selected ? byDisease(selected) : alerts;
    $("listTitle").textContent = selected ? `${selected} alerts — ${locName()}` : `All alerts — ${locName()}`;

    if (!shown.length) {
      list.innerHTML = `<div class="empty-state">${
        selected
          ? `No ${escapeHtml(selected)} alerts for this location yet. Run a prediction to check the current risk.`
          : "No early warning alerts for this location yet. Run a disease prediction to evaluate risk conditions."
      }</div>`;
      return;
    }

    list.innerHTML = shown
      .map((a) => {
        const k = sevKey(a.severity);
        return `
          <div class="al-item ${k} ${a.is_read ? "" : "unread"}">
            <div class="al-ico">${SEV_ICONS[k]}</div>
            <div class="al-body">
              <div class="al-title">${escapeHtml(a.title)}${a.is_read ? "" : ` <span class="badge badge-neutral">New</span>`}</div>
              <div class="al-meta">
                <span class="al-chip">${escapeHtml(a.disease_or_factor)}</span>
                <span>${escapeHtml(formatDateTime(a.created_at))}</span>
                <span>#${a.id}</span>
              </div>
            </div>
            <div class="al-side">
              <span class="badge ${riskBadgeClass(a.severity)}">${escapeHtml(a.severity)}</span>
              <button class="pill-btn view-alert-btn" data-id="${a.id}" type="button">View Details</button>
              <button class="pill-btn del-alert-btn" data-id="${a.id}" type="button" style="color:#D9534F;">Delete</button>
            </div>
          </div>`;
      })
      .join("");

    list.querySelectorAll(".view-alert-btn").forEach((btn) =>
      btn.addEventListener("click", () => openAlertModal(Number(btn.dataset.id)))
    );
    list.querySelectorAll(".del-alert-btn").forEach((btn) =>
      btn.addEventListener("click", () => deleteAlert(Number(btn.dataset.id)))
    );
  }

  /* ---------- details + delete ---------- */
  async function openAlertModal(alertId) {
    try {
      const alert = await apiRequest(`/api/alerts/${alertId}`);
      if (!alert.is_read) {
        await apiRequest(`/api/alerts/${alertId}/read`, { method: "PATCH" });
      }
      $("modalAlertTitle").textContent = alert.title;
      $("modalAlertBody").innerHTML = `
        <div class="al-m-top">
          <span class="badge ${riskBadgeClass(alert.severity)}">${escapeHtml(alert.severity)} Severity</span>
          <span class="al-chip">${escapeHtml(alert.disease_or_factor)}</span>
          <span style="color:#64748B;font-size:.8rem;">Alert #${alert.id} • ${escapeHtml(formatDateTime(alert.created_at))}</span>
        </div>
        <div class="al-m-box"><h4>Location</h4><p>${escapeHtml(alert.location_name)}</p></div>
        <div class="al-m-box"><h4>Reason for Alert</h4><p>${escapeHtml(alert.reason)}</p></div>
        <div class="al-m-box green">
          <h4 style="color:var(--brand-dark);">Preventive Recommendations</h4>
          <ul class="al-rec">
            ${(alert.recommendations || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("")}
          </ul>
        </div>
      `;
      modal.classList.add("open");
      await loadAlerts();
    } catch (err) {
      setBanner(err.message, "error");
    }
  }

  async function deleteAlert(alertId) {
    try {
      await apiRequest(`/api/alerts/${alertId}`, { method: "DELETE" });
      setBanner(`Alert #${alertId} deleted.`, "success");
      await loadAlerts();
    } catch (err) {
      setBanner(err.message, "error");
    }
  }

  $("closeAlertModal").addEventListener("click", () => modal.classList.remove("open"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.remove("open");
  });

  /* ---------- location changes ---------- */
  locSelect.addEventListener("change", () => {
    const newId = parseInt(locSelect.value, 10);
    AuthStorage.setSelectedLocationId(newId);
    const globalSel = $("globalLocationSelect");
    if (globalSel) globalSel.value = String(newId);
    selected = null;
    loadAlerts();
  });

  window.addEventListener("app:location-changed", async (e) => {
    const locs = await apiRequest("/api/locations");
    populateLocations(locs, e.detail.locationId);
    selected = null;
    loadAlerts();
  });

  await loadAlerts();
})();
