/* Overview Dashboard — Live metrics from /api/analytics/ and /api/assignments/. */
(function () {
  "use strict";

  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  function renderBars(container, items, total) {
    const safeTotal = Math.max(total || 0, 1);
    container.innerHTML = items
      .map((item) => {
        const pct = Math.round((item.count / safeTotal) * 100);
        const labelHtml = item.href
          ? `<a href="${esc(item.href)}" class="bar-item__label">${esc(item.label)}</a>`
          : `<span class="bar-item__label">${esc(item.label)}</span>`;
        return `
          <div class="bar-item">
            <div class="bar-item__head">
              ${labelHtml}
              <span class="bar-item__value">${item.count} (${pct}%)</span>
            </div>
            <div class="bar-track" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(item.label)}">
              <div class="bar-fill bar-fill--${esc(item.variant)}" style="width: ${pct}%;"></div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderHighPriority(container, rows) {
    if (!rows || rows.length === 0) {
      window.HachieUI.renderState(container, {
        type: "empty",
        title: "No unresolved SOS reports",
        message: "All SOS reports are currently resolved or none have been submitted.",
      });
      return;
    }
    container.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>SOS</th>
            <th>Location</th>
            <th>People</th>
            <th>Urgency</th>
            <th>Score</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map(
              (r) => `
            <tr>
              <td class="font-mono"><a href="/sos/${r.id}/">#${r.id}</a></td>
              <td><a href="/sos/${r.id}/"><strong>${esc(r.location_name)}</strong></a></td>
              <td>${r.stranded_count}</td>
              <td>${fmt.urgencyBadge(r.urgency, r.medical_urgency)}</td>
              <td>${fmt.scoreChip(r.priority_score)}</td>
              <td>${fmt.statusBadge(r.status)}</td>
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
    `;
  }

  function renderAlerts(container, summary, flagDist) {
    const alerts = [];
    if (summary.flagged_sos > 0) {
      alerts.push({
        type: "warning",
        text: `${summary.flagged_sos} SOS report(s) are FLAGGED and require human review before dispatch.`,
        href: "/sos/?status=FLAGGED",
        linkText: "Review flagged",
      });
    }
    if (summary.blocked_roads > 0) {
      alerts.push({
        type: "danger",
        text: `${summary.blocked_roads} road segment(s) are marked blocked and excluded from recommended routes.`,
      });
    }
    if (summary.active_hazards > 0) {
      alerts.push({
        type: "info",
        text: `${summary.active_hazards} active flood hazard zone(s) are applying risk penalties during routing.`,
      });
    }
    if (summary.total_units > 0 && summary.available_units === 0) {
      alerts.push({
        type: "danger",
        text: "Zero rescue units are currently available. Review active assignments immediately.",
      });
    }
    const flagEntries = Object.entries(flagDist || {}).sort((a, b) => b[1] - a[1]);
    if (flagEntries.length > 0) {
      const summaryFlags = flagEntries
        .map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`)
        .join(" · ");
      alerts.push({
        type: "info",
        text: `Validation flag breakdown — ${summaryFlags}.`,
      });
    }

    if (alerts.length === 0) {
      window.HachieUI.renderState(container, {
        type: "success",
        title: "No active operational alerts",
        message: "No flagged reports, blocked roads, or hazard advisories detected.",
      });
      return;
    }

    container.innerHTML = `<div class="stack" style="gap: 0.65rem;">${alerts
      .map(
        (a) => `
      <div class="alert alert--${esc(a.type)}">
        <div>
          ${esc(a.text)}
          ${a.href ? ` <a href="${esc(a.href)}" style="font-weight:700;text-decoration:underline;">${esc(a.linkText)}</a>` : ""}
        </div>
      </div>
    `
      )
      .join("")}</div>`;
  }

  function renderRecentSos(container, rows) {
    if (!rows || rows.length === 0) {
      window.HachieUI.renderState(container, {
        type: "empty",
        title: "No SOS activity yet",
        message: "Submitted SOS requests will appear here.",
      });
      return;
    }
    container.innerHTML = `<ul class="feed-list">${rows
      .map(
        (s) => `
      <li class="feed-item">
        <div>
          <div class="feed-item__title">
            <a href="/sos/${s.id}/">#${s.id} · ${esc(s.location_name)}</a>
          </div>
          <div class="feed-item__meta">
            ${s.stranded_count} stranded · ${esc(s.flood_severity)} flood · ${fmt.formatRelativeTime(s.reported_at)}
          </div>
        </div>
        <div class="row" style="gap: 0.35rem; justify-content: flex-end;">
          ${fmt.scoreChip(s.priority_score)}
          ${fmt.statusBadge(s.status)}
        </div>
      </li>
    `
      )
      .join("")}</ul>`;
  }

  function renderRecentAssignments(container, rows) {
    if (!rows || rows.length === 0) {
      window.HachieUI.renderState(container, {
        type: "empty",
        title: "No assignments created yet",
        message: "Proposals and confirmed rescue assignments will appear here once dispatched.",
      });
      return;
    }
    container.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>SOS</th>
            <th>Unit</th>
            <th>Status</th>
            <th>Updated</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map(
              (a) => `
            <tr>
              <td class="font-mono"><a href="/assignments/${a.id}/"><strong>#${a.id}</strong></a></td>
              <td><a href="/sos/${a.sos_id}/">#${a.sos_id} · ${esc(a.sos_location)}</a></td>
              <td><a href="/units/${a.unit_id}/">${esc(a.unit_name)}</a></td>
              <td>${fmt.statusBadge(a.status)}</td>
              <td class="text-xs text-muted">${fmt.formatRelativeTime(a.updated_at)}</td>
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
    `;
  }

  function renderRecentActivity(container, logs) {
    if (!logs || logs.length === 0) {
      window.HachieUI.renderState(container, {
        type: "empty",
        title: "No audit activity recorded yet",
        message: "Submissions, assignment proposals, confirmations, and status transitions will be logged here.",
      });
      return;
    }
    container.innerHTML = `<ul class="feed-list">${logs
      .map(
        (log) => `
      <li class="feed-item">
        <div>
          <div class="feed-item__title">${esc(log.action.replace(/_/g, " "))}</div>
          <div class="feed-item__meta">
            ${esc(log.message)} · by <strong>${esc(log.actor)}</strong>
          </div>
        </div>
        <span class="text-xs text-muted" style="white-space:nowrap;">${fmt.formatRelativeTime(log.created_at)}</span>
      </li>
    `
      )
      .join("")}</ul>`;
  }

  async function loadDashboard() {
    const stateEl = document.getElementById("dashboard-state");
    const contentEl = document.getElementById("dashboard-content");
    const refreshBtn = document.getElementById("dashboard-refresh-btn");
    const updatedEl = document.getElementById("dashboard-updated-at");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Refreshing...");
    if (contentEl.hidden) {
      window.HachieUI.renderState(stateEl, {
        type: "loading",
        title: "Loading live operational metrics...",
        message: "Querying SOS queue, rescue units, assignments, and hazards.",
      });
    }

    try {
      const [analyticsRes, assignmentsRes] = await Promise.all([
        window.HachieAPI.get("/api/analytics/"),
        window.HachieAPI.get("/api/assignments/?page_size=5"),
      ]);

      const data = analyticsRes.data;
      const summary = data.summary;
      const assignments = (assignmentsRes.data && assignmentsRes.data.results) || [];

      document.getElementById("kpi-total-sos").textContent = summary.total_sos;
      document.getElementById("kpi-sos-breakdown").textContent =
        `${summary.pending_sos} pending · ${summary.verified_sos} verified · ${summary.resolved_sos} resolved`;

      document.getElementById("kpi-critical-sos").textContent = summary.critical_sos;
      document.getElementById("kpi-flagged-meta").textContent =
        `${summary.flagged_sos} flagged for review`;

      document.getElementById("kpi-available-units").textContent =
        `${summary.available_units} / ${summary.total_units}`;
      document.getElementById("kpi-units-meta").textContent =
        `${summary.busy_units} busy · ${summary.offline_units} offline (${summary.unit_utilization_pct}% utilized)`;

      document.getElementById("kpi-active-assignments").textContent = summary.active_assignments;
      document.getElementById("kpi-assignments-meta").textContent =
        `${summary.completed_assignments} completed · ${summary.completion_rate_pct}% completion`;

      document.getElementById("kpi-avg-priority").textContent =
        Number(summary.average_priority_score || 0).toFixed(1);
      document.getElementById("kpi-avg-wait").textContent =
        `${Number(summary.average_wait_hours || 0).toFixed(1)}h`;
      document.getElementById("kpi-hazards-meta").textContent =
        `${summary.active_hazards} hazards · ${summary.blocked_roads} blocked roads`;

      const pDist = data.priority_distribution || {};
      renderBars(
        document.getElementById("priority-bars"),
        [
          { label: "Critical (75–100)", count: pDist.critical_75_100 || 0, variant: "danger" },
          { label: "High (55–74.9)", count: pDist.high_55_74 || 0, variant: "accent" },
          { label: "Medium (35–54.9)", count: pDist.medium_35_54 || 0, variant: "warning" },
          { label: "Low (0–34.9)", count: pDist.low_0_34 || 0, variant: "success" },
        ],
        summary.total_sos
      );

      const sDist = data.sos_status_distribution || {};
      renderBars(
        document.getElementById("status-bars"),
        [
          { label: "Pending Review", count: sDist.PENDING || 0, variant: "navy", href: "/sos/?status=PENDING" },
          { label: "Verified", count: sDist.VERIFIED || 0, variant: "success", href: "/sos/?status=VERIFIED" },
          { label: "Flagged", count: sDist.FLAGGED || 0, variant: "danger", href: "/sos/?status=FLAGGED" },
          { label: "Assigned", count: sDist.ASSIGNED || 0, variant: "accent", href: "/sos/?status=ASSIGNED" },
          { label: "Resolved", count: sDist.RESOLVED || 0, variant: "success", href: "/sos/?status=RESOLVED" },
        ],
        summary.total_sos
      );

      renderHighPriority(document.getElementById("high-priority-container"), data.high_priority_sos);
      renderAlerts(document.getElementById("alerts-container"), summary, data.flagged_distribution);
      renderRecentSos(document.getElementById("recent-sos-container"), data.recent_sos);
      renderRecentAssignments(document.getElementById("recent-assignments-container"), assignments);
      renderRecentActivity(document.getElementById("recent-activity-container"), data.recent_activity);

      stateEl.innerHTML = "";
      contentEl.hidden = false;
      updatedEl.textContent = `Updated ${new Date().toLocaleTimeString()}`;
    } catch (err) {
      contentEl.hidden = true;
      window.HachieUI.renderState(stateEl, {
        type: "error",
        title: "Could not load overview metrics",
        message: err.message || "Unexpected error while loading dashboard data.",
      });
      updatedEl.textContent = "Load failed";
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const refreshBtn = document.getElementById("dashboard-refresh-btn");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", loadDashboard);
    }
    loadDashboard();
  });
})();
