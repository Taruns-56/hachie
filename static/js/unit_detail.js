/* Rescue Unit Detail — Unit specs, active assignment, history, and Admin edit form. */
(function () {
  "use strict";

  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  async function loadUnitDetail() {
    const root = document.getElementById("unit-detail-root");
    const unitId = root.dataset.unitId;
    const canManage = root.dataset.canManageUnits === "true";
    const stateEl = document.getElementById("unit-detail-state");
    const contentEl = document.getElementById("unit-detail-content");
    const refreshBtn = document.getElementById("unit-detail-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Loading...");
    if (contentEl.hidden) {
      window.HachieUI.renderState(stateEl, {
        type: "loading",
        title: `Loading Rescue Unit #${unitId}...`,
        message: "Fetching specifications and assignment status.",
      });
    }

    try {
      const res = await window.HachieAPI.get(`/api/units/${unitId}/`);
      const u = res.data.unit;
      const depthText =
        u.max_depth_cm == null
          ? "No configured depth limit (can traverse flooded segments)"
          : `${u.max_depth_cm} cm maximum water depth`;

      const activeAssign = u.current_assignment;
      const recent = u.recent_assignments || [];
      const history = u.history || [];

      const adminFormHtml = canManage
        ? `
          <section class="card">
            <div class="card__header">
              <div>
                <h2 class="card__title">Administrator Unit Configuration</h2>
                <p class="card__subtitle">Active missions lock unsafe edits (status, deactivation, type change, or under-sizing).</p>
              </div>
              <span class="badge badge--accent">Admin Control</span>
            </div>
            <div class="card__body">
              ${
                u.has_active_assignment
                  ? `<div class="alert alert--warning" style="margin-bottom:1rem;">
                       <div>
                         <strong>Active Assignment #${activeAssign.id} (${esc(activeAssign.status)})</strong> locks unit status,
                         active flag, vehicle type, and capacity/depth reductions below mission requirements.
                       </div>
                     </div>`
                  : ""
              }
              <div id="edit-unit-alert" class="alert alert--danger" role="alert" hidden style="margin-bottom:1rem;"></div>
              <form id="edit-unit-form" class="form-stack" novalidate>
                <div class="form-grid-2">
                  <div class="form-group">
                    <label for="edit-unit-name" class="form-label">Unit name</label>
                    <input type="text" id="edit-unit-name" class="form-control" maxlength="120" value="${esc(u.name)}" required>
                  </div>
                  <div class="form-group">
                    <label for="edit-unit-type" class="form-label">Vehicle type</label>
                    <select id="edit-unit-type" class="form-control" ${u.has_active_assignment ? "disabled" : ""}>
                      <option value="BOAT"${u.unit_type === "BOAT" ? " selected" : ""}>Rescue boat (BOAT)</option>
                      <option value="TRUCK"${u.unit_type === "TRUCK" ? " selected" : ""}>Rescue truck (TRUCK)</option>
                    </select>
                  </div>
                </div>
                <div class="form-grid-2">
                  <div class="form-group">
                    <label for="edit-unit-lat" class="form-label">Latitude</label>
                    <input type="number" step="any" id="edit-unit-lat" class="form-control" value="${u.latitude}" required>
                  </div>
                  <div class="form-group">
                    <label for="edit-unit-lon" class="form-label">Longitude</label>
                    <input type="number" step="any" id="edit-unit-lon" class="form-control" value="${u.longitude}" required>
                  </div>
                </div>
                <div class="form-grid-3">
                  <div class="form-group">
                    <label for="edit-unit-capacity" class="form-label">Capacity</label>
                    <input type="number" min="1" max="1000" id="edit-unit-capacity" class="form-control" value="${u.capacity}" required>
                  </div>
                  <div class="form-group">
                    <label for="edit-unit-depth" class="form-label">Max depth (cm)</label>
                    <input type="number" min="0" step="any" id="edit-unit-depth" class="form-control" value="${u.max_depth_cm != null ? u.max_depth_cm : ""}" placeholder="Blank = no limit">
                  </div>
                  <div class="form-group">
                    <label for="edit-unit-status" class="form-label">Availability status</label>
                    <select id="edit-unit-status" class="form-control" ${u.has_active_assignment ? "disabled" : ""}>
                      <option value="AVAILABLE"${u.status === "AVAILABLE" ? " selected" : ""}>AVAILABLE</option>
                      <option value="OFFLINE"${u.status === "OFFLINE" ? " selected" : ""}>OFFLINE</option>
                      ${u.status === "BUSY" ? '<option value="BUSY" selected>BUSY (Mission active)</option>' : ""}
                    </select>
                  </div>
                </div>
                <label class="row" style="gap:0.5rem;width:fit-content;cursor:pointer;">
                  <input type="checkbox" id="edit-unit-active" ${u.is_active ? "checked" : ""} ${u.has_active_assignment ? "disabled" : ""} style="width:16px;height:16px;accent-color:var(--color-accent);">
                  <span class="text-sm"><strong>Unit active</strong> (eligible to appear in operations &amp; routing)</span>
                </label>
                <div class="row" style="justify-content:flex-end;">
                  <button type="submit" id="save-unit-btn" class="btn btn--primary">Save Unit Changes</button>
                </div>
              </form>
            </div>
          </section>
        `
        : "";

      const recentAssignHtml = Array.isArray(u.recent_assignments)
        ? `
          <section class="card">
            <div class="card__header">
              <div>
                <h2 class="card__title">Recent Assignments</h2>
                <p class="card__subtitle">Missions and proposals involving this rescue unit.</p>
              </div>
              <a href="/assignments/?unit_id=${u.id}" class="btn btn--secondary btn--sm">Filter in Assignments</a>
            </div>
            ${
              recent.length === 0
                ? `<div class="card__body"><div class="state-panel state-panel--empty" style="padding:1.25rem;">
                     <h3 class="state-panel__title">No assignments recorded</h3>
                     <p class="state-panel__message">This rescue unit has no assignment history yet.</p>
                   </div></div>`
                : `<div class="table-wrap"><table class="data-table">
                     <thead><tr><th>ID</th><th>SOS</th><th>Status</th><th>Risk Cost</th><th>Updated</th><th>Action</th></tr></thead>
                     <tbody>
                       ${recent
                         .map(
                           (a) => `
                         <tr>
                           <td class="font-mono"><a href="/assignments/${a.id}/">#${a.id}</a></td>
                           <td><a href="/sos/${a.sos_id}/">#${a.sos_id} · ${esc(a.sos_location)}</a></td>
                           <td>${fmt.statusBadge(a.status)}</td>
                           <td class="font-mono">${a.route_cost != null ? Number(a.route_cost).toFixed(2) : "—"}</td>
                           <td class="text-xs text-muted">${fmt.formatDateTime(a.updated_at)}</td>
                           <td><a href="/assignments/${a.id}/" class="btn btn--secondary btn--sm">Inspect</a></td>
                         </tr>
                       `
                         )
                         .join("")}
                     </tbody>
                   </table></div>`
            }
          </section>
        `
        : "";

      const historyHtml = Array.isArray(u.history)
        ? `
          <section class="card">
            <div class="card__header">
              <div>
                <h2 class="card__title">Unit Audit History</h2>
                <p class="card__subtitle">Recorded configuration and status changes.</p>
              </div>
            </div>
            <div class="card__body">
              ${
                history.length === 0
                  ? '<p class="text-sm text-muted">No unit configuration events logged yet.</p>'
                  : `<ul class="timeline-list">${history
                      .map(
                        (h) => `
                      <li class="timeline-item">
                        <div class="timeline-item__title">${esc(h.action.replace(/_/g, " "))}</div>
                        <div class="timeline-item__meta">${esc(h.message)} · by ${esc(h.actor)} · ${fmt.formatDateTime(h.created_at)}</div>
                      </li>
                    `
                      )
                      .join("")}</ul>`
              }
            </div>
          </section>
        `
        : "";

      contentEl.innerHTML = `
        <section class="card">
          <div class="card__header">
            <div>
              <h2 class="card__title">${esc(u.name)}</h2>
              <p class="card__subtitle">Unit #${u.id} · ${esc(u.unit_type)}</p>
            </div>
            <div class="row" style="gap:0.4rem;">
              ${fmt.statusBadge(u.status)}
              ${u.is_active ? '<span class="badge badge--success">Active</span>' : '<span class="badge badge--danger">Inactive</span>'}
            </div>
          </div>
          <div class="card__body stack" style="gap: 1rem;">
            <div class="kv-grid">
              <div class="kv-item">
                <div class="kv-item__label">Vehicle Type</div>
                <div class="kv-item__value">${esc(u.unit_type)}</div>
              </div>
              <div class="kv-item">
                <div class="kv-item__label">Passenger Capacity</div>
                <div class="kv-item__value">${u.capacity} stranded people</div>
              </div>
              <div class="kv-item">
                <div class="kv-item__label">Water-Depth Restriction</div>
                <div class="kv-item__value">${esc(depthText)}</div>
              </div>
              <div class="kv-item">
                <div class="kv-item__label">Current Location</div>
                <div class="kv-item__value font-mono">${Number(u.latitude).toFixed(5)}, ${Number(u.longitude).toFixed(5)}</div>
              </div>
            </div>

            ${
              activeAssign
                ? `<div class="alert alert--warning">
                     <div>
                       <strong>Currently Assigned:</strong> Assignment
                       <a href="/assignments/${activeAssign.id}/" style="font-weight:700;text-decoration:underline;">#${activeAssign.id} (${esc(activeAssign.status)})</a>
                       for <a href="/sos/${activeAssign.sos_id}/" style="font-weight:700;text-decoration:underline;">SOS #${activeAssign.sos_id} · ${esc(activeAssign.sos_location)}</a>.
                     </div>
                   </div>`
                : `<div class="alert alert--info">
                     <div>No active mission. Pending proposals targeting this unit: <strong>${u.open_proposals_count || 0}</strong>.</div>
                   </div>`
            }
          </div>
        </section>

        ${adminFormHtml}
        ${recentAssignHtml}
        ${historyHtml}
      `;

      const editForm = document.getElementById("edit-unit-form");
      if (editForm) {
        editForm.addEventListener("submit", async (e) => {
          e.preventDefault();
          const alertBox = document.getElementById("edit-unit-alert");
          const saveBtn = document.getElementById("save-unit-btn");
          alertBox.hidden = true;

          const depthVal = document.getElementById("edit-unit-depth").value.trim();
          const payload = {
            name: document.getElementById("edit-unit-name").value.trim(),
            latitude: Number(document.getElementById("edit-unit-lat").value),
            longitude: Number(document.getElementById("edit-unit-lon").value),
            capacity: parseInt(document.getElementById("edit-unit-capacity").value, 10),
            max_depth_cm: depthVal === "" ? null : Number(depthVal),
          };
          if (!u.has_active_assignment) {
            payload.unit_type = document.getElementById("edit-unit-type").value;
            payload.status = document.getElementById("edit-unit-status").value;
            payload.is_active = document.getElementById("edit-unit-active").checked;
          }

          window.HachieUI.setButtonLoading(saveBtn, true, "Saving...");
          try {
            await window.HachieAPI.post(`/api/units/${unitId}/`, payload);
            window.HachieUI.toast("Rescue unit updated successfully.", "success");
            loadUnitDetail();
          } catch (err) {
            window.HachieUI.setButtonLoading(saveBtn, false);
            alertBox.textContent = err.message || "Could not save rescue unit changes.";
            alertBox.hidden = false;
          }
        });
      }

      stateEl.innerHTML = "";
      contentEl.hidden = false;
    } catch (err) {
      contentEl.hidden = true;
      window.HachieUI.renderState(stateEl, {
        type: "error",
        title: "Could not load rescue unit",
        message: err.message || "Unexpected error loading rescue unit details.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("unit-detail-refresh-btn").addEventListener("click", loadUnitDetail);
    loadUnitDetail();
  });
})();
