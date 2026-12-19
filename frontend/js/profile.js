/**
 * Profile and Settings page controller.
 */
(async function initProfilePage() {
  const shell = await initAuthenticatedShell("profile");
  if (!shell) return;

  const banner = document.getElementById("profileBanner");
  function setBanner(msg, type = "success") {
    if (!msg) {
      banner.className = "status-banner";
      banner.textContent = "";
      return;
    }
    banner.className = `status-banner visible ${type}`;
    banner.textContent = msg;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  const locSelect = document.getElementById("profLocation");
  locSelect.innerHTML = shell.locations
    .map((l) => `<option value="${l.id}">${escapeHtml(l.display_name)}</option>`)
    .join("");

  function renderTop(user) {
    document.getElementById("pfAvatar").textContent = (user.full_name || "").trim().charAt(0).toUpperCase();
    document.getElementById("pfName").textContent = user.full_name;
    document.getElementById("pfEmail").textContent = user.email;
  }

  function populateProfile(profileRes) {
    renderTop(profileRes.user);
    document.getElementById("profName").value = profileRes.user.full_name;
    document.getElementById("profEmail").value = profileRes.user.email;
    const prefs = profileRes.preferences || {};
    if (prefs.preferred_location_id) locSelect.value = String(prefs.preferred_location_id);
    document.getElementById("profEmailNotif").checked = Boolean(prefs.email_notifications);
  }

  populateProfile({ user: shell.user, preferences: shell.preferences });

  document.getElementById("profileForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      full_name: document.getElementById("profName").value.trim(),
      preferred_location_id: parseInt(locSelect.value, 10) || null,
      email_notifications: document.getElementById("profEmailNotif").checked,
    };

    try {
      const updated = await apiRequest("/api/profile", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      AuthStorage.setUser(updated.user);
      AuthStorage.setTempUnit(updated.preferences.temperature_unit);
      if (updated.preferences.preferred_location_id) {
        AuthStorage.setSelectedLocationId(updated.preferences.preferred_location_id);
      }
      document.getElementById("headerAvatar").textContent = getInitials(updated.user.full_name);
      document.getElementById("headerUserName").textContent = updated.user.full_name.split(" ")[0];
      renderTop(updated.user);
      setBanner("Profile and preferences saved successfully.", "success");
    } catch (err) {
      setBanner(err.message, "error");
    }
  });

  document.getElementById("passwordForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const current_password = document.getElementById("curPassword").value;
    const new_password = document.getElementById("newPassword").value;
    const confirm_new_password = document.getElementById("confirmNewPassword").value;

    if (new_password !== confirm_new_password) {
      setBanner("New passwords do not match.", "error");
      return;
    }

    try {
      const res = await apiRequest("/api/profile/password", {
        method: "PUT",
        body: JSON.stringify({ current_password, new_password, confirm_new_password }),
      });
      e.target.reset();
      setBanner(res.message || "Password updated successfully.", "success");
    } catch (err) {
      setBanner(err.message, "error");
    }
  });

  document.getElementById("profileLogoutBtn").addEventListener("click", () => {
    AuthStorage.clear();
    window.location.href = "/login.html";
  });
})();
