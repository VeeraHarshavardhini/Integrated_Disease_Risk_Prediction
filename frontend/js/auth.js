/**
 * Client-side validation and API authentication for login.html and register.html.
 */
(function initAuthForms() {
  if (AuthStorage.getToken()) {
    window.location.href = "/dashboard.html";
    return;
  }

  const banner = document.getElementById("authBanner");

  function showBanner(message, type) {
    if (!banner) return;
    banner.textContent = message;
    banner.style.display = "block";
    banner.style.background =
      type === "error"
        ? "rgba(255,90,90,.18)"
        : type === "success"
        ? "rgba(200,230,138,.18)"
        : "rgba(255,255,255,.1)";
  }

  async function handleGoogleCredential(response) {
    if (!response?.credential) {
      showBanner("Google Sign-In did not return a credential.", "error");
      return;
    }
    showBanner("Verifying Google account...", "info");
    try {
      const res = await apiRequest("/api/auth/google", {
        method: "POST",
        body: JSON.stringify({ credential: response.credential }),
        skipAuthRedirect: true,
      });
      AuthStorage.setSession(res.access_token, res.user);
      showBanner("Signed in with Google! Redirecting to dashboard...", "success");
      window.location.href = "/dashboard.html";
    } catch (err) {
      showBanner(err.message, "error");
    }
  }

  function renderFallbackGoogleButton(message) {
    const container = document.getElementById("googleBtnContainer");
    if (!container) return;
    container.innerHTML = `
      <button id="googleFallbackBtn" type="button" class="btn google-setup-btn">
        <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
          <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.4h6.5c-.3 1.5-1.1 2.8-2.4 3.6v3h3.9c2.3-2.1 3.5-5.2 3.5-8.7z"/>
          <path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.2 0-5.8-2.1-6.8-5H1.2v3.1C3.2 21.3 7.3 24 12 24z"/>
          <path fill="#FBBC05" d="M5.2 14.3c-.2-.7-.4-1.5-.4-2.3s.1-1.6.4-2.3V6.6H1.2C.4 8.2 0 10.1 0 12s.4 3.8 1.2 5.4l4-3.1z"/>
          <path fill="#EA4335" d="M12 4.7c1.8 0 3.3.6 4.6 1.8l3.4-3.4C17.9 1.2 15.2 0 12 0 7.3 0 3.2 2.7 1.2 6.6l4 3.1c1-2.9 3.6-5 6.8-5z"/>
        </svg>
        <span>Continue with Google</span>
      </button>`;
    document.getElementById("googleFallbackBtn")?.addEventListener("click", () => {
      showBanner(message, "info");
    });
  }

  async function initGoogleSignIn() {
    const container = document.getElementById("googleBtnContainer");
    if (!container) return;

    let cfg = null;
    try {
      cfg = await apiRequest("/api/auth/google-config", { skipAuthRedirect: true });
    } catch {
      renderFallbackGoogleButton(
        "Unable to check Google Sign-In config. Make sure the FastAPI backend is running."
      );
      return;
    }

    if (!cfg?.enabled || !cfg?.client_id) {
      renderFallbackGoogleButton(
        "Google Sign-In needs a free Google OAuth Web Client ID. Create one in Google Cloud Console (origin http://127.0.0.1:8000) and paste it into database/google_client_id.txt."
      );
      return;
    }

    // Wait briefly for Google Identity Services script if still loading async
    let attempts = 0;
    const waitTimer = setInterval(() => {
      attempts += 1;
      if (window.google?.accounts?.id) {
        clearInterval(waitTimer);
        window.google.accounts.id.initialize({
          client_id: cfg.client_id,
          callback: handleGoogleCredential,
        });
        window.google.accounts.id.renderButton(container, {
          theme: "outline",
          size: "large",
          type: "standard",
          shape: "pill",
          text: "continue_with",
          width: 360,
        });
      } else if (attempts >= 25) {
        clearInterval(waitTimer);
        renderFallbackGoogleButton(
          "Google Sign-In script could not load. Check your internet connection and reload."
        );
      }
    }, 150);
  }

  initGoogleSignIn();

  // ---------- LOGIN ----------
  const loginForm = document.getElementById("loginForm");
  if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = document.getElementById("email").value.trim().toLowerCase();
      const password = document.getElementById("password").value;

      if (!email || !password) {
        showBanner("Please enter both email and password.", "error");
        return;
      }

      const btn = document.getElementById("loginSubmitBtn");
      btn.disabled = true;
      btn.textContent = "Signing in...";

      try {
        const res = await apiRequest("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({ email, password }),
          skipAuthRedirect: true,
        });
        AuthStorage.setSession(res.access_token, res.user);
        showBanner("Login successful! Redirecting to dashboard...", "success");
        window.location.href = "/dashboard.html";
      } catch (err) {
        showBanner(err.message, "error");
        btn.disabled = false;
        btn.textContent = "Sign In";
      }
    });
  }

  // ---------- REGISTER ----------
  const registerForm = document.getElementById("registerForm");
  if (registerForm) {
    registerForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const full_name = document.getElementById("fullName").value.trim();
      const email = document.getElementById("email").value.trim().toLowerCase();
      const password = document.getElementById("password").value;
      const confirm_password = document.getElementById("confirmPassword").value;

      if (full_name.length < 2) {
        showBanner("Full name must be at least 2 characters.", "error");
        return;
      }
      if (!email.includes("@")) {
        showBanner("Please enter a valid email address.", "error");
        return;
      }
      if (password.length < 8) {
        showBanner("Password must be at least 8 characters long.", "error");
        return;
      }
      if (password !== confirm_password) {
        showBanner("Passwords do not match.", "error");
        return;
      }

      const btn = document.getElementById("registerSubmitBtn");
      btn.disabled = true;
      btn.textContent = "Creating account...";

      try {
        const res = await apiRequest("/api/auth/register", {
          method: "POST",
          body: JSON.stringify({ full_name, email, password, confirm_password }),
          skipAuthRedirect: true,
        });
        AuthStorage.setSession(res.access_token, res.user);
        showBanner("Registration successful! Redirecting to dashboard...", "success");
        window.location.href = "/dashboard.html";
      } catch (err) {
        showBanner(err.message, "error");
        btn.disabled = false;
        btn.textContent = "Create Account";
      }
    });
  }
})();