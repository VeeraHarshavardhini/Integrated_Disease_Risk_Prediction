/**
 * Early Warnings and Alerts page controller.
 */
(async function initAlertsPage() {
  const shell = await initAuthenticatedShell("alerts");
  if (!shell) return;

  const locFilter = document.getElementById("filterAlertLocation");
  locFilter.innerHTML = `<option value="">All Locations</option>` +
    shell.locations.map((l) => `<option value="${l.id}">${escapeHtml(l.display_name)}</option>`).join("");

  const banner = document.getElementById("alertsBanner");
  const modal = document.getElementById("alertModal");

  function setBanner(msg, type = "info") {
    if (!msg) {
      banner.className = "status-banner";
      banner.textContent = "";
      return;
    }
    banner.className = `status-banner visible ${type}`;
    banner.textContent = msg;
  }

  async function loadAlerts() {
    const params = new URLSearchParams();
    const sev = document.getElementById("filterSeverity").value;
    const dis = document.getElementById("filterDisease").value;
    const loc = locFilter.value;
    const dt = document.getElementById("filterAlertDate").value;

    if (sev) params.set("severity", sev);
    if (dis) params.set("disease", dis);
    if (loc) params.set("location_id", loc);
    if (dt) params.set("date_from", dt);

    const tbody = document.getElementById("alertsTableBody");
    try {
      const alerts = await apiRequest(`/api/alerts?${params.toString()}`);
      if (!alerts.length) {
        tbody.innerHTML = `<tr><td colspan="7"><div class="empty-state">No early warning alerts match your filters. Run a disease prediction to evaluate risk conditions.</div></td></tr>`;
        return;
      }

      tbody.innerHTML = alerts
        .map(
          (a) => `
            <tr>
              <td>#${a.id}</td>
              <td><strong>${escapeHtml(a.title)}</strong>${a.is_read ? "" : ` <span class="badge badge-neutral">New</span>`}</td>
              <td>${escapeHtml(a.disease_or_factor)}</td>
              <td>${escapeHtml(a.location_name)}</td>
              <td><span class="badge ${riskBadgeClass(a.severity)}">${escapeHtml(a.severity)}</span></td>
              <td>${escapeHtml(formatDateTime(a.created_at))}</td>
              <td style="display:flex;gap:6px;flex-wrap:wrap;">
                <button class="pill-btn view-alert-btn" data-id="${a.id}" type="button">View Details</button>
                <button class="pill-btn del-alert-btn" data-id="${a.id}" type="button" style="color:#D9534F;">Delete</button>
              </td>
            </tr>`
        )
        .join("");

      tbody.querySelectorAll(".view-alert-btn").forEach((btn) => {
        btn.addEventListener("click", () => openAlertModal(Number(btn.dataset.id)));
      });
      tbody.querySelectorAll(".del-alert-btn").forEach((btn) => {
        btn.addEventListener("click", () => deleteAlert(Number(btn.dataset.id)));
      });
    } catch (err) {
      setBanner(err.message, "error");
    }
  }

  async function openAlertModal(alertId) {
    try {
      const alert = await apiRequest(`/api/alerts/${alertId}`);
      if (!alert.is_read) {
        await apiRequest(`/api/alerts/${alertId}/read`, { method: "PATCH" });
      }
      document.getElementById("modalAlertTitle").textContent = alert.title;
      document.getElementById("modalAlertBody").innerHTML = `
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
          <span class="badge ${riskBadgeClass(alert.severity)}">${escapeHtml(alert.severity)} Severity</span>
          <span class="badge badge-neutral">${escapeHtml(alert.disease_or_factor)}</span>
          <span style="color:#64748B;">Alert #${alert.id} • ${escapeHtml(formatDateTime(alert.created_at))}</span>
        </div>
        <div><strong>Location:</strong> ${escapeHtml(alert.location_name)}</div>
        <div><strong>Reason for Alert:</strong><p style="margin-top:4px;color:#263445;">${escapeHtml(alert.reason)}</p></div>
        <div>
          <strong>Preventive Recommendations:</strong>
          <ul style="padding-left:18px;margin-top:6px;display:flex;flex-direction:column;gap:4px;">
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

  document.getElementById("closeAlertModal").addEventListener("click", () => modal.classList.remove("open"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.remove("open");
  });

  document.getElementById("applyAlertFiltersBtn").addEventListener("click", loadAlerts);
  document.getElementById("resetAlertFiltersBtn").addEventListener("click", () => {
    document.getElementById("filterSeverity").value = "";
    document.getElementById("filterDisease").value = "";
    locFilter.value = "";
    document.getElementById("filterAlertDate").value = "";
    loadAlerts();
  });

  await loadAlerts();
})();
