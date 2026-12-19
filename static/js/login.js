/* Login page — client validation, password visibility toggle, CSRF-protected API login. */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("login-form");
    if (!form) return;

    const identifierInput = document.getElementById("login-identifier");
    const passwordInput = document.getElementById("login-password");
    const identifierError = document.getElementById("login-identifier-error");
    const passwordError = document.getElementById("login-password-error");
    const alertBox = document.getElementById("login-alert");
    const submitBtn = document.getElementById("login-submit");
    const toggleBtn = document.getElementById("toggle-password");

    function showAlert(message, type) {
      alertBox.textContent = message;
      alertBox.className = `alert alert--${type || "danger"}`;
      alertBox.hidden = false;
    }

    function clearErrors() {
      identifierError.textContent = "";
      passwordError.textContent = "";
      identifierInput.classList.remove("is-invalid");
      passwordInput.classList.remove("is-invalid");
      alertBox.hidden = true;
    }

    function validate() {
      let valid = true;
      if (!identifierInput.value.trim()) {
        identifierError.textContent = "Please enter your username or email address.";
        identifierInput.classList.add("is-invalid");
        valid = false;
      }
      if (!passwordInput.value) {
        passwordError.textContent = "Please enter your password.";
        passwordInput.classList.add("is-invalid");
        valid = false;
      }
      return valid;
    }

    if (toggleBtn) {
      toggleBtn.addEventListener("click", () => {
        const isPassword = passwordInput.type === "password";
        passwordInput.type = isPassword ? "text" : "password";
        toggleBtn.setAttribute("aria-label", isPassword ? "Hide password" : "Show password");
        toggleBtn.setAttribute("aria-pressed", String(isPassword));
        toggleBtn.textContent = isPassword ? "Hide" : "Show";
      });
    }

    identifierInput.addEventListener("input", () => {
      if (identifierInput.value.trim()) {
        identifierInput.classList.remove("is-invalid");
        identifierError.textContent = "";
      }
    });

    passwordInput.addEventListener("input", () => {
      if (passwordInput.value) {
        passwordInput.classList.remove("is-invalid");
        passwordError.textContent = "";
      }
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearErrors();
      if (!validate()) return;

      window.HachieUI.setButtonLoading(submitBtn, true, "Signing in...");
      try {
        const response = await window.HachieAPI.post("/api/auth/login/", {
          username: identifierInput.value.trim(),
          password: passwordInput.value,
        });
        const user = response.data && response.data.user;
        const nextUrl = form.dataset.nextUrl || "";
        const safeNext = nextUrl.startsWith("/") && !nextUrl.startsWith("//") ? nextUrl : "";
        const destination = safeNext || (user && user.redirect_url) || "/dashboard/";

        showAlert("Signed in successfully. Redirecting...", "success");
        window.location.href = destination;
      } catch (err) {
        window.HachieUI.setButtonLoading(submitBtn, false);
        showAlert(err.message || "Invalid credentials. Please try again.", "danger");
      }
    });
  });
})();
