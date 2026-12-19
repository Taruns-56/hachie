/* SOS Submission — Client & server validation, CSRF-protected POST /api/sos/. */
(function () {
  "use strict";

  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  function setFieldError(name, msg) {
    const span = document.querySelector(`[data-error-for="${name}"]`);
    if (span) span.textContent = msg || "";
    const input = document.querySelector(`[name="${name}"]`);
    if (input) input.classList.toggle("is-invalid", Boolean(msg));
  }

  function clearAllErrors() {
    document.querySelectorAll("[data-error-for]").forEach((el) => {
      el.textContent = "";
    });
    document.querySelectorAll(".is-invalid").forEach((el) => {
      el.classList.remove("is-invalid");
    });
    const alertBox = document.getElementById("submit-alert");
    alertBox.hidden = true;
    alertBox.textContent = "";
  }

  function showAlert(message) {
    const alertBox = document.getElementById("submit-alert");
    alertBox.textContent = message;
    alertBox.hidden = false;
    alertBox.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function validateForm() {
    let valid = true;
    const loc = document.getElementById("sos-location").value.trim();
    if (!loc) {
      setFieldError("location_name", "Location name is required.");
      valid = false;
    }

    const latRaw = document.getElementById("sos-lat").value;
    const lat = Number(latRaw);
    if (latRaw === "" || Number.isNaN(lat) || lat < -90 || lat > 90) {
      setFieldError("latitude", "Enter a valid latitude between -90 and 90.");
      valid = false;
    }

    const lonRaw = document.getElementById("sos-lon").value;
    const lon = Number(lonRaw);
    if (lonRaw === "" || Number.isNaN(lon) || lon < -180 || lon > 180) {
      setFieldError("longitude", "Enter a valid longitude between -180 and 180.");
      valid = false;
    }

    const stranded = parseInt(document.getElementById("sos-stranded").value, 10);
    if (Number.isNaN(stranded) || stranded < 1 || stranded > 10000) {
      setFieldError("stranded_count", "Stranded count must be an integer between 1 and 10,000.");
      valid = false;
    }

    const children = parseInt(document.getElementById("sos-children").value || "0", 10);
    const elderly = parseInt(document.getElementById("sos-elderly").value || "0", 10);
    const disabled = parseInt(document.getElementById("sos-disabled").value || "0", 10);
    if (children < 0 || Number.isNaN(children)) {
      setFieldError("children_count", "Must be 0 or greater.");
      valid = false;
    }
    if (elderly < 0 || Number.isNaN(elderly)) {
      setFieldError("elderly_count", "Must be 0 or greater.");
      valid = false;
    }
    if (disabled < 0 || Number.isNaN(disabled)) {
      setFieldError("disabled_count", "Must be 0 or greater.");
      valid = false;
    }
    if (!Number.isNaN(stranded) && children + elderly + disabled > stranded) {
      setFieldError(
        "vulnerable_total",
        `Combined vulnerable count (${children + elderly + disabled}) cannot exceed stranded count (${stranded}).`
      );
      valid = false;
    }

    const confRaw = document.getElementById("sos-confidence").value;
    if (confRaw !== "") {
      const conf = Number(confRaw);
      if (Number.isNaN(conf) || conf < 0 || conf > 1) {
        setFieldError("confidence_score", "Confidence score must be between 0 and 1.");
        valid = false;
      }
    }

    const reportedAt = document.getElementById("sos-reported-at").value;
    if (reportedAt) {
      const parsed = new Date(reportedAt);
      if (Number.isNaN(parsed.getTime())) {
        setFieldError("reported_at", "Invalid date/time format.");
        valid = false;
      } else if (parsed.getTime() > Date.now() + 5 * 60 * 1000) {
        setFieldError("reported_at", "Reported time cannot be in the future.");
        valid = false;
      }
    }

    return valid;
  }

  document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("sos-submit-form");
    const submitBtn = document.getElementById("sos-submit-btn");
    const resultEl = document.getElementById("submit-result");
    const formCard = document.getElementById("submit-form-card");

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearAllErrors();
      if (!validateForm()) return;

      const payload = {
        location_name: document.getElementById("sos-location").value.trim(),
        latitude: Number(document.getElementById("sos-lat").value),
        longitude: Number(document.getElementById("sos-lon").value),
        stranded_count: parseInt(document.getElementById("sos-stranded").value, 10),
        children_count: parseInt(document.getElementById("sos-children").value || "0", 10),
        elderly_count: parseInt(document.getElementById("sos-elderly").value || "0", 10),
        disabled_count: parseInt(document.getElementById("sos-disabled").value || "0", 10),
        urgency: document.getElementById("sos-urgency").value,
        flood_severity: document.getElementById("sos-severity").value,
        medical_urgency: document.getElementById("sos-medical").checked,
        reporter_name: document.getElementById("sos-reporter-name").value.trim(),
        reporter_phone: document.getElementById("sos-reporter-phone").value.trim(),
      };

      const confVal = document.getElementById("sos-confidence").value;
      if (confVal !== "") payload.confidence_score = Number(confVal);

      const reportedAtVal = document.getElementById("sos-reported-at").value;
      if (reportedAtVal) {
        payload.reported_at = new Date(reportedAtVal).toISOString();
      }

      window.HachieUI.setButtonLoading(submitBtn, true, "Submitting SOS...");
      try {
        const res = await window.HachieAPI.post("/api/sos/", payload);
        const report = res.data.report;
        const exp = report.priority_explanation || {};
        formCard.hidden = true;
        resultEl.hidden = false;
        resultEl.innerHTML = `
          <div class="card">
            <div class="card__header">
              <div>
                <h2 class="card__title">SOS #${report.id} Submitted &amp; Scored</h2>
                <p class="card__subtitle">${esc(report.location_name)}</p>
              </div>
              <div class="row">
                ${fmt.scoreChip(report.priority_score)}
                ${fmt.statusBadge(report.status)}
              </div>
            </div>
            <div class="card__body stack" style="gap: 1rem;">
              <div class="alert alert--${report.status === "FLAGGED" ? "warning" : "success"}">
                <div>
                  <strong>${report.status === "FLAGGED" ? "Saved and flagged for human review." : "Saved to priority queue."}</strong>
                  ${esc(exp.summary || "")}
                </div>
              </div>
              <div>
                <div class="kv-item__label" style="margin-bottom:0.4rem;">Validation Flags</div>
                ${fmt.flagBadges(report.validation_flags)}
              </div>
              <div class="row">
                <a href="/sos/${report.id}/" class="btn btn--primary">View SOS #${report.id} Details</a>
                <a href="/sos/" class="btn btn--secondary">Back to SOS Queue</a>
                <a href="/sos/submit/" class="btn btn--ghost">Submit Another</a>
              </div>
            </div>
          </div>
        `;
        window.HachieUI.toast(`SOS #${report.id} submitted successfully.`, "success");
      } catch (err) {
        showAlert(err.message || "Could not submit SOS request.");
      } finally {
        window.HachieUI.setButtonLoading(submitBtn, false);
      }
    });
  });
})();
