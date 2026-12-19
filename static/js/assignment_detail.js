/* Assignment Detail — Route comparison, mini-map preview, lifecycle controls, audit timeline. */
(function () {
  "use strict";

  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  function renderMiniRouteMap(a) {
    const mapEl = document.getElementById("assignment-mini-map");
    if (!mapEl) return;
    if (typeof window.L === "undefined") {
      window.HachieUI.renderState(mapEl, {
        type: "empty",
        title: "Map preview unavailable offline",
        message: "Use the route node sequence below or open the Flood Map when online.",
      });
      return;
    }

    const L = window.L;
    const pts = [];
    const map = L.map("assignment-mini-map", { zoomControl: true });
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap",
    }).addTo(map);

    if (Array.isArray(a.baseline_route) && a.baseline_route.length >= 2) {
      const baseLatLng = a.baseline_route.map((n) => [n.latitude, n.longitude]);
      baseLatLng.forEach((p) => pts.push(p));
      L.polyline(baseLatLng, {
        color: "#D96B35",
        weight: 4,
        opacity: 0.9,
        dashArray: "8, 8",
      })
        .bindPopup("Baseline shortest path")
        .addTo(map);
    }

    if (Array.isArray(a.route) && a.route.length >= 2) {
      const recLatLng = a.route.map((n) => [n.latitude, n.longitude]);
      recLatLng.forEach((p) => pts.push(p));
      L.polyline(recLatLng, { color: "#0B1728", weight: 8, opacity: 0.7 }).addTo(map);
      L.polyline(recLatLng, { color: "#2E8B67", weight: 4.5, opacity: 0.95 })
        .bindPopup("Recommended risk-aware route")
        .addTo(map);

      const first = a.route[0];
      const last = a.route[a.route.length - 1];
      L.circleMarker([first.latitude, first.longitude], {
        radius: 6,
        color: "#FFFFFF",
        fillColor: "#14263D",
        fillOpacity: 1,
        weight: 2,
      })
        .bindPopup(`Start: ${esc(first.name)}`)
        .addTo(map);
      L.circleMarker([last.latitude, last.longitude], {
        radius: 6,
        color: "#FFFFFF",
        fillColor: "#2E8B67",
        fillOpacity: 1,
        weight: 2,
      })
        .bindPopup(`Destination: ${esc(last.name)}`)
        .addTo(map);
    }

    if (pts.length > 0) {
      map.fitBounds(L.latLngBounds(pts), { padding: [26, 26] });
    } else if (a.unit && a.sos) {
      map.fitBounds(
        L.latLngBounds([
          [a.unit.latitude, a.unit.longitude],
          [a.sos.latitude, a.sos.longitude],
        ]),
        { padding: [26, 26] }
      );
    }
  }

  function promptCancelModal() {
    const modal = document.getElementById("detail-cancel-modal");
    if (!modal) return Promise.resolve(null);
    const input = document.getElementById("detail-cancel-reason");
    const errEl = document.getElementById("detail-cancel-error");
    const form = document.getElementById("detail-cancel-form");
    const closeBtns = [
      document.getElementById("detail-cancel-x"),
      document.getElementById("detail-cancel-close"),
    ];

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
          errEl.textContent = "Cancellation reason is required.";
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

  async function loadAssignmentDetail() {
    const root = document.getElementById("assignment-detail-root");
    const id = root.dataset.assignmentId;
    const canManage = root.dataset.canManage === "true";
    const stateEl = document.getElementById("assignment-detail-state");
    const contentEl = document.getElementById("assignment-detail-content");
    const refreshBtn = document.getElementById("assignment-detail-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Loading...");
    if (contentEl.hidden) {
      window.HachieUI.renderState(stateEl, {
        type: "loading",
        title: `Loading Assignment #${id}...`,
        message: "Fetching SOS, rescue unit, route metrics, and audit timeline.",
      });
    }

    try {
      const res = await window.HachieAPI.get(`/api/assignments/${id}/`);
      const a = res.data.assignment;
      const sos = a.sos || {};
      const unit = a.unit || {};
      const history = a.history || [];

      let controlsHtml = "";
      if (canManage) {
        const btns = [];
        if (a.status === "PROPOSED") {
          btns.push(
            `<button type="button" class="btn btn--primary" id="detail-confirm-btn">Confirm Dispatch</button>`
          );
          btns.push(
            `<button type="button" class="btn btn--secondary" id="detail-cancel-btn">Cancel Proposal</button>`
          );
        } else if (a.status === "CONFIRMED") {
          btns.push(
            `<button type="button" class="btn btn--navy" data-status-target="IN_PROGRESS">Start Rescue (In Progress)</button>`
          );
          btns.push(
            `<button type="button" class="btn btn--danger" id="detail-cancel-btn">Cancel Assignment</button>`
          );
        } else if (a.status === "IN_PROGRESS") {
          btns.push(
            `<button type="button" class="btn btn--primary" data-status-target="COMPLETED">Mark Completed</button>`
          );
          btns.push(
            `<button type="button" class="btn btn--danger" id="detail-cancel-btn">Cancel Assignment</button>`
          );
        }
        if (btns.length > 0) {
          controlsHtml = `<div class="action-cluster">${btns.join("")}</div>`;
        }
      } else if (a.status === "PROPOSED") {
        controlsHtml =
          '<span class="badge badge--warning">Awaiting Dispatcher Confirmation</span>';
      }

      const routeNodeNames =
        Array.isArray(a.route) && a.route.length > 0
          ? a.route.map((n) => esc(n.name)).join(" &rarr; ")
          : "No node coordinates recorded";

      const detourStr =
        a.detour_km != null
          ? `${a.detour_km > 0 ? "+" : ""}${Number(a.detour_km).toFixed(3)} km`
          : "—";

      contentEl.innerHTML = `
        <div class="alert alert--warning" role="note">
          <div>
            <strong>Route Recommendation Notice:</strong>
            ${esc(
              a.route_disclaimer ||
                "Recommended synthetic route — requires human verification and is not guaranteed safe."
            )}
          </div>
        </div>

        <!-- Header & Dispatcher Controls -->
        <section class="card">
          <div class="card__header">
            <div>
              <h2 class="card__title">Assignment #${a.id} · ${esc(a.status.replace(/_/g, " "))}</h2>
              <p class="card__subtitle">
                ${
                  a.status === "PROPOSED"
                    ? "Proposal only — rescue unit is not committed until a Dispatcher confirms."
                    : `Managed by ${esc(a.assigned_by || "—")} · Last updated ${fmt.formatDateTime(a.updated_at)}`
                }
              </p>
            </div>
            <div class="row" style="gap:0.4rem;">
              ${fmt.statusBadge(a.status)}
              ${a.is_override ? '<span class="badge badge--warning">Human Override</span>' : ""}
            </div>
          </div>
          <div class="card__body stack" style="gap:1rem;">
            ${
              controlsHtml
                ? `<div class="row" style="justify-content:space-between;">
                     <span class="text-sm text-secondary">Lifecycle actions:</span>
                     ${controlsHtml}
                   </div>`
                : ""
            }
            ${
              a.is_override || a.override_reason || a.override_note
                ? `<div class="alert alert--info">
                     <div>
                       ${
                         a.recommended_unit_name
                           ? `<div><strong>Top Automated Recommendation:</strong> ${esc(a.recommended_unit_name)} (Selected: ${esc(a.unit_name)})</div>`
                           : ""
                       }
                       ${a.override_reason ? `<div><strong>Override Reason:</strong> ${esc(a.override_reason)}</div>` : ""}
                       ${a.override_note ? `<div><strong>Dispatcher Notes:</strong> ${esc(a.override_note)}</div>` : ""}
                     </div>
                   </div>`
                : ""
            }
          </div>
        </section>

        <!-- Route & Baseline Comparison + Map Preview -->
        <section class="card">
          <div class="card__header">
            <div>
              <h2 class="card__title">Recommended Route vs. Baseline Shortest Path</h2>
              <p class="card__subtitle">Calculated from synthetic road and flood-depth data.</p>
            </div>
            <a href="/map/?sos_id=${a.sos_id}" class="btn btn--navy btn--sm">Open in Live Flood Map</a>
          </div>
          <div class="card__body stack" style="gap:1rem;">
            <div class="route-metrics-grid">
              <div class="metric-box">
                <div class="metric-box__label">Recommended Distance</div>
                <div class="metric-box__value">${a.route_distance_km != null ? Number(a.route_distance_km).toFixed(3) + " km" : "—"}</div>
              </div>
              <div class="metric-box">
                <div class="metric-box__label">Baseline Shortest Distance</div>
                <div class="metric-box__value">${a.baseline_cost != null ? Number(a.baseline_cost).toFixed(3) + " km" : "—"}</div>
              </div>
              <div class="metric-box">
                <div class="metric-box__label">Detour vs. Baseline</div>
                <div class="metric-box__value">${detourStr}</div>
              </div>
              <div class="metric-box">
                <div class="metric-box__label">Synthetic Risk Cost</div>
                <div class="metric-box__value">${a.route_cost != null ? Number(a.route_cost).toFixed(3) : "—"}</div>
              </div>
              <div class="metric-box">
                <div class="metric-box__label">Max Route Water Depth</div>
                <div class="metric-box__value">${a.max_route_depth_cm != null ? Number(a.max_route_depth_cm).toFixed(1) + " cm" : "—"}</div>
              </div>
              <div class="metric-box">
                <div class="metric-box__label">Vehicle Depth Limit</div>
                <div class="metric-box__value">${unit.max_depth_cm != null ? unit.max_depth_cm + " cm max" : "No limit (Boat)"}</div>
              </div>
            </div>

            <div class="alert alert--info">
              <div>
                <strong style="display:block;margin-bottom:0.2rem;">Route Explanation</strong>
                ${esc(a.route_explanation || "—")}
              </div>
            </div>

            <div>
              <div class="kv-item__label" style="margin-bottom:0.35rem;">Route Node Path (${(a.route || []).length} nodes)</div>
              <div class="text-sm font-mono">${routeNodeNames}</div>
            </div>

            <div id="assignment-mini-map" class="mini-map" aria-label="Assignment route preview map"></div>
          </div>
        </section>

        <!-- Linked SOS & Linked Unit -->
        <div class="two-col-grid">
          <section class="card">
            <div class="card__header">
              <div>
                <h2 class="card__title">Linked SOS #${a.sos_id}</h2>
                <p class="card__subtitle">${esc(sos.location_name || a.sos_location)}</p>
              </div>
              <a href="/sos/${a.sos_id}/" class="btn btn--secondary btn--sm">View SOS Details</a>
            </div>
            <div class="card__body">
              <div class="kv-grid">
                <div class="kv-item">
                  <div class="kv-item__label">SOS Status</div>
                  <div class="kv-item__value">${fmt.statusBadge(sos.status || a.sos_status)}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Priority Score</div>
                  <div class="kv-item__value">${fmt.scoreChip(sos.priority_score != null ? sos.priority_score : a.sos_priority_score)}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Stranded People</div>
                  <div class="kv-item__value">${sos.stranded_count || a.sos_stranded_count}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Urgency / Flood</div>
                  <div class="kv-item__value">${fmt.urgencyBadge(sos.urgency || a.sos_urgency, sos.medical_urgency)}</div>
                </div>
              </div>
            </div>
          </section>

          <section class="card">
            <div class="card__header">
              <div>
                <h2 class="card__title">Linked Unit: ${esc(unit.name || a.unit_name)}</h2>
                <p class="card__subtitle">${esc(unit.unit_type || a.unit_type)} · Unit #${a.unit_id}</p>
              </div>
              <a href="/units/${a.unit_id}/" class="btn btn--secondary btn--sm">View Unit Details</a>
            </div>
            <div class="card__body">
              <div class="kv-grid">
                <div class="kv-item">
                  <div class="kv-item__label">Unit Status</div>
                  <div class="kv-item__value">${fmt.statusBadge(unit.status || a.unit_status)}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Capacity</div>
                  <div class="kv-item__value">${unit.capacity || a.unit_capacity} people</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Depth Limit</div>
                  <div class="kv-item__value">${unit.max_depth_cm != null ? unit.max_depth_cm + " cm" : "Unlimited"}</div>
                </div>
                <div class="kv-item">
                  <div class="kv-item__label">Coordinates</div>
                  <div class="kv-item__value font-mono">${unit.latitude != null ? Number(unit.latitude).toFixed(4) + ", " + Number(unit.longitude).toFixed(4) : "—"}</div>
                </div>
              </div>
            </div>
          </section>
        </div>

        <!-- Audit Log Timeline -->
        <section class="card">
          <div class="card__header">
            <div>
              <h2 class="card__title">Assignment Audit Timeline</h2>
              <p class="card__subtitle">Immutable record of proposals, confirmations, and status transitions.</p>
            </div>
          </div>
          <div class="card__body">
            ${
              history.length === 0
                ? '<p class="text-sm text-muted">No audit records found for this assignment.</p>'
                : `<ul class="timeline-list">${history
                    .map(
                      (h) => `
                    <li class="timeline-item">
                      <div class="timeline-item__title">${esc(h.action.replace(/_/g, " "))}</div>
                      <div class="timeline-item__meta">${esc(h.message)} · actor: <strong>${esc(h.actor || "System")}</strong> · ${fmt.formatDateTime(h.created_at)}</div>
                    </li>
                  `
                    )
                    .join("")}</ul>`
            }
          </div>
        </section>
      `;

      stateEl.innerHTML = "";
      contentEl.hidden = false;
      renderMiniRouteMap(a);

      // Wire Dispatcher actions
      const confirmBtn = document.getElementById("detail-confirm-btn");
      if (confirmBtn) {
        confirmBtn.addEventListener("click", async () => {
          const ok = await window.HachieUI.confirmModal({
            title: `Confirm Assignment #${a.id}`,
            body: `Confirm ${a.unit_name} for SOS #${a.sos_id}? Backend will revalidate unit availability, capacity, and route passability.`,
            confirmText: "Confirm Dispatch",
            variant: "primary",
          });
          if (!ok) return;
          window.HachieUI.setButtonLoading(confirmBtn, true, "Confirming...");
          try {
            await window.HachieAPI.post(`/api/assignments/${a.id}/confirm/`, {});
            window.HachieUI.toast(`Assignment #${a.id} confirmed.`, "success");
            loadAssignmentDetail();
          } catch (err) {
            window.HachieUI.setButtonLoading(confirmBtn, false);
            window.HachieUI.toast(err.message || "Confirmation failed.", "danger", 6000);
          }
        });
      }

      contentEl.querySelectorAll("[data-status-target]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const target = btn.getAttribute("data-status-target");
          const ok = await window.HachieUI.confirmModal({
            title: `Transition Assignment #${a.id} to ${target.replace(/_/g, " ")}`,
            body:
              target === "COMPLETED"
                ? "Completing marks the SOS RESOLVED and releases the rescue unit to AVAILABLE."
                : "Start the confirmed rescue mission (IN_PROGRESS)?",
            confirmText: target === "COMPLETED" ? "Mark Completed" : "Start Rescue",
            variant: "primary",
          });
          if (!ok) return;
          window.HachieUI.setButtonLoading(btn, true, "Updating...");
          try {
            await window.HachieAPI.post(`/api/assignments/${a.id}/status/`, { status: target });
            window.HachieUI.toast(`Assignment #${a.id} is now ${target}.`, "success");
            loadAssignmentDetail();
          } catch (err) {
            window.HachieUI.setButtonLoading(btn, false);
            window.HachieUI.toast(err.message || "Transition failed.", "danger");
          }
        });
      });

      const cancelBtn = document.getElementById("detail-cancel-btn");
      if (cancelBtn) {
        cancelBtn.addEventListener("click", async () => {
          const reason = await promptCancelModal();
          if (!reason) return;
          window.HachieUI.setButtonLoading(cancelBtn, true, "Cancelling...");
          try {
            await window.HachieAPI.post(`/api/assignments/${a.id}/status/`, {
              status: "CANCELLED",
              cancellation_reason: reason,
            });
            window.HachieUI.toast(`Assignment #${a.id} cancelled.`, "warning");
            loadAssignmentDetail();
          } catch (err) {
            window.HachieUI.setButtonLoading(cancelBtn, false);
            window.HachieUI.toast(err.message || "Cancellation failed.", "danger");
          }
        });
      }
    } catch (err) {
      contentEl.hidden = true;
      window.HachieUI.renderState(stateEl, {
        type: "error",
        title: "Could not load assignment details",
        message: err.message || "Unexpected error retrieving assignment.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document
      .getElementById("assignment-detail-refresh-btn")
      .addEventListener("click", loadAssignmentDetail);
    loadAssignmentDetail();
  });
})();
