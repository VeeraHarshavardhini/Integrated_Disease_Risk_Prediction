/**
 * Centralized REST API client and session token/location storage helpers.
 */
const API_BASE =
  window.location.protocol === "file:" ||
  (window.location.port && window.location.port !== "8000")
    ? "http://127.0.0.1:8000"
    : "";

const AuthStorage = {
  getToken() {
    return localStorage.getItem("idrp_token");
  },
  setSession(token, user) {
    localStorage.setItem("idrp_token", token);
    localStorage.setItem("idrp_user", JSON.stringify(user));
  },
  getUser() {
    try {
      return JSON.parse(localStorage.getItem("idrp_user") || "null");
    } catch {
      return null;
    }
  },
  setUser(user) {
    localStorage.setItem("idrp_user", JSON.stringify(user));
  },
  getSelectedLocationId() {
    const val = localStorage.getItem("idrp_location_id");
    return val ? parseInt(val, 10) : null;
  },
  setSelectedLocationId(id) {
    localStorage.setItem("idrp_location_id", String(id));
  },
  getTempUnit() {
    return localStorage.getItem("idrp_temp_unit") || "C";
  },
  setTempUnit(unit) {
    localStorage.setItem("idrp_temp_unit", unit || "C");
  },
  clear() {
    localStorage.removeItem("idrp_token");
    localStorage.removeItem("idrp_user");
    localStorage.removeItem("idrp_location_id");
    localStorage.removeItem("idrp_temp_unit");
  },
};

async function apiRequest(path, options = {}) {
  const headers = {
    ...(options.body ? { "Content-Type": "application/json" } : {}),
    ...(options.headers || {}),
  };
  const token = AuthStorage.getToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (response.status === 401 && !options.skipAuthRedirect) {
    AuthStorage.clear();
    window.location.href = "/login.html";
    throw new Error("Session expired. Redirecting to login.");
  }

  if (response.status === 204) {
    return null;
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const msg =
      (data && (data.detail || data.message)) ||
      `Request failed with status ${response.status}`;
    const err = new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    err.status = response.status;
    throw err;
  }

  return data;
}

function tempUnitSymbol() {
  return AuthStorage.getTempUnit() === "F" ? "°F" : "°C";
}

function convertTempValue(celsius) {
  if (celsius === null || celsius === undefined || Number.isNaN(Number(celsius))) {
    return null;
  }
  const num = Number(celsius);
  if (AuthStorage.getTempUnit() === "F") {
    return Number(((num * 9) / 5 + 32).toFixed(1));
  }
  return Number(num.toFixed(1));
}

function formatTemp(celsius) {
  const val = convertTempValue(celsius);
  if (val === null) return "--";
  return `${val.toFixed(1)}${tempUnitSymbol()}`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatDateTime(iso) {
  if (!iso) return "--";
  const d = new Date(iso.endsWith("Z") ? iso : `${iso}Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function riskBadgeClass(risk) {
  const val = String(risk || "").toLowerCase();
  if (val === "low" || val === "good") return "badge-low";
  if (val === "medium" || val === "moderate") return "badge-medium";
  if (val === "high" || val === "poor" || val === "unhealthy") return "badge-high";
  return "badge-neutral";
}
