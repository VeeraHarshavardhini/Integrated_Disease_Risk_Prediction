/**
 * Shared persistent Left Sidebar & Common Top Header across all authenticated pages.
 * Supports true multi-page navigation with browser back/forward history and active states.
 */
const NAV_ITEMS = [
  {
    key: "dashboard",
    label: "Dashboard",
    href: "/dashboard.html",
    icon: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 10.5L12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>`,
  },
  {
    key: "prediction",
    label: "Disease Risk Prediction",
    href: "/prediction.html",
    icon: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 3v7l-4.5 7.5A2 2 0 0 0 6.2 20h11.6a2 2 0 0 0 1.7-2.5L15 10V3"/><path d="M8 3h8"/><path d="M7 14h10"/></svg>`,
  },
  {
    key: "monitoring",
    label: "Climate and Environmental Monitoring",
    href: "/monitoring.html",
    icon: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/></svg>`,
  },
  {
    key: "alerts",
    label: "Early Warnings and Alerts",
    href: "/alerts.html",
    icon: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`,
  },
  {
    key: "history",
    label: "Prediction History",
    href: "/history.html",
    icon: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 14"/></svg>`,
  },
  {
    key: "profile",
    label: "Profile and Settings",
    href: "/profile.html",
    icon: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="8" r="4"/><path d="M4 20c0-4 3.6-7 8-7s8 3 8 7"/></svg>`,
  },
  {
    key: "about",
    label: "About Project",
    href: "/about.html",
    icon: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>`,
  },
];

async function initAuthenticatedShell(activeKey) {
  if (!AuthStorage.getToken()) {
    window.location.href = "/login.html";
    return null;
  }

  const sidebarMount = document.getElementById("sidebarMount");
  const headerMount = document.getElementById("headerMount");

  const navLinksHtml = NAV_ITEMS.map(
    (item) => `
      <a href="${item.href}" class="nav-item ${item.key === activeKey ? "active" : ""}">
        ${item.icon}
        <span>${item.label}</span>
      </a>`
  ).join("");

  if (sidebarMount) {
    sidebarMount.className = "sidebar";
    sidebarMount.innerHTML = `
      <div>
        <div class="sidebar-brand">
          <div class="sidebar-brand-icon">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <circle cx="12" cy="12" r="9"/>
              <path d="M12 3a14.5 14.5 0 0 0 0 18 14.5 14.5 0 0 0 0-18"/>
              <path d="M3 12h18"/>
            </svg>
          </div>
          <div class="sidebar-brand-text">
            HealthWarning AI
            <span class="sidebar-brand-sub">Early Warning System</span>
          </div>
          <button id="sidebarCloseBtn" class="sidebar-close-btn" type="button" aria-label="Close Menu">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
            </svg>
          </button>
        </div>
        <nav class="sidebar-nav" aria-label="Main Navigation">
          ${navLinksHtml}
        </nav>
      </div>
      <div class="sidebar-footer">
        <button id="logoutBtn" class="nav-item logout-btn" type="button">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>
            <polyline points="16 17 21 12 16 7"/>
            <line x1="21" y1="12" x2="9" y2="12"/>
          </svg>
          <span>Logout</span>
        </button>
      </div>
    `;
  }

  let sidebarBackdrop = document.getElementById("sidebarBackdrop");
  if (sidebarMount && !sidebarBackdrop) {
    sidebarBackdrop = document.createElement("div");
    sidebarBackdrop.id = "sidebarBackdrop";
    sidebarBackdrop.className = "sidebar-backdrop";
    sidebarMount.insertAdjacentElement("afterend", sidebarBackdrop);
  }

  const cachedUser = AuthStorage.getUser();
  const initials = getInitials(cachedUser?.full_name || "User");

  if (headerMount) {
    headerMount.className = "top-header";
    headerMount.innerHTML = `
      <div class="header-left">
        <button id="mobileMenuBtn" class="mobile-menu-btn" type="button" aria-label="Toggle Menu">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/>
          </svg>
        </button>
        <div class="location-select-wrap">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>
          </svg>
          <select id="globalLocationSelect" class="location-select" aria-label="Select Location">
            <option value="">Loading locations...</option>
          </select>
        </div>
      </div>
      <div class="header-right">
        <div class="search-box">
          <input id="globalLocationSearch" class="search-input" type="text" placeholder="Search city (OpenStreetMap)..." autocomplete="off"/>
          <button id="globalSearchBtn" class="search-icon-btn" type="button" aria-label="Search Location">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>
            </svg>
          </button>
          <div id="globalSearchDropdown" class="search-dropdown"></div>
        </div>
        <button id="headerNotifBtn" class="icon-btn" type="button" title="View Early Warnings & Alerts">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/>
            <path d="M13.73 21a2 2 0 0 1-3.46 0"/>
          </svg>
          <span id="headerNotifBadge" class="notif-badge">0</span>
        </button>
        <button id="headerProfileBtn" class="profile-pill" type="button" title="Profile & Settings">
          <span id="headerAvatar" class="profile-avatar">${escapeHtml(initials)}</span>
          <span id="headerUserName">${escapeHtml(cachedUser?.full_name?.split(" ")[0] || "Account")}</span>
        </button>
      </div>
    `;
  }

  // Bind navigation & shell actions
  document.getElementById("logoutBtn")?.addEventListener("click", () => {
    AuthStorage.clear();
    window.location.href = "/login.html";
  });

  function closeMobileSidebar() {
    sidebarMount?.classList.remove("open");
    sidebarBackdrop?.classList.remove("open");
  }

  document.getElementById("mobileMenuBtn")?.addEventListener("click", () => {
    const isOpen = sidebarMount?.classList.toggle("open");
    sidebarBackdrop?.classList.toggle("open", Boolean(isOpen));
  });

  document.getElementById("sidebarCloseBtn")?.addEventListener("click", closeMobileSidebar);
  sidebarBackdrop?.addEventListener("click", closeMobileSidebar);
  sidebarMount?.querySelectorAll(".sidebar-nav .nav-item").forEach((link) => {
    link.addEventListener("click", closeMobileSidebar);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeMobileSidebar();
  });

  document.getElementById("headerNotifBtn")?.addEventListener("click", () => {
    window.location.href = "/alerts.html";
  });

  document.getElementById("headerProfileBtn")?.addEventListener("click", () => {
    window.location.href = "/profile.html";
  });

  // Load user profile, saved locations, and alert count
  const [profileRes, locationsRes, alertsRes] = await Promise.all([
    apiRequest("/api/profile"),
    apiRequest("/api/locations"),
    apiRequest("/api/alerts?limit=50"),
  ]);

  AuthStorage.setUser(profileRes.user);
  AuthStorage.setTempUnit(profileRes.preferences?.temperature_unit || "C");
  document.getElementById("headerAvatar").textContent = getInitials(profileRes.user.full_name);
  document.getElementById("headerUserName").textContent = profileRes.user.full_name.split(" ")[0];

  const unreadCount = (alertsRes || []).filter((a) => !a.is_read).length;
  const badge = document.getElementById("headerNotifBadge");
  if (badge && unreadCount > 0) {
    badge.textContent = unreadCount > 99 ? "99+" : String(unreadCount);
    badge.classList.add("visible");
  }

  populateGlobalLocationSelect(locationsRes, profileRes.preferences?.preferred_location_id);
  setupGlobalLocationSearch();

  return {
    user: profileRes.user,
    preferences: profileRes.preferences,
    locations: locationsRes,
    selectedLocationId: AuthStorage.getSelectedLocationId(),
  };
}

function getInitials(name) {
  const parts = String(name || "U").trim().split(/\s+/);
  return ((parts[0]?.[0] || "") + (parts[1]?.[0] || "")).toUpperCase() || "U";
}

function populateGroupedLocationSelect(select, locations, preferredId) {
  if (!select) return null;

  const groups = {};
  locations.forEach((loc) => {
    const groupLabel = loc.state || loc.country || "Other Locations";
    if (!groups[groupLabel]) groups[groupLabel] = [];
    groups[groupLabel].push(loc);
  });

  select.innerHTML = Object.entries(groups)
    .map(([groupName, items]) => {
      const opts = items
        .map((loc) => `<option value="${loc.id}">${escapeHtml(loc.name)}</option>`)
        .join("");
      return `<optgroup label="${escapeHtml(groupName)}">${opts}</optgroup>`;
    })
    .join("");

  let activeId = preferredId;
  if (!activeId || !locations.some((l) => l.id === activeId)) {
    activeId = locations[0]?.id;
  }
  if (activeId) {
    select.value = String(activeId);
  }
  return activeId;
}

function populateGlobalLocationSelect(locations, preferredId) {
  const select = document.getElementById("globalLocationSelect");
  if (!select) return;

  let activeId = AuthStorage.getSelectedLocationId();
  if (!activeId || !locations.some((l) => l.id === activeId)) {
    activeId = preferredId && locations.some((l) => l.id === preferredId)
      ? preferredId
      : locations[0]?.id;
  }

  activeId = populateGroupedLocationSelect(select, locations, activeId);
  if (activeId) {
    AuthStorage.setSelectedLocationId(activeId);
  }

  select.onchange = () => {
    const newId = parseInt(select.value, 10);
    if (!Number.isNaN(newId)) {
      AuthStorage.setSelectedLocationId(newId);
      window.dispatchEvent(new CustomEvent("app:location-changed", { detail: { locationId: newId } }));
    }
  };
}

function setupGlobalLocationSearch() {
  const input = document.getElementById("globalLocationSearch");
  const btn = document.getElementById("globalSearchBtn");
  const dropdown = document.getElementById("globalSearchDropdown");
  if (!input || !dropdown) return;

  let debounceTimer = null;
  let abortCtrl = null;

  async function performSearch() {
    const q = input.value.trim();
    if (q.length < 2) {
      dropdown.classList.remove("open");
      return;
    }
    dropdown.innerHTML = `<div class="search-result-item">Searching...</div>`;
    dropdown.classList.add("open");
    if (abortCtrl) abortCtrl.abort();
    const ctrl = new AbortController();
    abortCtrl = ctrl;
    try {
      const data = await apiRequest(`/api/locations/search?q=${encodeURIComponent(q)}&limit=5`, { signal: ctrl.signal });
      const results = data.results || [];
      if (results.length === 0) {
        dropdown.innerHTML = `<div class="search-result-item">No matching locations found.</div>`;
        return;
      }
      dropdown.innerHTML = results
        .map(
          (item, idx) => `
            <div class="search-result-item" data-idx="${idx}">
              <strong>${escapeHtml(item.name)}</strong>
              <div style="font-size:0.75rem;color:#64748B;">${escapeHtml(item.display_name)}</div>
            </div>`
        )
        .join("");

      dropdown.querySelectorAll(".search-result-item[data-idx]").forEach((el) => {
        el.addEventListener("click", async () => {
          const chosen = results[Number(el.dataset.idx)];
          const saved = await apiRequest("/api/locations", {
            method: "POST",
            body: JSON.stringify(chosen),
          });
          const allLocs = await apiRequest("/api/locations");
          AuthStorage.setSelectedLocationId(saved.id);
          populateGlobalLocationSelect(allLocs, saved.id);
          dropdown.classList.remove("open");
          input.value = "";
          window.dispatchEvent(new CustomEvent("app:location-changed", { detail: { locationId: saved.id } }));
        });
      });
    } catch (err) {
      if (err.name === "AbortError") return;
      dropdown.innerHTML = `<div class="search-result-item" style="color:#D9534F;">${escapeHtml(err.message)}</div>`;
    }
  }

  input.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(performSearch, 280);
  });
  btn?.addEventListener("click", performSearch);

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search-box")) {
      dropdown.classList.remove("open");
    }
  });
}
