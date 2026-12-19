/* SOS Details — Full report, validation flags, explainable score, duplicates, assignments. */
(function () {
  "use strict";

  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  const FACTOR_ORDER = [
    ["urgency", "Urgency / Medical Need", "danger"],
    ["vulnerability", "Vulnerability", "accent"],
    ["headcount", "Stranded Headcount", "navy"],
    ["severity", "Flood Severity", "warning"],
    ["wait_time", "Waiting Time", "info"],
    ["confidence", "Report Confidence", "success"],
  ];

  function renderFactorsTable(breakdown) {
    return `
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Factor</th>
              <th>Normalized (0–1)</th>
              <th>Weight</th>
              <th>Contribution</th>
              <th style="min-width:140px;">Impact</th>
            </tr>
          </thead>
          <tbody>
            ${FACTOR_ORDER.map(([key, label, variant]) => {
              const item = (breakdown && breakdown[key]) || {};
              const norm = Number(item.normalized_value || 0);
              const weight = Number(item.weight || 0);
              const contrib = Number(item.contribution || 0);
              const maxPts = weight * 100;
              const pct = maxPts > 0 ? Math.min(100, Math.round((contrib / maxPts) * 100)) : 0;
              const barClass = variant === "info" ? "" : `bar-fill--${variant}`;
              return `
                <tr>
                  <td><strong>${esc(label)}</strong></td>
                  <td class="font-mono">${norm.toFixed(4)}</td>
                  <td class="font-mono">${(weight * 100).toFixed(0)}%</td>
                  <td class="font-mono"><strong>+${contrib.toFixed(2)}</strong> / ${maxPts.toFixed(0)}</td>
                  <td>
                    <div class="bar-track" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(label)} contribution">
                      <div class="bar-fill ${barClass}" style="width:${pct}%;"></div>
                    </div>
                  </td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderDuplicatesCard(report) {
    const dupOf = report.duplicate_of;
    const dupChildren = report.possible_duplicates || [];
    if (!dupOf && dupChildren.length === 0) return "";

    return `
      <section class="card">
        <div class="card__header">
          <div>
            <h2 class="card__title">Duplicate Relationships</h2>
            <p class="card__subtitle">Linked reports are preserved for human coordinator review.</p>
          </div>
          <span class="badge badge--warning">Review required</span>
        </div>
        <div class="card__body stack" style="gap: 0.75rem;">
          ${
            dupOf
              ? `
            <div class="alert alert--warning">
              <div>
                Possible duplicate of
                <a href="/sos/${dupOf.id}/" style="font-weight:700;text-decoration:underline;">
                  SOS #${dupOf.id} · ${esc(dupOf.location_name)}
                </a>
                (${esc(dupOf.status)}, reported ${fmt.formatDateTime(dupOf.reported_at)}).
              </div>
            </div>
          `
              : ""
          }
          ${
            dupChildren.length > 0
              ? `
            <div>
              <div class="kv-item__label" style="margin-bottom:0.4rem;">Other reports linked as possible duplicates of this SOS</div>
              <ul class="feed-list">
                ${dupChildren
                  .map(
                    (d) => `
                  <li class="feed-item">
                    <div>
                      <a href="/sos/${d.id}/" class="feed-item__title">#${d.id} · ${esc(d.location_name)}</a>
                      <div class="feed-item__meta">Reported ${fmt.formatDateTime(d.reported_at)}</div>
                    </div>
                    <div class="row" style="gap:0.35rem;">
                      ${fmt.scoreChip(d.priority_score)}
                      ${fmt.statusBadge(d.status)}
                    </div>
                  </li>
                `
                  )
                  .join("")}
              </ul>
            </div>
          `
              : ""
          }
        </div>
      </section>
    `;
  }

  function renderAssignmentsCard(report) {
    if (!Array.isArray(report.assignments)) return "";
    if (report.assignments.length === 0) {
      return `
        <section class="card">
          <div class="card__header">
            <div>
              <h2 class="card__title">Assignment Information</h2>
              <p class="card__subtitle">Rescue unit proposals and dispatch history for this SOS.</p>
            </div>
          </div>
          <div class="card__body">
            <div class="state-panel state-panel--empty" style="padding: 1.5rem 1rem;">
              <h3 class="state-panel__title">No assignments yet</h3>
              <p class="state-panel__message">No rescue unit has been proposed or confirmed for this SOS request yet.</p>
            </div>
          </div>
        </section>
      `;
    }

    return `
      <section class="card">
        <div class="card__header">
          <div>
            <h2 class="card__title">Assignment Information</h2>
            <p class="card__subtitle">Proposals, confirmations, and status updates linked to this SOS.</p>
          </div>
          <a href="/assignments/" class="btn btn--secondary btn--sm">Manage Assignments</a>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Rescue Unit</th>
                <th>Status</th>
                <th>Risk Cost</th>
                <th>Baseline (km)</th>
                <th>Max Depth (cm)</th>
                <th>Dispatcher</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              ${report.assignments
                .map(
                  (a) => `
                <tr>
                  <td class="font-mono"><a href="/assignments/${a.id}/"><strong>#${a.id}</strong></a></td>
                  <td>
                    <a href="/units/${a.unit_id}/"><strong>${esc(a.unit_name)}</strong></a>
                    <div class="text-xs text-muted">${esc(a.unit_type)} · cap ${a.unit_capacity}</div>
                    ${
                      a.override_reason
                        ? `<div class="text-xs text-muted">Override: ${esc(a.override_reason)}</div>`
                        : ""
                    }
                  </td>
                  <td>${fmt.statusBadge(a.status)}</td>
                  <td class="font-mono">${a.route_cost != null ? Number(a.route_cost).toFixed(2) : "—"}</td>
                  <td class="font-mono">${a.baseline_cost != null ? Number(a.baseline_cost).toFixed(2) : "—"}</td>
                  <td class="font-mono">${a.max_route_depth_cm != null ? Number(a.max_route_depth_cm).toFixed(1) : "—"}</td>
                  <td>${esc(a.assigned_by || "—")}</td>
                  <td class="text-xs text-muted">${fmt.formatDateTime(a.updated_at)}</td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </section>
    `;
  }

  function renderFieldReportsCard(report) {
    if (!Array.isArray(report.field_reports) || report.field_reports.length === 0) return "";
    return `
      <section class="card">
        <div class="card__header">
          <div>
            <h2 class="card__title">Linked Field Reports</h2>
            <p class="card__subtitle">Volunteer field observations referencing this SOS.</p>
          </div>
        </div>
        <div class="card__body">
          <ul class="feed-list">
            ${report.field_reports
              .map(
                (fr) => `
              <li class="feed-item">
                <div>
                  <div class="feed-item__title">${esc(fr.report_type.replace(/_/g, " "))} · ${esc(fr.location_name)}</div>
                  <div class="feed-item__meta">
                    ${fr.estimated_water_depth_cm != null ? `Depth: ${fr.estimated_water_depth_cm} cm · ` : ""}
                    ${fr.road_blocked ? "Road blocked · " : ""}
                    ${fr.notes ? esc(fr.notes) + " · " : ""}
                    by ${esc(fr.submitted_by || "Unknown")}
                  </div>
                </div>
                <span class="text-xs text-muted" style="white-space:nowrap;">${fmt.formatDateTime(fr.created_at)}</span>
              </li>
            `
              )
              .join("")}
          </ul>
        </div>
      </section>
    `;
  }

  async function loadDetail() {
    const root = document.getElementById("sos-detail-root");
    const sosId = root.dataset.sosId;
    const stateEl = document.getElementById("detail-state");
    const contentEl = document.getElementById("detail-content");
    const refreshBtn = document.getElementById("detail-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Loading...");
    if (contentEl.hidden) {
      window.HachieUI.renderState(stateEl, {
        type: "loading",
        title: `Loading SOS #${sosId}...`,
        message: "Retrieving report details and priority score explanation.",
      });
    }

    try {
      const res = await window.HachieAPI.get(`/api/sos/${sosId}/`);
      const r = res.data.report;
      const exp = r.priority_explanation || {};
      const phoneHtml = r.phone_redacted
        ? '<span class="text-muted">Redacted for your role</span>'
        : esc(r.reporter_phone || "Not provided");

      const reasons = exp.reasons || [];
      const warnings = exp.warnings || [];

      contentEl.innerHTML = `
        ${
          r.status === "FLAGGED"
            ? `
          <div class="alert alert--warning" role="alert">
            <div>
              <strong>Flagged for Human Review.</strong>
              This report has validation flags that must be reviewed before dispatch confirmation.
              Reports are never silently discarded.
            </div>
          </div>
        `
            : ""
        }

        <div class="detail-grid">
          <!-- Explainable Priority Score -->
          <section class="card">
            <div class="card__header">
              <div>
                <h2 class="card__title">Explainable Priority Score</h2>
                <p class="card__subtitle">Transparent factor-by-factor breakdown (weights sum to 100%).</p>
              </div>
              ${fmt.statusBadge(r.status)}
            </div>
            <div class="card__body stack" style="gap: 1.25rem;">
              <div class="score-hero">
                <div>
                  <span class="score-hero__number">${Number(r.priority_score || 0).toFixed(2)}</span>
                  <span class="score-hero__denom"> / 100</span>
                </div>
                <div>
                  <div class="row" style="gap:0.4rem;">
                    <span class="badge badge--accent">${esc(exp.tier || fmt.scoreTier(r.priority_score).toUpperCase())}</span>
                    ${r.medical_urgency ? '<span class="badge badge--danger">Medical Emergency</span>' : ""}
                  </div>
                  <p class="score-hero__summary">${esc(exp.summary || "No explanation available.")}</p>
                </div>
              </div>

              ${
                reasons.length > 0
                  ? `
                <div>
                  <div class="kv-item__label" style="margin-bottom:0.4rem;">Why it scored this way</div>
                  <ul class="explain-list">
                    ${reasons.map((item) => `<li>${esc(item)}</li>`).join("")}
                  </ul>
                </div>
              `
                  : ""
              }

              ${
                warnings.length > 0
                  ? `
                <div class="alert alert--warning">
                  <div>
                    <strong style="display:block;margin-bottom:0.25rem;">Review Warnings</strong>
                    <ul class="explain-list" style="color:inherit;">
                      ${warnings.map((w) => `<li>${esc(w)}</li>`).join("")}
                    </ul>
                  </div>
                </div>
              `
                  : ""
              }

              ${renderFactorsTable(r.score_breakdown)}
            </div>
          </section>

          <!-- Full Report Metadata -->
          <section class="card">
            <div class="card__header">
              <div>
                <h2 class="card__title">SOS #${r.id} Information</h2>
                <p class="card__subtitle">${esc(r.location_name)}</p>
              </div>
              ${r.is_verified ? '<span class="badge badge--success">Verified</span>' : '<span class="badge badge--neutral">Unverified</span>'}
            </div>
            <div class="card__body stack" style="gap: 1.25rem;">
              <div class="kv-grid">
                <div class="kv-item">
                  <div class="kv-item__label">Reporter</div>
                  <div class="kv-item__value">${esc(r.reporter_name || "Unknown")}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Reporter Phone</div>
                  <div class="kv-item__value font-mono">${phoneHtml}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Coordinates</div>
                  <div class="kv-item__value font-mono">${Number(r.latitude).toFixed(5)}, ${Number(r.longitude).toFixed(5)}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Completeness</div>
                  <div class="kv-item__value">${r.is_complete ? '<span class="badge badge--success">Complete</span>' : '<span class="badge badge--danger">Incomplete</span>'}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Stranded People</div>
                  <div class="kv-item__value">${r.stranded_count}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Vulnerable Counts</div>
                  <div class="kv-item__value">${r.children_count} children · ${r.elderly_count} elderly · ${r.disabled_count} disabled</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Urgency</div>
                  <div class="kv-item__value">${fmt.urgencyBadge(r.urgency, r.medical_urgency)}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Flood Severity</div>
                  <div class="kv-item__value">${fmt.severityBadge(r.flood_severity)}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Confidence Score</div>
                  <div class="kv-item__value font-mono">${Number(r.confidence_score || 0).toFixed(2)}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Reported At</div>
                  <div class="kv-item__value">${fmt.formatDateTime(r.reported_at)}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Created At</div>
                  <div class="kv-item__value">${fmt.formatDateTime(r.created_at)}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Last Updated</div>
                  <div class="kv-item__value">${fmt.formatDateTime(r.updated_at)}</div>
                </div>
              </div>

              <div>
                <div class="kv-item__label" style="margin-bottom:0.4rem;">Validation Flags</div>
                ${fmt.flagBadges(r.validation_flags)}
              </div>
            </div>
          </section>
        </div>

        ${renderDuplicatesCard(r)}
        ${renderAssignmentsCard(r)}
        ${renderFieldReportsCard(r)}
      `;

      stateEl.innerHTML = "";
      contentEl.hidden = false;
    } catch (err) {
      contentEl.hidden = true;
      window.HachieUI.renderState(stateEl, {
        type: "error",
        title: "Could not load SOS details",
        message: err.message || "Unexpected error while retrieving report.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("detail-refresh-btn").addEventListener("click", loadDetail);
    loadDetail();
  });
})();
