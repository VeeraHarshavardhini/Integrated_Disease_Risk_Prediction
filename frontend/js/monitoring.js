/**
 * Climate and Environmental Monitoring page controller.
 */
(async function initMonitoringPage() {
  const shell = await initAuthenticatedShell("monitoring");
  if (!shell) return;

  const locSelect = document.getElementById("monLocationSelect");
  const daysSelect = document.getElementById("monForecastDays");
  const banner = document.getElementById("monBanner");
  let weatherChart = null;
  let rainChart = null;
  let aqChart = null;
  let cachedMonData = null;

  function setBanner(msg, type = "info") {
    if (!msg) {
      banner.className = "status-banner";
      banner.textContent = "";
      return;
    }
    banner.className = `status-banner visible ${type}`;
    banner.textContent = msg;
  }

  function populateSelect(locations, activeId) {
    populateGroupedLocationSelect(locSelect, locations, activeId);
  }

  populateSelect(shell.locations, shell.selectedLocationId);

  async function loadMonitoring() {
    const locId = parseInt(locSelect.value, 10);
    const days = parseInt(daysSelect.value, 10);
    if (!locId) return;

    setBanner("Fetching live climate and air quality feeds from Open-Meteo...", "info");
    try {
      const data = await apiRequest(`/api/monitoring?location_id=${locId}&forecast_days=${days}`);
      setBanner("");
      cachedMonData = data;
      renderMonitoring(data);
    } catch (err) {
      setBanner(`API Error: ${err.message}`, "error");
    }
  }

  function renderMonitoring(data) {
    const w = data.weather;
    const aq = data.air_quality;

    document.getElementById("monSubtitle").textContent =
      `Monitoring ${data.location.display_name} (${data.location.latitude.toFixed(4)}, ${data.location.longitude.toFixed(4)})`;

    if (w?.current) {
      const c = w.current;
      document.getElementById("monWeatherSource").textContent =
        `${w.source} • Updated ${formatDateTime(w.fetched_at)}`;
      document.getElementById("mTemp").textContent = formatTemp(c.temperature_2m);
      document.getElementById("mFeels").textContent = formatTemp(c.apparent_temperature);
      document.getElementById("mHum").textContent = c.relative_humidity_2m !== null ? `${c.relative_humidity_2m}%` : "--";
      document.getElementById("mRain").textContent = c.precipitation !== null ? `${c.precipitation} mm` : "--";
      document.getElementById("mWind").textContent = c.wind_speed_10m !== null ? `${c.wind_speed_10m} km/h` : "--";
      document.getElementById("mUv").textContent = c.uv_index !== null && c.uv_index !== undefined ? String(c.uv_index) : "--";
      document.getElementById("mCond").textContent = c.condition || "--";
      document.getElementById("mPress").textContent = c.surface_pressure !== null ? `${c.surface_pressure} hPa` : "--";
    }

    if (aq?.current) {
      const a = aq.current;
      document.getElementById("monAqSource").textContent =
        `${aq.source} • Updated ${formatDateTime(aq.fetched_at)}`;
      const badge = document.getElementById("mAqBadge");
      badge.textContent = a.category || "Unavailable";
      badge.className = `badge ${riskBadgeClass(a.category === "Good" ? "Low" : a.category === "Moderate" ? "Medium" : "High")}`;

      document.getElementById("mUsAqi").textContent = a.us_aqi !== null ? String(a.us_aqi) : "--";
      document.getElementById("mEuAqi").textContent = a.european_aqi !== null ? String(a.european_aqi) : "--";
      document.getElementById("mPm25").textContent = a.pm2_5 !== null ? `${a.pm2_5} µg/m³` : "--";
      document.getElementById("mPm10").textContent = a.pm10 !== null ? `${a.pm10} µg/m³` : "--";
      document.getElementById("mNo2").textContent = a.nitrogen_dioxide !== null ? `${a.nitrogen_dioxide} µg/m³` : "--";
      document.getElementById("mO3").textContent = a.ozone !== null ? `${a.ozone} µg/m³` : "--";
      document.getElementById("mCo").textContent = a.carbon_monoxide !== null ? `${a.carbon_monoxide} µg/m³` : "--";
      document.getElementById("mSo2").textContent = a.sulphur_dioxide !== null ? `${a.sulphur_dioxide} µg/m³` : "--";
    }

    // Weather Chart
    const wTimes = (w?.hourly?.time || []).map((t) => `${t.slice(5, 10)} ${t.slice(11, 16)}`);
    const wTemps = (w?.hourly?.temperature_2m || []).map(convertTempValue);
    const wHums = w?.hourly?.relative_humidity_2m || [];
    if (weatherChart) weatherChart.destroy();
    weatherChart = new Chart(document.getElementById("monWeatherChart").getContext("2d"), {
      type: "line",
      data: {
        labels: wTimes,
        datasets: [
          { label: `Temp (${tempUnitSymbol()})`, data: wTemps, borderColor: "#2165A5", tension: 0.3, pointRadius: 0 },
          { label: "Humidity (%)", data: wHums, borderColor: "#2E9D75", tension: 0.3, pointRadius: 0 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { x: { ticks: { maxTicksLimit: 8 } } },
      },
    });

    // Daily Rainfall Chart
    const dTimes = w?.daily?.time || [];
    const dRain = w?.daily?.precipitation_sum || [];
    if (rainChart) rainChart.destroy();
    rainChart = new Chart(document.getElementById("monRainChart").getContext("2d"), {
      type: "bar",
      data: {
        labels: dTimes,
        datasets: [
          { label: "Daily Rainfall (mm)", data: dRain, backgroundColor: "rgba(33,101,165,0.65)", borderRadius: 6 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { y: { beginAtZero: true } },
      },
    });

    // Air Quality Chart
    const aqTimes = (aq?.hourly?.time || []).map((t) => `${t.slice(5, 10)} ${t.slice(11, 16)}`);
    if (aqChart) aqChart.destroy();
    aqChart = new Chart(document.getElementById("monAqChart").getContext("2d"), {
      type: "line",
      data: {
        labels: aqTimes,
        datasets: [
          { label: "PM2.5 (µg/m³)", data: aq?.hourly?.pm2_5 || [], borderColor: "#D9534F", tension: 0.3, pointRadius: 0 },
          { label: "PM10 (µg/m³)", data: aq?.hourly?.pm10 || [], borderColor: "#F2B544", tension: 0.3, pointRadius: 0 },
          { label: "O3 (µg/m³)", data: aq?.hourly?.ozone || [], borderColor: "#2165A5", tension: 0.3, pointRadius: 0 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { x: { ticks: { maxTicksLimit: 8 } } },
      },
    });
  }

  // Nominatim search inside monitoring page
  document.getElementById("monSearchBtn").addEventListener("click", async () => {
    const q = document.getElementById("monCitySearch").value.trim();
    const resBox = document.getElementById("monSearchResults");
    if (q.length < 2) {
      setBanner("Enter at least 2 characters to search OpenStreetMap.", "error");
      return;
    }
    resBox.innerHTML = `<span style="font-size:0.84rem;color:#64748B;">Searching Nominatim...</span>`;
    try {
      const data = await apiRequest(`/api/locations/search?q=${encodeURIComponent(q)}&limit=5`);
      const items = data.results || [];
      if (!items.length) {
        resBox.innerHTML = `<span style="font-size:0.84rem;color:#64748B;">No results found.</span>`;
        return;
      }
      resBox.innerHTML = items
        .map(
          (item, i) => `<button type="button" class="pill-btn" data-idx="${i}">${escapeHtml(item.display_name)}</button>`
        )
        .join("");

      resBox.querySelectorAll("button[data-idx]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const chosen = items[Number(btn.dataset.idx)];
          const saved = await apiRequest("/api/locations", {
            method: "POST",
            body: JSON.stringify(chosen),
          });
          const allLocs = await apiRequest("/api/locations");
          AuthStorage.setSelectedLocationId(saved.id);
          populateSelect(allLocs, saved.id);
          populateGlobalLocationSelect(allLocs, saved.id);
          resBox.innerHTML = "";
          await loadMonitoring();
        });
      });
    } catch (err) {
      resBox.innerHTML = "";
      setBanner(err.message, "error");
    }
  });

  const monUnitBtn = document.getElementById("monTempUnitToggle");
  function syncMonUnitBtn() {
    if (monUnitBtn) {
      monUnitBtn.textContent = AuthStorage.getTempUnit() === "F" ? "°F (Switch °C)" : "°C (Switch °F)";
    }
  }
  syncMonUnitBtn();

  monUnitBtn?.addEventListener("click", async () => {
    const nextUnit = AuthStorage.getTempUnit() === "F" ? "C" : "F";
    AuthStorage.setTempUnit(nextUnit);
    syncMonUnitBtn();
    if (cachedMonData) renderMonitoring(cachedMonData);
    try {
      await apiRequest("/api/profile", {
        method: "PUT",
        body: JSON.stringify({ temperature_unit: nextUnit }),
      });
    } catch {
      // Display updated even if profile persistence is unavailable
    }
  });

  locSelect.addEventListener("change", () => {
    const newId = parseInt(locSelect.value, 10);
    AuthStorage.setSelectedLocationId(newId);
    const globalSel = document.getElementById("globalLocationSelect");
    if (globalSel) globalSel.value = String(newId);
    loadMonitoring();
  });
  daysSelect.addEventListener("change", loadMonitoring);
  document.getElementById("refreshMonitoringBtn").addEventListener("click", loadMonitoring);

  window.addEventListener("app:location-changed", async (e) => {
    const locs = await apiRequest("/api/locations");
    populateSelect(locs, e.detail.locationId);
    loadMonitoring();
  });

  await loadMonitoring();
})();
