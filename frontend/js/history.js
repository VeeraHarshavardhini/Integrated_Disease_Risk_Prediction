/**
 * Prediction History page controller.
 */
(async function initHistoryPage() {
  const shell = await initAuthenticatedShell("history");
  if (!shell) return;

  const locFilter = document.getElementById("histLocation");
  locFilter.innerHTML = `<option value="">All Locations</option>` +
    shell.locations.map((l) => `<option value="${l.id}">${escapeHtml(l.display_name)}</option>`).join("");

  const banner = document.getElementById("histBanner");
  const modal = document.getElementById("histModal");

  function setBanner(msg, type = "info") {
    if (!msg) {
      banner.className = "status-banner";
      banner.textContent = "";
      return;
    }
    banner.className = `status-banner visible ${type}`;
    banner.textContent = msg;
  }

  function summarizeInputs(inputSummary) {
    const w = inputSummary?.weather || {};
    const aq = inputSummary?.air_quality || {};
    const parts = [];
    if (w.temperature_mean !== null && w.temperature_mean !== undefined) parts.push(`Temp ${formatTemp(w.temperature_mean)}`);
    if (w.relative_humidity !== null && w.relative_humidity !== undefined) parts.push(`RH ${w.relative_humidity}%`);
    if (w.precipitation !== null && w.precipitation !== undefined) parts.push(`Rain ${w.precipitation}mm`);
    if (aq.us_aqi !== null && aq.us_aqi !== undefined) parts.push(`AQI ${aq.us_aqi}`);
    return parts.join(" • ") || "Environmental inputs";
  }

  async function loadHistory() {
    const params = new URLSearchParams();
    const search = document.getElementById("histSearch").value.trim();
    const disease = document.getElementById("histDisease").value;
    const loc = locFilter.value;
    const risk = document.getElementById("histRisk").value;
    const dt = document.getElementById("histDate").value;

    if (search) params.set("search", search);
    if (disease) params.set("disease", disease);
    if (loc) params.set("location_id", loc);
    if (risk) params.set("risk_level", risk);
    if (dt) params.set("date_from", dt);

    const tbody = document.getElementById("historyTableBody");
    try {
      const records = await apiRequest(`/api/history?${params.toString()}`);
      if (!records.length) {
        tbody.innerHTML = `<tr><td colspan="6"><div class="empty-state">No prediction history records found yet. Run a prediction to record results in SQLite.</div></td></tr>`;
        return;
      }

      tbody.innerHTML = records
        .map(
          (p) => `
            <tr>
              <td>${escapeHtml(formatDateTime(p.created_at))}</td>
              <td>${escapeHtml(p.location_name)}</td>
              <td><strong>${escapeHtml(p.disease_name)}</strong></td>
              <td><span class="badge ${riskBadgeClass(p.risk_level)}">${escapeHtml(p.risk_level)}</span></td>
              <td style="font-size:0.82rem;color:#64748B;">${escapeHtml(summarizeInputs(p.input_summary))}</td>
              <td style="display:flex;gap:6px;flex-wrap:wrap;">
                <button class="pill-btn view-hist-btn" data-id="${p.id}" type="button">View Details</button>
                <button class="pill-btn del-hist-btn" data-id="${p.id}" type="button" style="color:#D9534F;">Delete</button>
              </td>
            </tr>`
        )
        .join("");

      tbody.querySelectorAll(".view-hist-btn").forEach((btn) => {
        btn.addEventListener("click", () => openDetailModal(Number(btn.dataset.id)));
      });
      tbody.querySelectorAll(".del-hist-btn").forEach((btn) => {
        btn.addEventListener("click", () => deleteRecord(Number(btn.dataset.id)));
      });
    } catch (err) {
      setBanner(err.message, "error");
    }
  }

  async function openDetailModal(id) {
    try {
      const p = await apiRequest(`/api/history/${id}`);
      document.getElementById("modalHistTitle").textContent = `${p.disease_name} — ${p.location_name}`;
      document.getElementById("modalHistBody").innerHTML = `
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
          <span class="badge ${riskBadgeClass(p.risk_level)}">${escapeHtml(p.risk_level)} Risk</span>
          <span class="badge badge-neutral">${escapeHtml(p.model_used)}</span>
          <span style="color:#64748B;">${escapeHtml(formatDateTime(p.created_at))}</span>
        </div>
        <div><strong>Explanation:</strong><p style="margin-top:4px;">${escapeHtml(p.explanation)}</p></div>
        <div>
          <strong>Contributing Factors:</strong>
          <ul style="padding-left:18px;margin-top:4px;">
            ${(p.contributing_factors || []).map((f) => `<li><strong>${escapeHtml(f.feature)}:</strong> ${escapeHtml(f.value)} (${escapeHtml(f.impact)})</li>`).join("")}
          </ul>
        </div>
        <div>
          <strong>Recommendations:</strong>
          <ul style="padding-left:18px;margin-top:4px;">
            ${(p.recommendations || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("")}
          </ul>
        </div>
        <div class="status-banner visible info" style="margin-bottom:0;">
          ${escapeHtml(p.data_limitations)}
        </div>
      `;
      modal.classList.add("open");
    } catch (err) {
      setBanner(err.message, "error");
    }
  }

  async function deleteRecord(id) {
    try {
      await apiRequest(`/api/history/${id}`, { method: "DELETE" });
      setBanner(`Prediction record #${id} deleted.`, "success");
      await loadHistory();
    } catch (err) {
      setBanner(err.message, "error");
    }
  }

  document.getElementById("closeHistModal").addEventListener("click", () => modal.classList.remove("open"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.remove("open");
  });

  document.getElementById("applyHistBtn").addEventListener("click", loadHistory);
  document.getElementById("resetHistBtn").addEventListener("click", () => {
    document.getElementById("histSearch").value = "";
    document.getElementById("histDisease").value = "";
    locFilter.value = "";
    document.getElementById("histRisk").value = "";
    document.getElementById("histDate").value = "";
    loadHistory();
  });

  await loadHistory();
})();
