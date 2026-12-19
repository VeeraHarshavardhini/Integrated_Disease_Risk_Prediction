/**
 * About Project page controller: displays live model evaluation metrics from backend.
 */
(async function initAboutPage() {
  const shell = await initAuthenticatedShell("about");
  if (!shell) return;

  const box = document.getElementById("aboutMetricsBox");
  try {
    const status = await apiRequest("/api/predictions/models-status");
    const rows = status.supported_diseases
      .map((disease) => {
        const info = status.models[disease];
        if (!info || !info.available) {
          return `
            <tr>
              <td><strong>${escapeHtml(disease)}</strong></td>
              <td><span class="badge badge-medium">Not Trained Yet</span></td>
              <td colspan="4" style="color:#64748B;">Run dataset download and model training scripts to generate evaluation metrics.</td>
            </tr>`;
        }
        if (info.is_advisory || !info.metrics) {
          return `
            <tr>
              <td><strong>${escapeHtml(disease)}</strong></td>
              <td>${escapeHtml(info.selected_algorithm || "Surveillance Rules")}</td>
              <td colspan="4" style="color:#64748B;">${escapeHtml(info.limitations || "Environmental & HMIS advisory rules (Non-ML).")}</td>
            </tr>`;
        }
        const m = info.metrics;
        return `
          <tr>
            <td><strong>${escapeHtml(disease)}</strong></td>
            <td>${escapeHtml(info.selected_algorithm)}</td>
            <td>${(m.accuracy * 100).toFixed(1)}%</td>
            <td>${(m.precision_weighted * 100).toFixed(1)}%</td>
            <td>${(m.recall_weighted * 100).toFixed(1)}%</td>
            <td>${(m.f1_weighted * 100).toFixed(1)}%</td>
          </tr>`;
      })
      .join("");

    box.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Disease</th>
            <th>Best Classifier</th>
            <th>Accuracy</th>
            <th>Precision</th>
            <th>Recall</th>
            <th>F1-Score</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    `;
  } catch (err) {
    box.innerHTML = `<div class="empty-state">${escapeHtml(err.message)}</div>`;
  }
})();
