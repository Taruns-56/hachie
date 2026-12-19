/* SOS Management — Search, filters, priority sorting, pagination via GET /api/sos/. */
(function () {
  "use strict";

  const PAGE_SIZE = 10;
  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  const state = {
    page: 1,
    q: "",
    status: "",
    medical_urgency: "",
    flood_severity: "",
    sort: "priority",
  };

  function readStateFromUrl() {
    const params = new URLSearchParams(window.location.search);
    state.q = params.get("q") || "";
    state.status = (params.get("status") || "").toUpperCase();
    state.medical_urgency = params.get("medical_urgency") || "";
    state.flood_severity = (params.get("flood_severity") || "").toUpperCase();
    state.sort = params.get("sort") || "priority";
    state.page = Math.max(1, parseInt(params.get("page") || "1", 10) || 1);
  }

  function syncFormFromState() {
    document.getElementById("filter-q").value = state.q;
    document.getElementById("filter-status").value = state.status;
    document.getElementById("filter-medical").value = state.medical_urgency;
    document.getElementById("filter-severity").value = state.flood_severity;
    document.getElementById("filter-sort").value = state.sort;
  }

  function syncUrlFromState() {
    const params = new URLSearchParams();
    if (state.q) params.set("q", state.q);
    if (state.status) params.set("status", state.status);
    if (state.medical_urgency) params.set("medical_urgency", state.medical_urgency);
    if (state.flood_severity) params.set("flood_severity", state.flood_severity);
    if (state.sort && state.sort !== "priority") params.set("sort", state.sort);
    if (state.page > 1) params.set("page", String(state.page));
    const qs = params.toString();
    window.history.replaceState({}, "", qs ? `?${qs}` : window.location.pathname);
  }

  async function loadSosList() {
    const container = document.getElementById("sos-table-container");
    const totalMeta = document.getElementById("sos-total-meta");
    const pageInfo = document.getElementById("sos-page-info");
    const prevBtn = document.getElementById("sos-prev-btn");
    const nextBtn = document.getElementById("sos-next-btn");
    const refreshBtn = document.getElementById("sos-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Loading...");
    window.HachieUI.renderState(container, {
      type: "loading",
      title: "Loading SOS requests...",
      message: "Fetching ranked reports from the server.",
    });

    const params = new URLSearchParams();
    params.set("page", String(state.page));
    params.set("page_size", String(PAGE_SIZE));
    params.set("sort", state.sort);
    if (state.q) params.set("q", state.q);
    if (state.status) params.set("status", state.status);
    if (state.medical_urgency) params.set("medical_urgency", state.medical_urgency);
    if (state.flood_severity) params.set("flood_severity", state.flood_severity);

    try {
      const res = await window.HachieAPI.get(`/api/sos/?${params.toString()}`);
      const data = res.data;
      const rows = data.results || [];

      totalMeta.textContent = `${data.total_count} matching report(s)`;
      const totalPages = Math.max(data.total_pages || 1, 1);
      pageInfo.textContent = `Page ${data.page} of ${totalPages} · ${data.total_count} total record(s)`;
      prevBtn.disabled = !data.has_previous;
      nextBtn.disabled = !data.has_next;

      if (rows.length === 0) {
        window.HachieUI.renderState(container, {
          type: "empty",
          title: "No SOS reports match your filters",
          message: "Try adjusting your search query or clearing active filters.",
        });
        return;
      }

      container.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Reporter</th>
              <th>Location</th>
              <th>Headcount</th>
              <th>Urgency</th>
              <th>Flood</th>
              <th>Priority</th>
              <th>Validation</th>
              <th>Status</th>
              <th>Reported</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map((r) => {
                const vuln = (r.children_count || 0) + (r.elderly_count || 0) + (r.disabled_count || 0);
                return `
                  <tr>
                    <td class="font-mono"><a href="/sos/${r.id}/"><strong>#${r.id}</strong></a></td>
                    <td>${esc(r.reporter_name || "Unknown")}</td>
                    <td>
                      <a href="/sos/${r.id}/"><strong>${esc(r.location_name)}</strong></a>
                      <div class="text-xs text-muted font-mono">${Number(r.latitude).toFixed(4)}, ${Number(r.longitude).toFixed(4)}</div>
                    </td>
                    <td>
                      <strong>${r.stranded_count}</strong>
                      ${vuln > 0 ? `<div class="text-xs text-muted">${vuln} vulnerable</div>` : ""}
                    </td>
                    <td>${fmt.urgencyBadge(r.urgency, r.medical_urgency)}</td>
                    <td>${fmt.severityBadge(r.flood_severity)}</td>
                    <td>${fmt.scoreChip(r.priority_score)}</td>
                    <td>${fmt.flagBadges(r.validation_flags)}</td>
                    <td>${fmt.statusBadge(r.status)}</td>
                    <td class="text-xs text-muted" style="white-space:nowrap;">${fmt.formatDateTime(r.reported_at)}</td>
                    <td>
                      <a href="/sos/${r.id}/" class="btn btn--secondary btn--sm">Details</a>
                    </td>
                  </tr>
                `;
              })
              .join("")}
          </tbody>
        </table>
      `;
    } catch (err) {
      totalMeta.textContent = "Error";
      pageInfo.textContent = "—";
      prevBtn.disabled = true;
      nextBtn.disabled = true;
      window.HachieUI.renderState(container, {
        type: "error",
        title: "Failed to load SOS requests",
        message: err.message || "Please try refreshing the page.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    readStateFromUrl();
    syncFormFromState();

    document.getElementById("sos-filter-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.q = document.getElementById("filter-q").value.trim();
      state.status = document.getElementById("filter-status").value;
      state.medical_urgency = document.getElementById("filter-medical").value;
      state.flood_severity = document.getElementById("filter-severity").value;
      state.sort = document.getElementById("filter-sort").value;
      state.page = 1;
      syncUrlFromState();
      loadSosList();
    });

    document.getElementById("filter-reset-btn").addEventListener("click", () => {
      state.q = "";
      state.status = "";
      state.medical_urgency = "";
      state.flood_severity = "";
      state.sort = "priority";
      state.page = 1;
      syncFormFromState();
      syncUrlFromState();
      loadSosList();
    });

    document.getElementById("sos-prev-btn").addEventListener("click", () => {
      if (state.page > 1) {
        state.page -= 1;
        syncUrlFromState();
        loadSosList();
      }
    });

    document.getElementById("sos-next-btn").addEventListener("click", () => {
      state.page += 1;
      syncUrlFromState();
      loadSosList();
    });

    document.getElementById("sos-refresh-btn").addEventListener("click", loadSosList);

    loadSosList();
  });
})();
