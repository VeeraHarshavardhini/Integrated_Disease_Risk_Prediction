/**
 * Disease Risk Prediction page controller.
 */
(async function initPredictionPage() {
  const shell = await initAuthenticatedShell("prediction");
  if (!shell) return;

  const predLocation = document.getElementById("predLocation");
  const predDisease = document.getElementById("predDisease");
  const predPeriod = document.getElementById("predPeriod");
  const banner = document.getElementById("predBanner");
  const resultCard = document.getElementById("predResultCard");

  function setBanner(msg, type = "info") {
    if (!msg) {
      banner.className = "status-banner";
      banner.textContent = "";
      return;
    }
    banner.className = `status-banner visible ${type}`;
    banner.textContent = msg;
  }

  function populateLocations(locations, selectedId) {
    populateGroupedLocationSelect(predLocation, locations, selectedId);
  }

  populateLocations(shell.locations, shell.selectedLocationId);

  const params = new URLSearchParams(window.location.search);
  const preselectedDisease = params.get("disease");
  if (preselectedDisease) {
    predDisease.value = preselectedDisease;
  }

  window.addEventListener("app:location-changed", async (e) => {
    const locs = await apiRequest("/api/locations");
    populateLocations(locs, e.detail.locationId);
  });

  async function loadModelsStatus() {
    const container = document.getElementById("modelsStatusContainer");
    try {
      const status = await apiRequest("/api/predictions/models-status");
      const rows = status.supported_diseases
        .map((disease) => {
          const info = status.models[disease];
          if (!info || !info.available) {
            return `
              <tr>
                <td><strong>${escapeHtml(disease)}</strong></td>
                <td><span class="badge badge-medium">Not Trained</span></td>
                <td colspan="5" style="color:#64748B;">Run <code>python -m backend.ml.download_datasets</code> and <code>python -m backend.ml.train_model</code></td>
              </tr>`;
          }
          const m = info.metrics;
          return `
            <tr>
              <td><strong>${escapeHtml(disease)}</strong></td>
              <td><span class="badge badge-low">Ready</span></td>
              <td>${escapeHtml(info.selected_algorithm)}</td>
              <td>${(m.accuracy * 100).toFixed(1)}%</td>
              <td>${(m.precision_weighted * 100).toFixed(1)}%</td>
              <td>${(m.recall_weighted * 100).toFixed(1)}%</td>
              <td>${(m.f1_weighted * 100).toFixed(1)}% (${info.total_samples} samples)</td>
            </tr>`;
        })
        .join("");

      const hmisNote = status.hmis_local_data?.available
        ? `Local HMIS CSV files detected: ${status.hmis_local_data.files.join(", ")}`
        : "No local Data.gov.in HMIS CSV files detected in datasets/hmis/ (optional epidemiological enrichment).";

      container.innerHTML = `
        <table>
          <thead>
            <tr>
              <th>Disease</th>
              <th>Status</th>
              <th>Selected Classifier</th>
              <th>Accuracy</th>
              <th>Precision</th>
              <th>Recall</th>
              <th>F1-Score</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
        <p style="margin-top:10px;font-size:0.8rem;color:#64748B;">${escapeHtml(hmisNote)}</p>
      `;
    } catch (err) {
      container.innerHTML = `<div class="empty-state">${escapeHtml(err.message)}</div>`;
    }
  }

  document.getElementById("predictionForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const location_id = parseInt(predLocation.value, 10);
    const disease_name = predDisease.value;
    const prediction_period = predPeriod.value;

    if (!location_id || !disease_name) {
      setBanner("Please select both a valid location and disease.", "error");
      return;
    }

    const btn = document.getElementById("runPredBtn");
    btn.disabled = true;
    btn.textContent = "Running ML Prediction...";
    setBanner("Collecting live Open-Meteo environmental inputs and running trained classifier...", "info");

    try {
      const res = await apiRequest("/api/predictions/run", {
        method: "POST",
        body: JSON.stringify({ location_id, disease_name, prediction_period }),
      });

      setBanner(
        res.generated_alert_id
          ? "Prediction completed, saved to SQLite history, and an Early Warning Alert was generated."
          : "Prediction completed and saved to SQLite history.",
        "success"
      );
      renderResult(res);
    } catch (err) {
      resultCard.style.display = "none";
      setBanner(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Run Prediction";
    }
  });

  function renderResult(res) {
    resultCard.style.display = "block";
    const shortLoc = String(res.location_name || "").split(",")[0];
    document.getElementById("resTitle").textContent = `${res.disease_name} — ${shortLoc}`;
    document.getElementById("resMeta").textContent = `Checked ${formatDateTime(res.created_at)}`;

    const badge = document.getElementById("resBadge");
    badge.textContent = `${res.risk_level} Risk`;
    badge.className = `badge ${riskBadgeClass(res.risk_level)}`;

    document.getElementById("resExplanation").textContent = res.explanation;

    // Show everyday weather & air numbers simply
    const w = res.input_summary?.weather || {};
    const aq = res.input_summary?.air_quality || {};
    document.getElementById("resCondTemp").textContent =
      w.temperature_mean !== null && w.temperature_mean !== undefined ? formatTemp(w.temperature_mean) : "--";
    document.getElementById("resCondHum").textContent =
      w.relative_humidity !== null && w.relative_humidity !== undefined ? `${w.relative_humidity}%` : "--";
    document.getElementById("resCondRain").textContent =
      w.precipitation !== null && w.precipitation !== undefined ? `${w.precipitation} mm` : "--";
    document.getElementById("resCondAqi").textContent =
      aq.us_aqi !== null && aq.us_aqi !== undefined ? `${Math.round(aq.us_aqi)} AQI` : "--";

    document.getElementById("resRecommendations").innerHTML = (res.recommendations || [])
      .map((r) => `<li>${escapeHtml(r)}</li>`)
      .join("");

    // Technical details inside collapsible <details>
    document.getElementById("resLocation").textContent = res.location_name;
    document.getElementById("resDisease").textContent = res.disease_name;
    document.getElementById("resModel").textContent = res.model_used;
    document.getElementById("resConfidence").textContent =
      res.confidence_score !== null ? `${(res.confidence_score * 100).toFixed(1)}%` : "N/A";

    document.getElementById("resFactors").innerHTML = (res.contributing_factors || [])
      .map(
        (f) => `<li><strong>${escapeHtml(f.feature)}:</strong> ${escapeHtml(f.value)} <em>(${escapeHtml(f.impact)})</em></li>`
      )
      .join("");

    document.getElementById("resLimitationsBox").textContent =
      `Data & Model Limitations: ${res.data_limitations}`;
  }

  await loadModelsStatus();
})();
