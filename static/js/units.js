/* Rescue Units List — Filters, summary KPIs, and Administrator unit management. */
(function () {
  "use strict";

  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  const state = {
    canManageUnits: false,
    q: "",
    unit_type: "",
    status: "",
    min_capacity: "",
    include_inactive: false,
  };

  async function loadUnits() {
    const container = document.getElementById("units-container");
    const countBadge = document.getElementById("units-count-badge");
    const refreshBtn = document.getElementById("units-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Loading...");
    window.HachieUI.renderState(container, {
      type: "loading",
      title: "Loading rescue units...",
      message: "Fetching active fleet status and current assignments.",
    });

    const params = new URLSearchParams();
    if (state.q) params.set("q", state.q);
    if (state.unit_type) params.set("unit_type", state.unit_type);
    if (state.status) params.set("status", state.status);
    if (state.min_capacity) params.set("min_capacity", state.min_capacity);
    if (state.canManageUnits && state.include_inactive) {
      params.set("include_inactive", "true");
    }

    try {
      const qs = params.toString();
      const res = await window.HachieAPI.get(`/api/units/${qs ? "?" + qs : ""}`);
      const data = res.data;
      const units = data.units || [];
      const summary = data.summary || {};

      countBadge.textContent = `${data.total_count} rescue unit(s)`;
      document.getElementById("unit-kpi-total").textContent = data.total_count;
      const totalCap = units.reduce((acc, u) => acc + (u.capacity || 0), 0);
      document.getElementById("unit-kpi-capacity").textContent = `Combined capacity: ${totalCap} people`;
      document.getElementById("unit-kpi-available").textContent = summary.available_count || 0;
      document.getElementById("unit-kpi-busy").textContent = summary.busy_count || 0;
      document.getElementById("unit-kpi-offline").textContent = summary.offline_count || 0;
      document.getElementById("unit-kpi-inactive-meta").textContent = state.include_inactive
        ? `${summary.inactive_count || 0} deactivated shown`
        : "Excluded from route recommendations";

      if (units.length === 0) {
        window.HachieUI.renderState(container, {
          type: "empty",
          title: "No rescue units match your filters",
          message: "Adjust search filters or clear them to view available units.",
        });
        return;
      }

      container.innerHTML = `<div class="unit-card-grid">${units
        .map((u) => {
          const statusCls = String(u.status || "OFFLINE").toLowerCase();
          const inactiveCls = u.is_active ? "" : " fleet-card--inactive";
          const depthText =
            u.max_depth_cm == null ? "No configured depth limit" : `${u.max_depth_cm} cm max`;
          const activeAssign = u.current_assignment;

          let adminQuickBtns = "";
          if (state.canManageUnits) {
            if (u.has_active_assignment) {
              adminQuickBtns = `
                <span class="badge badge--warning" title="Complete or cancel active assignment before changing unit status">Locked by active mission</span>
              `;
            } else {
              const toggleTarget = u.status === "OFFLINE" ? "AVAILABLE" : "OFFLINE";
              const toggleLabel = u.status === "OFFLINE" ? "Mark Available" : "Set Offline";
              adminQuickBtns = `
                <button type="button" class="btn btn--secondary btn--sm" data-toggle-status="${u.id}" data-target-status="${toggleTarget}">
                  ${toggleLabel}
                </button>
                <button type="button" class="btn btn--ghost btn--sm" data-toggle-active="${u.id}" data-target-active="${!u.is_active}">
                  ${u.is_active ? "Deactivate" : "Reactivate"}
                </button>
              `;
            }
          }

          return `
            <article class="fleet-card fleet-card--${esc(statusCls)}${inactiveCls}">
              <div class="fleet-card__body">
                <div class="fleet-card__head">
                  <div>
                    <h2 class="fleet-card__title">
                      <a href="/units/${u.id}/">${esc(u.name)}</a>
                    </h2>
                    <div class="text-xs text-muted font-mono">Unit #${u.id} · ${esc(u.unit_type)}</div>
                  </div>
                  <div class="row" style="gap:0.35rem;">
                    ${fmt.statusBadge(u.status)}
                    ${!u.is_active ? '<span class="badge badge--danger">Inactive</span>' : ""}
                  </div>
                </div>

                <div class="kv-grid">
                  <div class="kv-item">
                    <div class="kv-item__label">Capacity</div>
                    <div class="kv-item__value">${u.capacity} people</div>
                  </div>
                  <div class="kv-item">
                    <div class="kv-item__label">Water Depth Limit</div>
                    <div class="kv-item__value">${esc(depthText)}</div>
                  </div>
                  <div class="kv-item">
                    <div class="kv-item__label">Current Location</div>
                    <div class="kv-item__value font-mono">${Number(u.latitude).toFixed(4)}, ${Number(u.longitude).toFixed(4)}</div>
                  </div>
                  <div class="kv-item">
                    <div class="kv-item__label">Pending Proposals</div>
                    <div class="kv-item__value">${u.open_proposals_count || 0}</div>
                  </div>
                </div>

                ${
                  activeAssign
                    ? `
                  <div class="alert alert--warning" style="padding:0.65rem 0.85rem;">
                    <div>
                      <strong>Active Assignment #${activeAssign.id}</strong> (${esc(activeAssign.status)})
                      — SOS #${activeAssign.sos_id} · ${esc(activeAssign.sos_location)}
                    </div>
                  </div>
                `
                    : ""
                }
              </div>

              <div class="fleet-card__footer">
                <a href="/units/${u.id}/" class="btn btn--navy btn--sm">View Details</a>
                <div class="action-cluster">${adminQuickBtns}</div>
              </div>
            </article>
          `;
        })
        .join("")}</div>`;

      // Bind Admin quick actions
      container.querySelectorAll("[data-toggle-status]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const uid = btn.getAttribute("data-toggle-status");
          const targetStatus = btn.getAttribute("data-target-status");
          window.HachieUI.setButtonLoading(btn, true, "Updating...");
          try {
            await window.HachieAPI.post(`/api/units/${uid}/`, { status: targetStatus });
            window.HachieUI.toast(`Unit #${uid} status set to ${targetStatus}.`, "success");
            loadUnits();
          } catch (err) {
            window.HachieUI.setButtonLoading(btn, false);
            window.HachieUI.toast(err.message || "Could not update unit status.", "danger");
          }
        });
      });

      container.querySelectorAll("[data-toggle-active]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const uid = btn.getAttribute("data-toggle-active");
          const targetActive = btn.getAttribute("data-target-active") === "true";
          const confirmed = await window.HachieUI.confirmModal({
            title: targetActive ? "Reactivate Rescue Unit" : "Deactivate Rescue Unit",
            body: targetActive
              ? "This unit will become visible for route planning and operational listing."
              : "Deactivating hides the unit from active route planning while preserving assignment history.",
            confirmText: targetActive ? "Reactivate" : "Deactivate",
            variant: targetActive ? "primary" : "danger",
          });
          if (!confirmed) return;

          window.HachieUI.setButtonLoading(btn, true, "Saving...");
          try {
            await window.HachieAPI.post(`/api/units/${uid}/`, { is_active: targetActive });
            window.HachieUI.toast(
              `Unit #${uid} ${targetActive ? "reactivated" : "deactivated"}.`,
              "success"
            );
            loadUnits();
          } catch (err) {
            window.HachieUI.setButtonLoading(btn, false);
            window.HachieUI.toast(err.message || "Could not update unit.", "danger");
          }
        });
      });
    } catch (err) {
      countBadge.textContent = "Error";
      window.HachieUI.renderState(container, {
        type: "error",
        title: "Could not load rescue units",
        message: err.message || "Please try refreshing.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  function setupCreateModal() {
    const modal = document.getElementById("create-unit-modal");
    const openBtn = document.getElementById("open-create-unit-btn");
    const closeX = document.getElementById("close-create-unit-x");
    const cancelBtn = document.getElementById("cancel-create-unit-btn");
    const form = document.getElementById("create-unit-form");
    const alertBox = document.getElementById("create-unit-alert");
    const typeSelect = document.getElementById("new-unit-type");
    const depthInput = document.getElementById("new-unit-depth");
    const submitBtn = document.getElementById("submit-create-unit-btn");
    if (!modal || !openBtn || !form) return;

    function openModal() {
      alertBox.hidden = true;
      modal.hidden = false;
      document.getElementById("new-unit-name").focus();
    }
    function closeModal() {
      modal.hidden = true;
    }

    openBtn.addEventListener("click", openModal);
    if (closeX) closeX.addEventListener("click", closeModal);
    if (cancelBtn) cancelBtn.addEventListener("click", closeModal);

    typeSelect.addEventListener("change", () => {
      if (typeSelect.value === "TRUCK" && depthInput.value === "") {
        depthInput.value = "30";
      } else if (typeSelect.value === "BOAT" && depthInput.value === "30") {
        depthInput.value = "";
      }
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      alertBox.hidden = true;

      const name = document.getElementById("new-unit-name").value.trim();
      const lat = Number(document.getElementById("new-unit-lat").value);
      const lon = Number(document.getElementById("new-unit-lon").value);
      const cap = parseInt(document.getElementById("new-unit-capacity").value, 10);
      const depthRaw = depthInput.value.trim();

      if (!name) {
        alertBox.textContent = "Unit name is required.";
        alertBox.hidden = false;
        return;
      }
      if (Number.isNaN(lat) || lat < -90 || lat > 90 || Number.isNaN(lon) || lon < -180 || lon > 180) {
        alertBox.textContent = "Enter valid latitude (-90..90) and longitude (-180..180).";
        alertBox.hidden = false;
        return;
      }
      if (Number.isNaN(cap) || cap < 1) {
        alertBox.textContent = "Capacity must be at least 1.";
        alertBox.hidden = false;
        return;
      }

      const payload = {
        name,
        unit_type: typeSelect.value,
        latitude: lat,
        longitude: lon,
        capacity: cap,
        max_depth_cm: depthRaw === "" ? null : Number(depthRaw),
        status: document.getElementById("new-unit-status").value,
      };

      window.HachieUI.setButtonLoading(submitBtn, true, "Creating...");
      try {
        const res = await window.HachieAPI.post("/api/units/", payload);
        closeModal();
        form.reset();
        window.HachieUI.toast(`Created rescue unit ${res.data.unit.name}.`, "success");
        loadUnits();
      } catch (err) {
        alertBox.textContent = err.message || "Could not create rescue unit.";
        alertBox.hidden = false;
      } finally {
        window.HachieUI.setButtonLoading(submitBtn, false);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("units-root");
    if (!root) return;
    state.canManageUnits = root.dataset.canManageUnits === "true";

    document.getElementById("units-filter-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.q = document.getElementById("units-q").value.trim();
      state.unit_type = document.getElementById("units-type").value;
      state.status = document.getElementById("units-status").value;
      state.min_capacity = document.getElementById("units-min-cap").value.trim();
      loadUnits();
    });

    document.getElementById("units-clear-btn").addEventListener("click", () => {
      document.getElementById("units-q").value = "";
      document.getElementById("units-type").value = "";
      document.getElementById("units-status").value = "";
      document.getElementById("units-min-cap").value = "";
      const inc = document.getElementById("units-include-inactive");
      if (inc) inc.checked = false;
      state.q = "";
      state.unit_type = "";
      state.status = "";
      state.min_capacity = "";
      state.include_inactive = false;
      loadUnits();
    });

    const incCheckbox = document.getElementById("units-include-inactive");
    if (incCheckbox) {
      incCheckbox.addEventListener("change", () => {
        state.include_inactive = incCheckbox.checked;
        loadUnits();
      });
    }

    document.getElementById("units-refresh-btn").addEventListener("click", loadUnits);
    if (state.canManageUnits) {
      setupCreateModal();
    }
    loadUnits();
  });
})();
