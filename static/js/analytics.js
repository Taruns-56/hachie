/* Operational Analytics — Live charts and breakdowns from GET /api/analytics/. */
(function () {
  "use strict";

  const esc = (v) => window.HachieUI.escapeHtml(v);

  function renderBars(container, items, total) {
    const safeTotal = Math.max(total || 0, 1);
    container.innerHTML = items
      .map((item) => {
        const pct = Math.round((item.count / safeTotal) * 100);
        return `
          <div class="bar-item">
            <div class="bar-item__head">
              <span class="bar-item__label">${esc(item.label)}</span>
              <span class="bar-item__value">${item.count} (${pct}%)</span>
            </div>
            <div class="bar-track" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(item.label)}">
              <div class="bar-fill bar-fill--${esc(item.variant || "navy")}" style="width:${pct}%;"></div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  async function loadAnalytics() {
    const stateEl = document.getElementById("analytics-state");
    const contentEl = document.getElementById("analytics-content");
    const updatedBadge = document.getElementById("analytics-updated-badge");
    const refreshBtn = document.getElementById("analytics-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Refreshing...");
    if (contentEl.hidden) {
      window.HachieUI.renderState(stateEl, {
        type: "loading",
        title: "Calculating live analytics...",
        message: "Aggregating SOS, unit, assignment, hazard, and field-report data.",
      });
    }

    try {
      const res = await window.HachieAPI.get("/api/analytics/");
      const data = res.data;
      const s = data.summary;

      document.getElementById("an-total-sos").textContent = s.total_sos;
      document.getElementById("an-sos-meta").textContent =
        `${s.critical_sos} critical · ${s.flagged_sos} flagged · avg score ${Number(s.average_priority_score).toFixed(1)}`;
      document.getElementById("an-avg-wait").textContent = `${Number(s.average_wait_hours).toFixed(2)}h`;
      document.getElementById("an-utilization").textContent = `${Number(s.unit_utilization_pct).toFixed(1)}%`;
      document.getElementById("an-units-meta").textContent =
        `${s.busy_units} busy · ${s.available_units} available · ${s.offline_units} offline`;
      document.getElementById("an-completion").textContent = `${Number(s.completion_rate_pct).toFixed(1)}%`;
      document.getElementById("an-assign-meta").textContent =
        `${s.completed_assignments} completed · ${s.active_assignments} active`;
      document.getElementById("an-blocked-roads").textContent = s.blocked_roads;
      document.getElementById("an-hazards-meta").textContent = `${s.active_hazards} active flood hazards`;
      document.getElementById("an-field-reports").textContent = s.field_reports_count;

      // Age buckets (SOS trend)
      const buckets = (data.sos_trends && data.sos_trends.by_age_bucket) || [];
      renderBars(
        document.getElementById("an-age-bars"),
        buckets.map((b, i) => ({
          label: b.label,
          count: b.count,
          variant: ["success", "info", "warning", "accent", "danger"][i] || "navy",
        })),
        s.total_sos
      );

      // Priority distribution
      const pDist = data.priority_distribution || {};
      renderBars(
        document.getElementById("an-priority-bars"),
        [
          { label: "Critical (75–100)", count: pDist.critical_75_100 || 0, variant: "danger" },
          { label: "High (55–74.9)", count: pDist.high_55_74 || 0, variant: "accent" },
          { label: "Medium (35–54.9)", count: pDist.medium_35_54 || 0, variant: "warning" },
          { label: "Low (0–34.9)", count: pDist.low_0_34 || 0, variant: "success" },
        ],
        s.total_sos
      );

      // Flood severity
      const sev = data.flood_severity_distribution || {};
      renderBars(
        document.getElementById("an-severity-bars"),
        [
          { label: "EXTREME", count: sev.EXTREME || 0, variant: "danger" },
          { label: "HIGH", count: sev.HIGH || 0, variant: "accent" },
          { label: "MODERATE", count: sev.MODERATE || 0, variant: "warning" },
          { label: "LOW", count: sev.LOW || 0, variant: "success" },
        ],
        s.total_sos
      );

      // Flagged distribution
      const flagsBox = document.getElementById("an-flags-container");
      const flagEntries = Object.entries(data.flagged_distribution || {}).sort((a, b) => b[1] - a[1]);
      if (flagEntries.length === 0) {
        window.HachieUI.renderState(flagsBox, {
          type: "empty",
          title: "No validation flags present",
          message: "No reports currently carry quality or credibility flags.",
        });
      } else {
        flagsBox.innerHTML = '<div class="bar-list" id="an-flags-inner"></div>';
        renderBars(
          document.getElementById("an-flags-inner"),
          flagEntries.map(([flag, count]) => ({
            label: flag.replace(/_/g, " "),
            count,
            variant: ["incomplete", "possible_duplicate"].includes(flag) ? "danger" : "warning",
          })),
          s.total_sos
        );
      }

      // Assignments
      const aDist = data.assignment_status_distribution || {};
      const totalAssignments = Object.values(aDist).reduce((acc, v) => acc + v, 0);
      renderBars(
        document.getElementById("an-assignment-bars"),
        [
          { label: "PROPOSED", count: aDist.PROPOSED || 0, variant: "warning" },
          { label: "CONFIRMED", count: aDist.CONFIRMED || 0, variant: "info" },
          { label: "IN PROGRESS", count: aDist.IN_PROGRESS || 0, variant: "accent" },
          { label: "COMPLETED", count: aDist.COMPLETED || 0, variant: "success" },
          { label: "CANCELLED", count: aDist.CANCELLED || 0, variant: "navy" },
        ],
        totalAssignments
      );

      // By Date table
      const dateRows = (data.sos_trends && data.sos_trends.by_date) || [];
      const dateBox = document.getElementById("an-date-table-container");
      if (dateRows.length === 0) {
        window.HachieUI.renderState(dateBox, {
          type: "empty",
          title: "No dated SOS reports",
          message: "Daily volume counts will appear once reports are recorded.",
        });
      } else {
        dateBox.innerHTML = `
          <table class="data-table">
            <thead>
              <tr><th>Date</th><th>SOS Count</th></tr>
            </thead>
            <tbody>
              ${dateRows
                .map(
                  (r) => `
                <tr>
                  <td class="font-mono">${esc(r.date)}</td>
                  <td><strong>${r.count}</strong></td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        `;
      }

      stateEl.innerHTML = "";
      contentEl.hidden = false;
      updatedBadge.textContent = `Live Demo Data · Updated ${new Date().toLocaleTimeString()}`;
    } catch (err) {
      contentEl.hidden = true;
      updatedBadge.textContent = "Error";
      window.HachieUI.renderState(stateEl, {
        type: "error",
        title: "Could not load analytics",
        message: err.message || "Unexpected error loading analytics summary.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("analytics-refresh-btn").addEventListener("click", loadAnalytics);
    loadAnalytics();
  });
})();
