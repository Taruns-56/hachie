/* Audit Logs — Read-only paginated viewer with filters via GET /api/audit-logs/. */
(function () {
  "use strict";

  const PAGE_SIZE = 20;
  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  const state = {
    page: 1,
    q: "",
    action: "",
    object_type: "",
    actor: "",
    date_from: "",
    date_to: "",
  };

  function populateSelect(id, values, currentValue, defaultLabel) {
    const select = document.getElementById(id);
    if (!select) return;
    select.innerHTML =
      `<option value="">${esc(defaultLabel)}</option>` +
      (values || [])
        .map(
          (val) =>
            `<option value="${esc(val)}"${val === currentValue ? " selected" : ""}>${esc(val)}</option>`
        )
        .join("");
  }

  function objectLink(objectType, objectId) {
    if (!objectId) return esc(objectType || "—");
    const routes = {
      SOSRequest: `/sos/${objectId}/`,
      Assignment: `/assignments/${objectId}/`,
      RescueUnit: `/units/${objectId}/`,
    };
    const href = routes[objectType];
    const label = `${esc(objectType)} #${objectId}`;
    return href ? `<a href="${href}">${label}</a>` : label;
  }

  function formatMetadata(meta) {
    if (!meta || typeof meta !== "object" || Object.keys(meta).length === 0) {
      return '<span class="text-muted">—</span>';
    }
    const text = JSON.stringify(meta);
    return `<code class="text-xs font-mono" style="word-break:break-all;">${esc(text)}</code>`;
  }

  async function loadAuditLogs() {
    const container = document.getElementById("audit-table-container");
    const totalBadge = document.getElementById("audit-total-badge");
    const pageInfo = document.getElementById("audit-page-info");
    const prevBtn = document.getElementById("audit-prev-btn");
    const nextBtn = document.getElementById("audit-next-btn");
    const refreshBtn = document.getElementById("audit-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Loading...");
    window.HachieUI.renderState(container, {
      type: "loading",
      title: "Loading audit logs...",
      message: "Fetching immutable system event records.",
    });

    const params = new URLSearchParams();
    params.set("page", String(state.page));
    params.set("page_size", String(PAGE_SIZE));
    if (state.q) params.set("q", state.q);
    if (state.action) params.set("action", state.action);
    if (state.object_type) params.set("object_type", state.object_type);
    if (state.actor) params.set("actor", state.actor);
    if (state.date_from) params.set("date_from", state.date_from);
    if (state.date_to) params.set("date_to", state.date_to);

    try {
      const res = await window.HachieAPI.get(`/api/audit-logs/?${params.toString()}`);
      const data = res.data;
      const rows = data.results || [];

      populateSelect("audit-action", data.available_actions, state.action, "All actions");
      populateSelect("audit-object-type", data.available_object_types, state.object_type, "All types");

      totalBadge.textContent = `${data.total_count} audit event(s)`;
      const totalPages = Math.max(data.total_pages || 1, 1);
      pageInfo.textContent = `Page ${data.page} of ${totalPages} · ${data.total_count} record(s)`;
      prevBtn.disabled = !data.has_previous;
      nextBtn.disabled = !data.has_next;

      if (rows.length === 0) {
        window.HachieUI.renderState(container, {
          type: "empty",
          title: "No audit events match your filters",
          message: "Operational actions will appear here as they occur.",
        });
        return;
      }

      container.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Timestamp</th>
              <th>Actor</th>
              <th>Action</th>
              <th>Record</th>
              <th>Description</th>
              <th>Metadata</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map(
                (log) => `
              <tr>
                <td class="text-xs text-muted" style="white-space:nowrap;">${fmt.formatDateTime(log.created_at)}</td>
                <td><strong>${esc(log.actor)}</strong></td>
                <td><span class="badge badge--neutral font-mono">${esc(log.action)}</span></td>
                <td class="font-mono text-xs">${objectLink(log.object_type, log.object_id)}</td>
                <td class="text-sm" style="max-width:280px;">${esc(log.message || "—")}</td>
                <td style="max-width:260px;">${formatMetadata(log.metadata)}</td>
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
        title: "Could not load audit logs",
        message: err.message || "Unexpected error fetching audit trail.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("audit-filter-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.q = document.getElementById("audit-q").value.trim();
      state.action = document.getElementById("audit-action").value;
      state.object_type = document.getElementById("audit-object-type").value;
      state.actor = document.getElementById("audit-actor").value.trim();
      state.date_from = document.getElementById("audit-date-from").value;
      state.date_to = document.getElementById("audit-date-to").value;
      state.page = 1;
      loadAuditLogs();
    });

    document.getElementById("audit-clear-btn").addEventListener("click", () => {
      document.getElementById("audit-q").value = "";
      document.getElementById("audit-action").value = "";
      document.getElementById("audit-object-type").value = "";
      document.getElementById("audit-actor").value = "";
      document.getElementById("audit-date-from").value = "";
      document.getElementById("audit-date-to").value = "";
      state.q = "";
      state.action = "";
      state.object_type = "";
      state.actor = "";
      state.date_from = "";
      state.date_to = "";
      state.page = 1;
      loadAuditLogs();
    });

    document.getElementById("audit-prev-btn").addEventListener("click", () => {
      if (state.page > 1) {
        state.page -= 1;
        loadAuditLogs();
      }
    });

    document.getElementById("audit-next-btn").addEventListener("click", () => {
      state.page += 1;
      loadAuditLogs();
    });

    document.getElementById("audit-refresh-btn").addEventListener("click", loadAuditLogs);
    loadAuditLogs();
  });
})();
