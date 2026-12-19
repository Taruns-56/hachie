/* Field Reports — Paginated history, filters, and CSRF-protected submission modal. */
(function () {
  "use strict";

  const PAGE_SIZE = 15;
  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  const state = {
    page: 1,
    q: "",
    report_type: "",
    sos_id: "",
    road_blocked: "",
  };

  function typeBadge(reportType) {
    const map = {
      FLOOD_DEPTH: ["Flood Depth", "badge--info"],
      ROAD_OBSTRUCTION: ["Road Obstruction", "badge--danger"],
      CASUALTY_UPDATE: ["Casualty Update", "badge--accent"],
      LOCATION_UPDATE: ["Location Update", "badge--warning"],
      GENERAL: ["General", "badge--neutral"],
    };
    const [label, cls] = map[reportType] || [reportType, "badge--neutral"];
    return `<span class="badge ${cls}">${esc(label)}</span>`;
  }

  async function loadReports() {
    const container = document.getElementById("fr-table-container");
    const totalBadge = document.getElementById("fr-total-badge");
    const pageInfo = document.getElementById("fr-page-info");
    const prevBtn = document.getElementById("fr-prev-btn");
    const nextBtn = document.getElementById("fr-next-btn");
    const refreshBtn = document.getElementById("fr-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Loading...");
    window.HachieUI.renderState(container, {
      type: "loading",
      title: "Loading field reports...",
      message: "Fetching volunteer observations and road condition updates.",
    });

    const params = new URLSearchParams();
    params.set("page", String(state.page));
    params.set("page_size", String(PAGE_SIZE));
    if (state.q) params.set("q", state.q);
    if (state.report_type) params.set("report_type", state.report_type);
    if (state.sos_id) params.set("sos_id", state.sos_id);
    if (state.road_blocked) params.set("road_blocked", state.road_blocked);

    try {
      const res = await window.HachieAPI.get(`/api/field-reports/?${params.toString()}`);
      const data = res.data;
      const rows = data.results || [];

      totalBadge.textContent = `${data.total_count} field report(s)`;
      const totalPages = Math.max(data.total_pages || 1, 1);
      pageInfo.textContent = `Page ${data.page} of ${totalPages} · ${data.total_count} record(s)`;
      prevBtn.disabled = !data.has_previous;
      nextBtn.disabled = !data.has_next;

      if (rows.length === 0) {
        window.HachieUI.renderState(container, {
          type: "empty",
          title: "No field reports found",
          message: "Submit a new observation or clear your active filters.",
        });
        return;
      }

      container.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Type</th>
              <th>Location</th>
              <th>Linked SOS</th>
              <th>Depth / Count</th>
              <th>Road Blocked</th>
              <th>Notes</th>
              <th>Submitted By</th>
              <th>Timestamp</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map(
                (fr) => `
              <tr>
                <td class="font-mono">#${fr.id}</td>
                <td>${typeBadge(fr.report_type)}</td>
                <td>
                  <strong>${esc(fr.location_name)}</strong>
                  ${
                    fr.latitude != null && fr.longitude != null
                      ? `<div class="text-xs text-muted font-mono">${Number(fr.latitude).toFixed(4)}, ${Number(fr.longitude).toFixed(4)}</div>`
                      : ""
                  }
                </td>
                <td>
                  ${
                    fr.sos_id
                      ? `<a href="/sos/${fr.sos_id}/">#${fr.sos_id}${fr.sos_location ? " · " + esc(fr.sos_location) : ""}</a>`
                      : '<span class="text-muted">—</span>'
                  }
                </td>
                <td class="text-xs font-mono">
                  ${fr.estimated_water_depth_cm != null ? `${fr.estimated_water_depth_cm} cm` : "—"}
                  ${fr.stranded_count_update != null ? `<br>${fr.stranded_count_update} stranded` : ""}
                </td>
                <td>
                  ${
                    fr.road_blocked
                      ? '<span class="badge badge--danger">Blocked</span>'
                      : '<span class="badge badge--success">No</span>'
                  }
                </td>
                <td class="text-sm" style="max-width:260px;">${fr.notes ? esc(fr.notes) : '<span class="text-muted">—</span>'}</td>
                <td>${esc(fr.submitted_by || "System")}</td>
                <td class="text-xs text-muted" style="white-space:nowrap;">${fmt.formatDateTime(fr.created_at)}</td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      `;
    } catch (err) {
      totalBadge.textContent = "Error";
      window.HachieUI.renderState(container, {
        type: "error",
        title: "Could not load field reports",
        message: err.message || "Unexpected error loading field observations.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  function setupModal() {
    const modal = document.getElementById("fr-modal");
    const openBtn = document.getElementById("open-fr-modal-btn");
    const closeX = document.getElementById("fr-modal-x");
    const cancelBtn = document.getElementById("fr-modal-cancel");
    const form = document.getElementById("fr-submit-form");
    const alertBox = document.getElementById("fr-form-alert");
    const submitBtn = document.getElementById("fr-submit-btn");

    function open() {
      alertBox.hidden = true;
      modal.hidden = false;
      document.getElementById("new-fr-location").focus();
    }
    function close() {
      modal.hidden = true;
    }

    openBtn.addEventListener("click", open);
    closeX.addEventListener("click", close);
    cancelBtn.addEventListener("click", close);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !modal.hidden) close();
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      alertBox.hidden = true;

      const location = document.getElementById("new-fr-location").value.trim();
      if (!location) {
        alertBox.textContent = "Location name is required.";
        alertBox.hidden = false;
        return;
      }

      const payload = {
        report_type: document.getElementById("new-fr-type").value,
        location_name: location,
        road_blocked: document.getElementById("new-fr-blocked").checked,
        notes: document.getElementById("new-fr-notes").value.trim(),
      };

      const sosId = document.getElementById("new-fr-sos").value.trim();
      if (sosId) payload.sos_id = parseInt(sosId, 10);

      const lat = document.getElementById("new-fr-lat").value.trim();
      if (lat !== "") {
        const latNum = Number(lat);
        if (Number.isNaN(latNum) || latNum < -90 || latNum > 90) {
          alertBox.textContent = "Latitude must be between -90 and 90.";
          alertBox.hidden = false;
          return;
        }
        payload.latitude = latNum;
      }

      const lon = document.getElementById("new-fr-lon").value.trim();
      if (lon !== "") {
        const lonNum = Number(lon);
        if (Number.isNaN(lonNum) || lonNum < -180 || lonNum > 180) {
          alertBox.textContent = "Longitude must be between -180 and 180.";
          alertBox.hidden = false;
          return;
        }
        payload.longitude = lonNum;
      }

      const depth = document.getElementById("new-fr-depth").value.trim();
      if (depth !== "") {
        const dNum = Number(depth);
        if (Number.isNaN(dNum) || dNum < 0 || dNum > 1000) {
          alertBox.textContent = "Water depth must be between 0 and 1000 cm.";
          alertBox.hidden = false;
          return;
        }
        payload.estimated_water_depth_cm = dNum;
      }

      const stranded = document.getElementById("new-fr-stranded").value.trim();
      if (stranded !== "") {
        const sNum = parseInt(stranded, 10);
        if (Number.isNaN(sNum) || sNum < 0) {
          alertBox.textContent = "Stranded headcount update must be 0 or greater.";
          alertBox.hidden = false;
          return;
        }
        payload.stranded_count_update = sNum;
      }

      window.HachieUI.setButtonLoading(submitBtn, true, "Submitting...");
      try {
        const res = await window.HachieAPI.post("/api/field-reports/", payload);
        close();
        form.reset();
        window.HachieUI.toast(`Field report #${res.data.field_report.id} submitted.`, "success");
        state.page = 1;
        loadReports();
      } catch (err) {
        alertBox.textContent = err.message || "Could not submit field report.";
        alertBox.hidden = false;
      } finally {
        window.HachieUI.setButtonLoading(submitBtn, false);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    setupModal();

    document.getElementById("fr-filter-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.q = document.getElementById("fr-q").value.trim();
      state.report_type = document.getElementById("fr-type").value;
      state.sos_id = document.getElementById("fr-sos-id").value.trim();
      state.road_blocked = document.getElementById("fr-blocked").value;
      state.page = 1;
      loadReports();
    });

    document.getElementById("fr-clear-btn").addEventListener("click", () => {
      document.getElementById("fr-q").value = "";
      document.getElementById("fr-type").value = "";
      document.getElementById("fr-sos-id").value = "";
      document.getElementById("fr-blocked").value = "";
      state.q = "";
      state.report_type = "";
      state.sos_id = "";
      state.road_blocked = "";
      state.page = 1;
      loadReports();
    });

    document.getElementById("fr-prev-btn").addEventListener("click", () => {
      if (state.page > 1) {
        state.page -= 1;
        loadReports();
      }
    });

    document.getElementById("fr-next-btn").addEventListener("click", () => {
      state.page += 1;
      loadReports();
    });

    document.getElementById("fr-refresh-btn").addEventListener("click", loadReports);
    loadReports();
  });
})();
