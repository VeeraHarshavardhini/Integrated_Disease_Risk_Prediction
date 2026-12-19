/**
 * Dashboard controller: live Open-Meteo weather & air quality, ML disease
 * predictions (only HIGH risk shown), and a risk map with place search.
 */
(async function initDashboard() {
  const shell = await initAuthenticatedShell("dashboard");
  if (!shell) return;

  let cachedMonitoring = null;
  let trendsChart = null;
  let aqiGaugeChart = null;
  let dashMap = null;
  let activeLayer = null;
  let regionLayer = null;
  let regionSeq = 0;

  const RISK_RANK = { Low: 1, Medium: 2, High: 3 };
  const RANK_LEVEL = { 1: "Low", 2: "Medium", 3: "High" };

  const STATES = [
    ["Andhra Pradesh", 15.9, 79.7], ["Arunachal Pradesh", 28.2, 94.7], ["Assam", 26.2, 92.9],
    ["Bihar", 25.1, 85.3], ["Chhattisgarh", 21.3, 81.6], ["Goa", 15.3, 74.0], ["Gujarat", 22.3, 71.2],
    ["Haryana", 29.1, 76.1], ["Himachal Pradesh", 31.9, 77.2], ["Jharkhand", 23.6, 85.3],
    ["Karnataka", 15.3, 75.7], ["Kerala", 10.5, 76.3], ["Madhya Pradesh", 23.5, 78.5],
    ["Maharashtra", 19.7, 75.7], ["Manipur", 24.8, 93.9], ["Meghalaya", 25.5, 91.4],
    ["Mizoram", 23.2, 92.8], ["Nagaland", 26.2, 94.6], ["Odisha", 20.5, 84.4], ["Punjab", 31.0, 75.3],
    ["Rajasthan", 26.6, 73.8], ["Sikkim", 27.6, 88.5], ["Tamil Nadu", 11.1, 78.7], ["Telangana", 17.9, 79.1],
    ["Tripura", 23.8, 91.7], ["Uttar Pradesh", 26.9, 80.9], ["Uttarakhand", 30.1, 79.2],
    ["West Bengal", 23.0, 87.9], ["Delhi", 28.65, 77.2], ["Jammu and Kashmir", 33.8, 76.6],
    ["Ladakh", 34.2, 77.6], ["Puducherry", 11.93, 79.8], ["Chandigarh", 30.73, 76.78],
    ["Andaman and Nicobar Islands", 11.7, 92.7], ["Lakshadweep", 10.57, 72.64],
    ["Dadra and Nagar Haveli and Daman and Diu", 20.4, 72.9],
  ];
  const INDIA_VIEW = [22.5, 79, 5];

  /* ---------------- Banner ---------------- */
  const banner = document.getElementById("dashboardBanner");
  function setBanner(msg, type = "error", href = null) {
    if (!msg) {
      banner.hidden = true;
      banner.className = "status-banner";
      banner.textContent = "";
      banner.removeAttribute("href");
      return;
    }
    banner.hidden = false;
    banner.className = `status-banner is-${type}`;
    banner.textContent = msg;
    if (href) banner.setAttribute("href", href);
    else banner.removeAttribute("href");
  }

  function riskMarkerColor(risk) {
    if (risk === "Low") return "#2E9D75";
    if (risk === "Medium") return "#E2A12B";
    if (risk === "High") return "#D9534F";
    return "#64748B";
  }

  /* ---------------- Risk helpers ---------------- */
  function analyzeScan(scanRes) {
    scanRes = scanRes || {};
    const present = scanRes.present || scanRes.predictions || {};
    const future = scanRes.future || {};
    const names = Array.from(new Set([...Object.keys(present), ...Object.keys(future)]));
    const entries = names
      .map((disease) => {
        const p = present[disease] || null;
        const f = future[disease] || null;
        const rank = Math.max(RISK_RANK[p?.risk_level] || 0, RISK_RANK[f?.risk_level] || 0);
        return { disease, present: p, future: f, rank };
      })
      .filter((e) => e.present || e.future)
      .sort((a, b) => b.rank - a.rank);
    const top = entries[0] || null;
    return {
      entries,
      high: entries.filter((e) => e.rank === 3),
      overall: top ? RANK_LEVEL[top.rank] : null,
      topDisease: top ? top.disease : null,
      modelsTrained: scanRes.models_trained_count,
    };
  }

  /* ---------------- Saved locations cache ---------------- */
  let savedLocs = [];
  async function refreshSavedLocs() {
    try { savedLocs = await apiRequest("/api/locations"); } catch { /* optional */ }
    return savedLocs;
  }
  /** Uses the cached list if it already has this id, otherwise refetches once. */
  async function getLocsContaining(id) {
    if (savedLocs.some((l) => l.id === id)) return savedLocs;
    return refreshSavedLocs();
  }

  /* ---------------- Map ---------------- */
  function initInteractiveMap() {
    const container = document.getElementById("dashMap");
    if (!container || typeof L === "undefined") {
      if (container) {
        container.innerHTML = `<div class="empty-state" style="height:100%;display:flex;align-items:center;justify-content:center;">Map library could not load. Check your internet connection and refresh.</div>`;
      }
      return;
    }

    dashMap = L.map("dashMap", { zoomControl: true }).setView([INDIA_VIEW[0], INDIA_VIEW[1]], INDIA_VIEW[2]);

    const esri = "https://server.arcgisonline.com/ArcGIS/rest/services/";
    const streets = L.tileLayer(esri + "World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Tiles &copy; Esri", maxZoom: 19,
    });
    const satellite = L.tileLayer(esri + "World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Tiles &copy; Esri, Maxar, Earthstar Geographics", maxZoom: 19,
    });
    streets.addTo(dashMap);
    L.control.layers({ "Esri Streets": streets, "Satellite": satellite }, null,
      { position: "topright", collapsed: false }).addTo(dashMap);

    regionLayer = L.layerGroup().addTo(dashMap);
    activeLayer = L.layerGroup().addTo(dashMap);
    setTimeout(() => dashMap?.invalidateSize(), 250);

    dashMap.on("click", (e) => {
      selectLocationByCoords(e.latlng.lat, e.latlng.lng, "Checking weather and risk for the selected area...");
    });

    dashMap.on("popupopen", (e) => {
      const link = e.popup.getElement()?.querySelector("a[data-map-loc-id]");
      link?.addEventListener("click", async (ev) => {
        ev.preventDefault();
        const id = Number(link.dataset.mapLocId);
        AuthStorage.setSelectedLocationId(id);
        const globalSel = document.getElementById("globalLocationSelect");
        if (globalSel) globalSel.value = String(id);
        await loadDashboardForLocation(id, 12);
      });
    });
  }

  async function selectLocationByCoords(lat, lon, loadingText) {
    setBanner(loadingText, "info");
    try {
      const saved = await apiRequest(`/api/locations/reverse?lat=${lat}&lon=${lon}`);
      const allLocs = await getLocsContaining(saved.id);
      AuthStorage.setSelectedLocationId(saved.id);
      populateGlobalLocationSelect(allLocs, saved.id);
      await loadDashboardForLocation(saved.id, 12);
    } catch (err) {
      setBanner(`Unable to resolve selected map area: ${err.message}`, "error");
    }
  }

  const summaryEl = document.getElementById("dashMapSummary");
  function setSummary(html) {
    if (summaryEl) summaryEl.innerHTML = html;
  }

  function drawActiveLocation(loc, analysis, zoom) {
    if (!dashMap || !loc) return;
    regionLayer.clearLayers();
    activeLayer.clearLayers();

    const level = analysis?.overall;
    const color = riskMarkerColor(level);
    const ll = [loc.latitude, loc.longitude];

    if (level) {
      L.circle(ll, { radius: 8000, color, fillColor: color, fillOpacity: 0.22, weight: 2 }).addTo(activeLayer);
    }
    const riskText = level ? `${escapeHtml(level)} risk` : "No prediction yet";
    L.circleMarker(ll, { radius: 10, color: "#FFFFFF", weight: 3, fillColor: color, fillOpacity: 1 })
      .addTo(activeLayer)
      .bindPopup(
        `<div style="min-width:160px;"><strong>${escapeHtml(loc.name)}</strong><br/>
         Overall risk: <strong style="color:${color}">${riskText}</strong>
         ${analysis?.topDisease ? `<br/>Top disease: ${escapeHtml(analysis.topDisease)}` : ""}</div>`
      );

    dashMap.invalidateSize();
    dashMap.flyTo(ll, zoom || 12, { duration: 0.9 });

    const coords = document.getElementById("dashMapCoords");
    if (coords) coords.textContent = `${Number(loc.latitude).toFixed(3)}, ${Number(loc.longitude).toFixed(3)}`;

    const where = [loc.name, loc.state].filter(Boolean).join(", ");
    setSummary(
      level
        ? `<strong>${escapeHtml(where)}</strong>: overall risk <strong style="color:${color}">${escapeHtml(level)}</strong>, top disease ${escapeHtml(analysis.topDisease)}.`
        : `<strong>${escapeHtml(where)}</strong>: no disease prediction yet. Press Re-scan.`
    );
  }

  async function showRegionStatus(state) {
    const seq = ++regionSeq;
    const label = state || "All India";
    setSummary(`Loading risk status for ${escapeHtml(label)}...`);
    let locs = [];
    try {
      locs = await apiRequest("/api/locations/risk-summary");
    } catch (err) {
      if (seq === regionSeq) setSummary(`Risk status unavailable for ${escapeHtml(label)}. Try again.`);
      return;
    }
    if (seq !== regionSeq) return;

    const scope = state
      ? locs.filter((l) => l.state === state)
      : locs.filter((l) => !l.country || l.country === "India");
    const scanned = scope.filter((l) => l.highest_risk);

    activeLayer.clearLayers();
    regionLayer.clearLayers();

    if (!scanned.length) {
      setSummary(`<strong>${escapeHtml(label)}</strong>: no risk data yet. Search a city or area here to scan it.`);
      return;
    }

    const count = { High: 0, Medium: 0, Low: 0 };
    scanned.forEach((l) => { if (count[l.highest_risk] !== undefined) count[l.highest_risk] += 1; });
    const worst = scanned.slice().sort((a, b) => (RISK_RANK[b.highest_risk] || 0) - (RISK_RANK[a.highest_risk] || 0))[0];
    const worstColor = riskMarkerColor(worst.highest_risk);

    setSummary(
      `<strong>${escapeHtml(label)}</strong>: highest risk <strong style="color:${worstColor}">${escapeHtml(worst.highest_risk)}</strong>` +
      `${worst.top_disease ? ` (${escapeHtml(worst.top_disease)} in ${escapeHtml(worst.name.split(",")[0])})` : ""}. ` +
      `${count.High} High, ${count.Medium} Medium, ${count.Low} Low across ${scanned.length} scanned place${scanned.length === 1 ? "" : "s"}.`
    );

    scanned.forEach((loc) => {
      const color = riskMarkerColor(loc.highest_risk);
      L.circleMarker([loc.latitude, loc.longitude], { radius: 8, color: "#FFFFFF", weight: 2, fillColor: color, fillOpacity: 0.92 })
        .addTo(regionLayer)
        .bindPopup(
          `<div style="min-width:160px;"><strong>${escapeHtml(loc.name)}</strong><br/>
           <span style="color:${color};font-weight:600;">${escapeHtml(loc.highest_risk)} risk</span>
           ${loc.top_disease ? ` (${escapeHtml(loc.top_disease)})` : ""}<br/>
           <a href="#" data-map-loc-id="${loc.id}" style="font-weight:600;">Inspect</a></div>`
        );
    });
  }

  /* ---------------- State filter ---------------- */
  const stateSelect = document.getElementById("mapStateFilter");
  const searchInput = document.getElementById("mapAreaInput");
  const resBox = document.getElementById("mapAreaResults");

  function initStateFilter() {
    if (!stateSelect) return;
    stateSelect.innerHTML =
      `<option value="">All India</option>` +
      STATES.map(([n]) => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join("");
    stateSelect.addEventListener("change", () => {
      const chosen = stateSelect.value;
      if (!dashMap) return;
      if (!chosen) {
        dashMap.flyTo([INDIA_VIEW[0], INDIA_VIEW[1]], INDIA_VIEW[2], { duration: 0.8 });
      } else {
        const s = STATES.find(([n]) => n === chosen);
        const small = ["Goa", "Delhi", "Chandigarh", "Puducherry", "Lakshadweep", "Sikkim", "Tripura", "Manipur", "Mizoram", "Nagaland", "Meghalaya"];
        if (s) dashMap.flyTo([s[1], s[2]], small.includes(chosen) ? 9 : 7, { duration: 0.8 });
      }
      showRegionStatus(chosen);
      const q = searchInput?.value.trim();
      if (q && q.length >= 2) fetchSuggestions(q);
    });
  }

  /* ---------------- Search with suggestions ---------------- */
  let searchTimer = null;
  let searchSeq = 0;
  let suggestItems = [];
  let activeIdx = -1;
  const searchCache = new Map(); // query text -> results (instant repeat searches)
  let searchAbort = null; // cancels the previous in-flight search when the user keeps typing

  function closeSuggestions() {
    resBox.classList.remove("open");
    resBox.innerHTML = "";
    suggestItems = [];
    activeIdx = -1;
  }

  function lev(a, b) {
    const m = a.length, n = b.length;
    if (!m) return n;
    if (!n) return m;
    let prev = Array.from({ length: n + 1 }, (_, i) => i);
    for (let i = 1; i <= m; i++) {
      const cur = [i];
      for (let j = 1; j <= n; j++) {
        cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      }
      prev = cur;
    }
    return prev[n];
  }

  function closeness(q, name) {
    const a = q.toLowerCase().trim();
    const n = String(name || "").toLowerCase();
    if (n.startsWith(a)) return 0;
    if (n.includes(a)) return 1;
    return 2 + Math.min(lev(a, n), lev(a, n.slice(0, a.length + 1)));
  }

  function queryVariants(q) {
    const base = q.trim().toLowerCase();
    const v = new Set();
    const norm = base
      .replace(/ee/g, "i").replace(/oo/g, "u")
      .replace(/([bcdfgjklmnpqrstvwxyz])h/g, "$1")
      .replace(/(.)\1+/g, "$1").replace(/w/g, "v");
    if (norm !== base) v.add(norm);
    [1, 2, 3].forEach((cut) => { if (base.length - cut >= 3) v.add(base.slice(0, base.length - cut)); });
    base.split(/\s+/).filter((w) => w.length >= 3).forEach((w) => v.add(w));
    v.delete(base);
    return Array.from(v).slice(0, 4);
  }

  function renderSuggestions(items, note) {
    suggestItems = items;
    activeIdx = -1;
    if (!items.length) {
      resBox.innerHTML = `<div class="sugg-empty">Nothing close to this name. Try the district or a nearby city, or click the place on the map.</div>`;
      resBox.classList.add("open");
      return;
    }
    resBox.innerHTML =
      (note ? `<div class="sugg-note">${escapeHtml(note)}</div>` : "") +
      items
        .map((it, i) => {
          const sub = it.display_name || [it.state, it.country].filter(Boolean).join(", ");
          return `<button type="button" class="sugg" data-i="${i}"><strong>${escapeHtml(it.name)}${it.saved ? " <small>Saved</small>" : ""}</strong><span>${escapeHtml(sub)}</span></button>`;
        })
        .join("");
    resBox.classList.add("open");
  }

  async function fetchSuggestions(q) {
    const seq = ++searchSeq;
    if (searchAbort) searchAbort.abort();
    const ctrl = new AbortController();
    searchAbort = ctrl;
    const state = stateSelect?.value || "";
    resBox.innerHTML = `<div class="sugg-empty">Searching...</div>`;
    resBox.classList.add("open");
    const scoped = (t) => (state ? `${t}, ${state}` : t);

    const run = async (text) => {
      const key = text.toLowerCase();
      if (searchCache.has(key)) return searchCache.get(key);
      const data = await apiRequest(`/api/locations/search?q=${encodeURIComponent(text)}&limit=6`, { signal: ctrl.signal });
      const results = data.results || [];
      if (results.length) searchCache.set(key, results); // never cache empty/failed lookups
      return results;
    };
    // Network errors become "no results", but a cancelled search must stop the whole chain.
    const safe = (text) => run(text).catch((e) => { if (e.name === "AbortError") throw e; return []; });

    try {
      // 1 request normally. State-less retry only if the state-scoped search found nothing.
      let items = await safe(scoped(q));
      if (!items.length && state) items = await safe(q);
      const exactCount = items.length;

      // Alternate spelling fallback when nothing was found (max 1 extra request)
      if (exactCount === 0) {
        const variants = queryVariants(q).slice(0, 1);
        if (variants.length) {
          const lists = await Promise.all(variants.map((v) => safe(scoped(v))));
          items = items.concat(...lists);
        }
      }

      // Already-saved places that look like what was typed (no network)
      const limit = 2 + Math.max(2, Math.floor(q.length / 3));
      savedLocs.forEach((l) => {
        if (closeness(q, (l.name || "").split(",")[0]) <= limit) {
          items.push({ ...l, name: (l.name || "").split(",")[0], saved: true });
        }
      });

      const seen = new Set();
      items = items
        .filter((it) => {
          const key = `${String(it.name).toLowerCase()}|${String(it.state || "").toLowerCase()}`;
          if (seen.has(key)) return false;
          seen.add(key);
          return true;
        })
        .sort((a, b) => closeness(q, a.name) - closeness(q, b.name))
        .slice(0, 8);

      if (seq !== searchSeq) return;
      const noExact = exactCount === 0 && items.length > 0;
      renderSuggestions(items, noExact ? `No exact match for "${q}". Did you mean:` : "");
    } catch (err) {
      if (err.name === "AbortError" || seq !== searchSeq) return;
      resBox.innerHTML = `<div class="sugg-empty">${escapeHtml(err.message || "Search failed. Try again.")}</div>`;
    }
  }

  async function pickSuggestion(i) {
    const chosen = suggestItems[i];
    if (!chosen) return;
    closeSuggestions();
    searchInput.value = chosen.name;
    setBanner(`Loading ${chosen.name}...`, "info");
    try {
      let savedId = chosen.saved ? chosen.id : null;
      if (!savedId) {
        const { saved: _s, ...payload } = chosen;
        const saved = await apiRequest("/api/locations", { method: "POST", body: JSON.stringify(payload) });
        savedId = saved.id;
      }
      const allLocs = await getLocsContaining(savedId);
      AuthStorage.setSelectedLocationId(savedId);
      populateGlobalLocationSelect(allLocs, savedId);
      await loadDashboardForLocation(savedId, 13);
    } catch (err) {
      setBanner(`Could not open that area: ${err.message}`, "error");
    }
  }

  function initSearch() {
    if (!searchInput || !resBox) return;

    searchInput.addEventListener("input", () => {
      clearTimeout(searchTimer);
      const q = searchInput.value.trim();
      if (q.length < 2) { closeSuggestions(); return; }
      searchTimer = setTimeout(() => fetchSuggestions(q), 300);
    });

    searchInput.addEventListener("keydown", (e) => {
      const btns = resBox.querySelectorAll(".sugg");
      if (e.key === "ArrowDown" && btns.length) {
        e.preventDefault();
        activeIdx = (activeIdx + 1) % btns.length;
      } else if (e.key === "ArrowUp" && btns.length) {
        e.preventDefault();
        activeIdx = (activeIdx - 1 + btns.length) % btns.length;
      } else if (e.key === "Enter") {
        e.preventDefault();
        clearTimeout(searchTimer);
        if (activeIdx >= 0) pickSuggestion(activeIdx);
        else if (suggestItems.length) pickSuggestion(0);
        else if (searchInput.value.trim().length >= 2) fetchSuggestions(searchInput.value.trim());
        return;
      } else if (e.key === "Escape") {
        closeSuggestions();
        return;
      } else {
        return;
      }
      btns.forEach((b, i) => b.classList.toggle("active", i === activeIdx));
      btns[activeIdx]?.scrollIntoView({ block: "nearest" });
    });

    resBox.addEventListener("mousedown", (e) => {
      const b = e.target.closest(".sugg");
      if (b) { e.preventDefault(); pickSuggestion(Number(b.dataset.i)); }
    });

    document.getElementById("mapAreaSearchBtn")?.addEventListener("click", () => {
      const q = searchInput.value.trim();
      if (q.length < 2) {
        setBanner("Type at least 2 characters to search an area or city.", "error");
        return;
      }
      clearTimeout(searchTimer);
      if (suggestItems.length) pickSuggestion(Math.max(activeIdx, 0));
      else fetchSuggestions(q);
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest(".map-toolbar")) closeSuggestions();
    });
  }

  /* ---------------- Main load ---------------- */
  async function loadDashboardForLocation(locationId, mapZoom = null, forceScan = false) {
    if (!locationId) return;
    setBanner("");

    const diseaseGrid = document.getElementById("dashDiseaseGrid");
    if (diseaseGrid) {
      diseaseGrid.innerHTML = `<div class="empty-state">Analyzing weather, air quality and the 7-day forecast...</div>`;
    }

    try {
      const scanPromise = apiRequest(
        `/api/predictions/scan-location?location_id=${locationId}&force=${forceScan ? "true" : "false"}`,
        { method: "POST" }
      )
        .catch(() => apiRequest(`/api/predictions/latest-by-location?location_id=${locationId}`))
        .catch(() => ({ present: {}, future: {} }));

      const monitoringPromise = apiRequest(`/api/monitoring?location_id=${locationId}&forecast_days=7`);

      // Show weather, air quality, charts and map as soon as monitoring is ready.
      // The (slower) ML scan fills the risk cards afterwards.
      const monitoring = await monitoringPromise;
      cachedMonitoring = monitoring;
      renderCurrentConditions(monitoring);
      renderAirQuality(monitoring);
      renderTrendsChart();
      drawActiveLocation(monitoring.location, null, mapZoom);

      if (stateSelect && monitoring.location.state && STATES.some(([n]) => n === monitoring.location.state)) {
        stateSelect.value = monitoring.location.state;
      }

      const scanResult = await scanPromise;
      const analysis = analyzeScan(scanResult);
      renderHighRiskCards(analysis);
      drawActiveLocation(monitoring.location, analysis, null);

      apiRequest("/api/alerts?limit=20").then(updateHeaderAlertBadge).catch(() => {});

      if (analysis.high.length) {
        const names = analysis.high.map((h) => h.disease).join(", ");
        setBanner(`High risk: ${names} in ${monitoring.location.name.split(",")[0]}. View details`, "high", "/alerts.html");
      }
    } catch (err) {
      setBanner(`Failed to load live dashboard data: ${err.message}`, "error");
      try {
        const all = await getLocsContaining(locationId);
        const loc = all.find((l) => l.id === locationId);
        if (loc) drawActiveLocation(loc, null, mapZoom);
      } catch { /* ignore */ }
    }
  }

  function updateHeaderAlertBadge(alerts) {
    const badge = document.getElementById("headerNotifBadge");
    if (!badge) return;
    const unread = (alerts || []).filter((a) => !a.is_read).length;
    if (unread > 0) {
      badge.textContent = unread > 99 ? "99+" : String(unread);
      badge.classList.add("visible");
    } else {
      badge.classList.remove("visible");
    }
  }

  function renderCurrentConditions(monitoring) {
    const loc = monitoring.location;
    const w = monitoring.weather?.current;
    document.getElementById("dashLocName").textContent = loc.name;
    document.getElementById("dashLocSub").textContent =
      `${loc.display_name} (${loc.latitude.toFixed(2)}, ${loc.longitude.toFixed(2)})`;

    if (!w) {
      document.getElementById("dashWeatherUpdated").textContent = "Weather API currently unavailable.";
      return;
    }

    document.getElementById("dashWeatherUpdated").textContent =
      `Source: ${monitoring.weather.source} • Updated ${formatDateTime(monitoring.weather.fetched_at)}`;
    document.getElementById("dashTemp").textContent = formatTemp(w.temperature_2m);
    document.getElementById("dashCondition").textContent =
      `${w.condition || "--"} • Feels like ${formatTemp(w.apparent_temperature)}`;
    document.getElementById("dashWind").textContent =
      w.wind_speed_10m !== null ? `${w.wind_speed_10m} km/h` : "--";
    document.getElementById("dashHumidity").textContent =
      w.relative_humidity_2m !== null ? `${w.relative_humidity_2m}%` : "--";
    document.getElementById("dashRainfall").textContent =
      w.precipitation !== null ? `${w.precipitation} mm` : "--";
    document.getElementById("dashPressure").textContent =
      w.surface_pressure !== null ? `${w.surface_pressure} hPa` : "--";
    document.getElementById("dashComfortPill").textContent = w.condition || "Live API";
  }

  function renderAirQuality(monitoring) {
    const aq = monitoring.air_quality?.current;
    if (!aq || aq.us_aqi === null || aq.us_aqi === undefined) {
      document.getElementById("dashAqiScore").textContent = "--";
      document.getElementById("dashAqiCat").textContent = "Unavailable";
      return;
    }

    const score = Number(aq.us_aqi);
    document.getElementById("dashAqiScore").textContent = String(Math.round(score));
    const catEl = document.getElementById("dashAqiCat");
    catEl.textContent = aq.category;

    let color = "#2E9D75";
    ["tierLow", "tierMod", "tierHigh"].forEach((id) => {
      document.getElementById(id).className = "aqi-tier-chip";
    });
    if (score <= 50) {
      color = "#2E9D75";
      document.getElementById("tierLow").classList.add("active-low");
    } else if (score <= 150) {
      color = "#E2A12B";
      document.getElementById("tierMod").classList.add("active-medium");
    } else {
      color = "#D9534F";
      document.getElementById("tierHigh").classList.add("active-high");
    }
    catEl.style.color = color;

    document.getElementById("dashPm25").textContent = aq.pm2_5 !== null ? `${aq.pm2_5} µg/m³` : "--";
    document.getElementById("dashPm10").textContent = aq.pm10 !== null ? `${aq.pm10} µg/m³` : "--";
    document.getElementById("dashNo2").textContent = aq.nitrogen_dioxide !== null ? `${aq.nitrogen_dioxide} µg/m³` : "--";
    document.getElementById("dashO3").textContent = aq.ozone !== null ? `${aq.ozone} µg/m³` : "--";

    const ctx = document.getElementById("dashAqiGauge").getContext("2d");
    if (aqiGaugeChart) aqiGaugeChart.destroy();
    const capped = Math.min(300, Math.max(0, score));
    aqiGaugeChart = new Chart(ctx, {
      type: "doughnut",
      data: {
        datasets: [{ data: [capped, Math.max(0, 300 - capped)], backgroundColor: [color, "#E9F0FA"], borderWidth: 0 }],
      },
      options: {
        cutout: "76%",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: { enabled: false } },
      },
    });
  }

  function renderHighRiskCards(analysis) {
    const container = document.getElementById("dashDiseaseGrid");
    const subtitle = document.getElementById("dashRiskSubtitle");

    if (!analysis.entries.length) {
      if (subtitle) subtitle.textContent = "Today and next 7 days for the selected location";
      const note = analysis.modelsTrained === 0
        ? "ML models are not trained yet. Run `python -m backend.ml.download_datasets` and `python -m backend.ml.train_model` to enable predictions."
        : "No disease prediction is available for this location yet. Press Re-scan.";
      container.innerHTML = `<div class="empty-state">${escapeHtml(note)}</div>`;
      return;
    }

    if (!analysis.high.length) {
      if (subtitle) subtitle.textContent = "Showing only High risk, today and next 7 days";
      container.innerHTML = `<div class="risk-ok">No high-risk disease right now.</div>`;
      return;
    }

    if (subtitle) {
      subtitle.textContent = `${analysis.high.length} High risk disease${analysis.high.length === 1 ? "" : "s"}, today and next 7 days`;
    }

    const shown = analysis.high.slice(0, 3);
    const extra = analysis.high.length - shown.length;

    container.innerHTML =
      shown
        .map(({ disease, present, future }) => {
          const primary = present?.risk_level === "High" ? present : future;
          const tip = primary.recommendations?.[0] || "Open details for safety steps.";
          const badge = (p, label) =>
            p ? `<span class="badge ${riskBadgeClass(p.risk_level)}">${label}: ${escapeHtml(p.risk_level)}</span>` : "";
          return `
            <div class="disease-card risk-high">
              <div class="disease-card-top">
                <span class="disease-name">${escapeHtml(disease)}</span>
                <span class="badge badge-high">High risk</span>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;">
                ${badge(present, "Today")}${badge(future, "7-Day")}
              </div>
              <div class="disease-reason">${escapeHtml(tip)}</div>
              <div style="margin-top:8px;text-align:right;">
                <a href="/prediction.html?disease=${encodeURIComponent(disease)}" style="font-size:0.78rem;font-weight:600;">Details</a>
              </div>
            </div>`;
        })
        .join("") +
      (extra > 0
        ? `<a href="/prediction.html" class="pill-btn" style="align-self:flex-start;">+${extra} more high-risk. View all</a>`
        : "");
  }

  /* ---------------- Trends chart ---------------- */
  function renderTrendsChart() {
    if (!cachedMonitoring) return;
    const metric = document.getElementById("trendMetricSelect").value;
    const range = document.getElementById("trendRangeSelect").value;
    const weather = cachedMonitoring.weather;
    const aq = cachedMonitoring.air_quality;

    let labels = [];
    let values = [];
    let label = "";
    let color = "#1F8A70";

    const unitSym = tempUnitSymbol();
    const tempOpt = document.querySelector('#trendMetricSelect option[value="temperature"]');
    if (tempOpt) tempOpt.textContent = `Temperature (${unitSym})`;

    if (range === "hourly") {
      const allTimes = weather?.hourly?.time || aq?.hourly?.time || [];
      const curTimePrefix = String(weather?.current?.time || "").slice(0, 13);
      let startIdx = curTimePrefix ? allTimes.findIndex((t) => String(t).startsWith(curTimePrefix)) : 0;
      if (startIdx < 0) startIdx = 0;
      const endIdx = startIdx + 24;

      labels = allTimes.slice(startIdx, endIdx).map((t) => t.slice(11, 16));
      if (metric === "temperature") {
        values = (weather?.hourly?.temperature_2m || []).slice(startIdx, endIdx).map(convertTempValue);
        label = `Next 24h Temperature (${unitSym})`;
        color = "#D9534F";
      } else if (metric === "humidity") {
        values = (weather?.hourly?.relative_humidity_2m || []).slice(startIdx, endIdx);
        label = "Next 24h Relative Humidity (%)";
        color = "#1F8A70";
      } else if (metric === "rainfall") {
        values = (weather?.hourly?.precipitation || []).slice(startIdx, endIdx);
        label = "Next 24h Precipitation (mm)";
        color = "#3B82C4";
      } else {
        values = (aq?.hourly?.us_aqi || []).slice(startIdx, endIdx);
        label = "Next 24h US Air Quality Index";
        color = "#E2A12B";
      }
    } else if (metric === "temperature") {
      labels = weather?.daily?.time || [];
      values = (weather?.daily?.temperature_2m_max || []).map(convertTempValue);
      label = `Daily Max Temperature (${unitSym})`;
      color = "#D9534F";
    } else if (metric === "rainfall") {
      labels = weather?.daily?.time || [];
      values = weather?.daily?.precipitation_sum || [];
      label = "Daily Precipitation Sum (mm)";
      color = "#3B82C4";
    } else if (metric === "humidity") {
      const g = groupDailyMean(weather?.hourly?.time || [], weather?.hourly?.relative_humidity_2m || []);
      labels = g.labels;
      values = g.values;
      label = "Daily Mean Humidity (%)";
      color = "#1F8A70";
    } else {
      const g = groupDailyMean(aq?.hourly?.time || [], aq?.hourly?.us_aqi || []);
      labels = g.labels;
      values = g.values;
      label = "Daily Mean US AQI";
      color = "#E2A12B";
    }

    const ctx = document.getElementById("dashTrendsChart").getContext("2d");
    if (trendsChart) trendsChart.destroy();

    trendsChart = new Chart(ctx, {
      type: metric === "rainfall" ? "bar" : "line",
      data: {
        labels,
        datasets: [{
          label,
          data: values,
          borderColor: color,
          backgroundColor: metric === "rainfall" ? "rgba(59,130,196,0.55)" : "rgba(31,138,112,0.12)",
          fill: metric !== "rainfall",
          tension: 0.35,
          pointRadius: 3,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: true, position: "top" } },
        scales: {
          x: { grid: { display: false } },
          y: { beginAtZero: metric === "rainfall" || metric === "aqi" },
        },
      },
    });
  }

  function groupDailyMean(times, vals) {
    const map = {};
    times.forEach((t, idx) => {
      const day = String(t).slice(0, 10);
      const v = vals[idx];
      if (v === null || v === undefined) return;
      if (!map[day]) map[day] = [];
      map[day].push(Number(v));
    });
    const labels = Object.keys(map);
    const values = labels.map((d) => Number((map[d].reduce((a, b) => a + b, 0) / map[d].length).toFixed(1)));
    return { labels, values };
  }

  /* ---------------- Controls ---------------- */
  document.getElementById("trendMetricSelect").addEventListener("change", renderTrendsChart);
  document.getElementById("trendRangeSelect").addEventListener("change", renderTrendsChart);
  document.getElementById("rescanRisksBtn")?.addEventListener("click", () => {
    const activeId = AuthStorage.getSelectedLocationId();
    if (activeId) loadDashboardForLocation(activeId, null, true);
  });

  const unitBtn = document.getElementById("dashTempUnitToggle");
  function syncUnitToggleLabel() {
    if (unitBtn) {
      unitBtn.textContent = AuthStorage.getTempUnit() === "F" ? "Showing °F (Switch to °C)" : "Showing °C (Switch to °F)";
    }
  }
  syncUnitToggleLabel();

  unitBtn?.addEventListener("click", async () => {
    const nextUnit = AuthStorage.getTempUnit() === "F" ? "C" : "F";
    AuthStorage.setTempUnit(nextUnit);
    syncUnitToggleLabel();
    if (cachedMonitoring) {
      renderCurrentConditions(cachedMonitoring);
      renderTrendsChart();
    }
    try {
      await apiRequest("/api/profile", { method: "PUT", body: JSON.stringify({ temperature_unit: nextUnit }) });
    } catch {
      // Local display already updated even if profile sync fails
    }
  });

  document.getElementById("useLiveGpsBtn")?.addEventListener("click", () => {
    if (!navigator.geolocation) {
      setBanner("Geolocation is not supported by your browser.", "error");
      return;
    }
    setBanner("Detecting your location...", "info");
    navigator.geolocation.getCurrentPosition(
      (pos) => selectLocationByCoords(pos.coords.latitude, pos.coords.longitude, "Fetching weather and risk for your current area..."),
      (geoErr) => setBanner(`Unable to access your location: ${geoErr.message}`, "error"),
      { enableHighAccuracy: false, timeout: 6000, maximumAge: 120000 }
    );
  });

  window.addEventListener("app:location-changed", (e) => {
    loadDashboardForLocation(e.detail.locationId);
  });

  initStateFilter();
  initSearch();
  initInteractiveMap();
  refreshSavedLocs();
  await loadDashboardForLocation(shell.selectedLocationId);
})();