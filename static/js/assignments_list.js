/* Assignments Management — Filter tabs, pagination, dispatcher confirmation, lifecycle transitions. */
(function () {
  "use strict";

  const PAGE_SIZE = 12;
  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  const state = {
    canManage: false,
    page: 1,
    status: "",
    q: "",
    unit_id: "",
    sos_id: "",
    date: "",
  };

  function readStateFromUrl() {
    const params = new URLSearchParams(window.location.search);
    state.status = (params.get("status") || "").toUpperCase();
    state.q = params.get("q") || "";
    state.unit_id = params.get("unit_id") || "";
    state.sos_id = params.get("sos_id") || "";
    state.date = params.get("date") || "";
    state.page = Math.max(1, parseInt(params.get("page") || "1", 10) || 1);
  }

  function syncUiFromState() {
    document.getElementById("assign-q").value = state.q;
    document.getElementById("assign-unit").value = state.unit_id;
    document.getElementById("assign-sos").value = state.sos_id;
    document.getElementById("assign-date").value = state.date;
    document.querySelectorAll("[data-status-tab]").forEach((btn) => {
      btn.classList.toggle("is-active", btn.getAttribute("data-status-tab") === state.status);
    });
  }

  function syncUrlFromState() {
    const params = new URLSearchParams();
    if (state.status) params.set("status", state.status);
    if (state.q) params.set("q", state.q);
    if (state.unit_id) params.set("unit_id", state.unit_id);
    if (state.sos_id) params.set("sos_id", state.sos_id);
    if (state.date) params.set("date", state.date);
    if (state.page > 1) params.set("page", String(state.page));
    const qs = params.toString();
    window.history.replaceState({}, "", qs ? `?${qs}` : window.location.pathname);
  }

  async function populateUnitFilter() {
    try {
      const res = await window.HachieAPI.get("/api/units/");
      const select = document.getElementById("assign-unit");
      const units = (res.data && res.data.units) || [];
      select.innerHTML =
        '<option value="">All units</option>' +
        units
          .map((u) => `<option value="${u.id}">${esc(u.name)} (${esc(u.unit_type)})</option>`)
          .join("");
      if (state.unit_id) select.value = state.unit_id;
    } catch (_ignored) {
      // Leave default option if unit lookup fails.
    }
  }

  function promptCancelReason(assignmentId, label) {
    const modal = document.getElementById("cancel-reason-modal");
    if (!modal) return Promise.resolve(null);

    const desc = document.getElementById("cancel-modal-desc");
    const input = document.getElementById("cancel-reason-input");
    const errEl = document.getElementById("cancel-reason-error");
    const form = document.getElementById("cancel-reason-form");
    const closeBtns = [
      document.getElementById("cancel-modal-x"),
      document.getElementById("cancel-modal-close"),
    ];

    desc.textContent = `Provide an audit cancellation reason for Assignment #${assignmentId} (${label}).`;
    input.value = "";
    input.classList.remove("is-invalid");
    errEl.textContent = "";
    modal.hidden = false;
    input.focus();

    return new Promise((resolve) => {
      function cleanup(val) {
        modal.hidden = true;
        form.removeEventListener("submit", onSubmit);
        closeBtns.forEach((b) => b && b.removeEventListener("click", onClose));
        document.removeEventListener("keydown", onKeydown);
        resolve(val);
      }
      function onSubmit(e) {
        e.preventDefault();
        const reason = input.value.trim();
        if (!reason) {
          input.classList.add("is-invalid");
          errEl.textContent = "A cancellation reason is required.";
          return;
        }
        cleanup(reason);
      }
      function onClose() {
        cleanup(null);
      }
      function onKeydown(e) {
        if (e.key === "Escape") cleanup(null);
      }
      form.addEventListener("submit", onSubmit);
      closeBtns.forEach((b) => b && b.addEventListener("click", onClose));
      document.addEventListener("keydown", onKeydown);
    });
  }

  function buildRowActions(a) {
    const detailsLink = `<a href="/assignments/${a.id}/" class="btn btn--secondary btn--sm">Details</a>`;
    if (!state.canManage) {
      if (a.status === "PROPOSED") {
        return `<div class="action-cluster">${detailsLink}<span class="badge badge--warning">Needs Dispatcher</span></div>`;
      }
      return detailsLink;
    }

    const buttons = [detailsLink];
    if (a.status === "PROPOSED") {
      buttons.push(
        `<button type="button" class="btn btn--primary btn--sm" data-confirm-id="${a.id}" data-label="${esc(a.unit_name)} &rarr; SOS #${a.sos_id}">Confirm</button>`
      );
      buttons.push(
        `<button type="button" class="btn btn--ghost btn--sm" data-cancel-id="${a.id}" data-label="${esc(a.unit_name)}">Cancel</button>`
      );
    } else if (a.status === "CONFIRMED") {
      buttons.push(
        `<button type="button" class="btn btn--navy btn--sm" data-transition-id="${a.id}" data-target-status="IN_PROGRESS">Start Rescue</button>`
      );
      buttons.push(
        `<button type="button" class="btn btn--ghost btn--sm" data-cancel-id="${a.id}" data-label="${esc(a.unit_name)}">Cancel</button>`
      );
    } else if (a.status === "IN_PROGRESS") {
      buttons.push(
        `<button type="button" class="btn btn--primary btn--sm" data-transition-id="${a.id}" data-target-status="COMPLETED">Complete</button>`
      );
      buttons.push(
        `<button type="button" class="btn btn--danger btn--sm" data-cancel-id="${a.id}" data-label="${esc(a.unit_name)}">Cancel</button>`
      );
    }
    return `<div class="action-cluster">${buttons.join("")}</div>`;
  }

  async function loadAssignments() {
    const container = document.getElementById("assignments-table-container");
    const totalBadge = document.getElementById("assignments-total-badge");
    const pageInfo = document.getElementById("assignments-page-info");
    const prevBtn = document.getElementById("assignments-prev-btn");
    const nextBtn = document.getElementById("assignments-next-btn");
    const refreshBtn = document.getElementById("assignments-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Loading...");
    window.HachieUI.renderState(container, {
      type: "loading",
      title: "Loading assignments...",
      message: "Fetching proposals and dispatch records.",
    });

    const params = new URLSearchParams();
    params.set("page", String(state.page));
    params.set("page_size", String(PAGE_SIZE));
    if (state.status) params.set("status", state.status);
    if (state.q) params.set("q", state.q);
    if (state.unit_id) params.set("unit_id", state.unit_id);
    if (state.sos_id) params.set("sos_id", state.sos_id);
    if (state.date) params.set("date", state.date);

    try {
      const res = await window.HachieAPI.get(`/api/assignments/?${params.toString()}`);
      const data = res.data;
      const rows = data.results || [];

      totalBadge.textContent = `${data.total_count} assignment(s)`;
      const totalPages = Math.max(data.total_pages || 1, 1);
      pageInfo.textContent = `Page ${data.page} of ${totalPages} · ${data.total_count} record(s)`;
      prevBtn.disabled = !data.has_previous;
      nextBtn.disabled = !data.has_next;

      if (rows.length === 0) {
        window.HachieUI.renderState(container, {
          type: "empty",
          title: "No assignments found",
          message:
            state.status || state.q || state.unit_id || state.sos_id || state.date
              ? "Try clearing filters or selecting All status tabs."
              : "Use the Live Flood Map to generate route recommendations and create a proposal.",
        });
        return;
      }

      container.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Status</th>
              <th>SOS Request</th>
              <th>Rescue Unit</th>
              <th>Route Summary</th>
              <th>By User</th>
              <th>Updated</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map(
                (a) => `
              <tr>
                <td class="font-mono"><a href="/assignments/${a.id}/"><strong>#${a.id}</strong></a></td>
                <td>
                  ${fmt.statusBadge(a.status)}
                  ${a.status === "PROPOSED" ? '<div class="text-xs text-muted" style="margin-top:0.2rem;">Not yet confirmed</div>' : ""}
                  ${a.is_override ? '<div style="margin-top:0.2rem;"><span class="badge badge--warning">Override</span></div>' : ""}
                </td>
                <td>
                  <a href="/sos/${a.sos_id}/"><strong>#${a.sos_id} · ${esc(a.sos_location)}</strong></a>
                  <div class="text-xs text-muted">${a.sos_stranded_count} stranded · Score ${Number(a.sos_priority_score).toFixed(1)} · ${esc(a.sos_status)}</div>
                </td>
                <td>
                  <a href="/units/${a.unit_id}/"><strong>${esc(a.unit_name)}</strong></a>
                  <div class="text-xs text-muted">${esc(a.unit_type)} · Cap ${a.unit_capacity} · ${esc(a.unit_status)}</div>
                </td>
                <td class="text-xs">
                  <div class="font-mono">Cost: ${a.route_cost != null ? Number(a.route_cost).toFixed(2) : "—"}</div>
                  <div class="font-mono text-muted">Base: ${a.baseline_cost != null ? Number(a.baseline_cost).toFixed(2) + " km" : "—"} · Depth: ${a.max_route_depth_cm != null ? Number(a.max_route_depth_cm).toFixed(0) + " cm" : "—"}</div>
                </td>
                <td>${esc(a.assigned_by || "—")}</td>
                <td class="text-xs text-muted" style="white-space:nowrap;">${fmt.formatDateTime(a.updated_at)}</td>
                <td>${buildRowActions(a)}</td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      `;

      // Bind confirm & transition handlers
      container.querySelectorAll("[data-confirm-id]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const id = btn.getAttribute("data-confirm-id");
          const label = btn.getAttribute("data-label");
          const ok = await window.HachieUI.confirmModal({
            title: `Confirm Assignment #${id}`,
            body: `Confirm dispatch (${label})? This revalidates route passability, capacity, and unit availability atomically, marks the SOS ASSIGNED, and sets the unit BUSY.`,
            confirmText: "Confirm Dispatch",
            variant: "primary",
          });
          if (!ok) return;

          window.HachieUI.setButtonLoading(btn, true, "Confirming...");
          try {
            await window.HachieAPI.post(`/api/assignments/${id}/confirm/`, {});
            window.HachieUI.toast(`Assignment #${id} confirmed.`, "success");
            loadAssignments();
          } catch (err) {
            window.HachieUI.setButtonLoading(btn, false);
            window.HachieUI.toast(err.message || "Confirmation failed.", "danger", 6000);
          }
        });
      });

      container.querySelectorAll("[data-transition-id]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const id = btn.getAttribute("data-transition-id");
          const target = btn.getAttribute("data-target-status");
          const ok = await window.HachieUI.confirmModal({
            title: `Update Assignment #${id} to ${target.replace(/_/g, " ")}`,
            body:
              target === "COMPLETED"
                ? "Marking this assignment COMPLETED will mark the SOS RESOLVED and release the rescue unit back to AVAILABLE."
                : "Mark this confirmed mission as IN PROGRESS?",
            confirmText: target === "COMPLETED" ? "Mark Completed" : "Start Rescue",
            variant: "primary",
          });
          if (!ok) return;

          window.HachieUI.setButtonLoading(btn, true, "Updating...");
          try {
            await window.HachieAPI.post(`/api/assignments/${id}/status/`, { status: target });
            window.HachieUI.toast(`Assignment #${id} updated to ${target}.`, "success");
            loadAssignments();
          } catch (err) {
            window.HachieUI.setButtonLoading(btn, false);
            window.HachieUI.toast(err.message || "Status transition failed.", "danger");
          }
        });
      });

      container.querySelectorAll("[data-cancel-id]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const id = btn.getAttribute("data-cancel-id");
          const label = btn.getAttribute("data-label");
          const reason = await promptCancelReason(id, label);
          if (!reason) return;

          window.HachieUI.setButtonLoading(btn, true, "Cancelling...");
          try {
            await window.HachieAPI.post(`/api/assignments/${id}/status/`, {
              status: "CANCELLED",
              cancellation_reason: reason,
            });
            window.HachieUI.toast(`Assignment #${id} cancelled and logged.`, "warning");
            loadAssignments();
          } catch (err) {
            window.HachieUI.setButtonLoading(btn, false);
            window.HachieUI.toast(err.message || "Cancellation failed.", "danger");
          }
        });
      });
    } catch (err) {
      totalBadge.textContent = "Error";
      window.HachieUI.renderState(container, {
        type: "error",
        title: "Failed to load assignments",
        message: err.message || "Please try refreshing.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("assignments-root");
    if (!root) return;
    state.canManage = root.dataset.canManage === "true";

    readStateFromUrl();
    syncUiFromState();
    populateUnitFilter();

    document.querySelectorAll("[data-status-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.status = btn.getAttribute("data-status-tab");
        state.page = 1;
        syncUiFromState();
        syncUrlFromState();
        loadAssignments();
      });
    });

    document.getElementById("assignments-filter-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.q = document.getElementById("assign-q").value.trim();
      state.unit_id = document.getElementById("assign-unit").value;
      state.sos_id = document.getElementById("assign-sos").value.trim();
      state.date = document.getElementById("assign-date").value;
      state.page = 1;
      syncUrlFromState();
      loadAssignments();
    });

    document.getElementById("assign-clear-btn").addEventListener("click", () => {
      state.status = "";
      state.q = "";
      state.unit_id = "";
      state.sos_id = "";
      state.date = "";
      state.page = 1;
      syncUiFromState();
      syncUrlFromState();
      loadAssignments();
    });

    document.getElementById("assignments-prev-btn").addEventListener("click", () => {
      if (state.page > 1) {
        state.page -= 1;
        syncUrlFromState();
        loadAssignments();
      }
    });

    document.getElementById("assignments-next-btn").addEventListener("click", () => {
      state.page += 1;
      syncUrlFromState();
      loadAssignments();
    });

    document.getElementById("assignments-refresh-btn").addEventListener("click", loadAssignments);

    loadAssignments();
  });
})();
