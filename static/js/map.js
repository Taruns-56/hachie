/* Interactive Leaflet Flood Map & Risk-Aware Route Visualization */
(function () {
  "use strict";

  const esc = (v) => window.HachieUI.escapeHtml(v);
  const fmt = window.HachieFormat;

  const appState = {
    map: null,
    layerControl: null,
    layers: {},
    data: null,
    selectedSosId: null,
    routeResponse: null,
    selectedUnitId: null,
    canViewRoutes: false,
    canPropose: false,
    sosMarkersById: {},
  };

  function getPriorityColor(score) {
    const val = Number(score || 0);
    if (val >= 75) return { tier: "critical", hex: "#C94A4A" };
    if (val >= 55) return { tier: "high", hex: "#D96B35" };
    if (val >= 35) return { tier: "medium", hex: "#D89B36" };
    return { tier: "low", hex: "#2E8B67" };
  }

  function getHazardColor(severity) {
    switch (String(severity || "").toUpperCase()) {
      case "EXTREME":
        return "#C94A4A";
      case "HIGH":
        return "#D96B35";
      case "MODERATE":
        return "#D89B36";
      default:
        return "#52718C";
    }
  }

  function getRoadStyle(edge) {
    if (!edge.is_active || edge.is_blocked) {
      return {
        color: "#C94A4A",
        weight: 4,
        opacity: 0.9,
        dashArray: "7, 7",
        label: edge.is_blocked ? "Blocked" : "Inactive",
      };
    }
    const depth = Number(edge.water_depth_cm || 0);
    if (depth > 30) {
      return {
        color: "#1D4E89",
        weight: 4,
        opacity: 0.85,
        dashArray: null,
        label: "Deep flood (> 30 cm · Boat only)",
      };
    }
    if (depth > 15) {
      return {
        color: "#D89B36",
        weight: 3.5,
        opacity: 0.85,
        dashArray: null,
        label: "Moderate flood (16–30 cm)",
      };
    }
    return {
      color: "#52718C",
      weight: 3,
      opacity: 0.72,
      dashArray: null,
      label: "Passable (0–15 cm)",
    };
  }

  function initLeafletMap() {
    if (typeof window.L === "undefined") {
      throw new Error(
        "Leaflet library failed to load. Check internet connectivity or CDN availability."
      );
    }

    const L = window.L;
    const map = L.map("flood-map", {
      center: [13.092, 80.271],
      zoom: 14,
      zoomControl: true,
    });

    const osmTiles = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
      referrerPolicy: "strict-origin-when-cross-origin",
    });

    const cartoTiles = L.tileLayer(
      "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
      {
        maxZoom: 19,
        subdomains: "abcd",
        attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
      }
    );

    const tileWarnEl = document.getElementById("map-tile-warning");
    let osmErrors = 0;
    let switchedToFallback = false;
    osmTiles.on("tileerror", () => {
      osmErrors += 1;
      if (!switchedToFallback && osmErrors >= 2) {
        switchedToFallback = true;
        if (map.hasLayer(osmTiles)) map.removeLayer(osmTiles);
        cartoTiles.addTo(map);
      } else if (switchedToFallback && tileWarnEl) {
        tileWarnEl.hidden = false;
      }
    });
    cartoTiles.on("tileerror", () => {
      if (tileWarnEl) tileWarnEl.hidden = false;
    });
    osmTiles.addTo(map);

    appState.layers = {
      passableRoads: L.layerGroup().addTo(map),
      blockedRoads: L.layerGroup().addTo(map),
      roadNodes: L.layerGroup().addTo(map),
      hazards: L.layerGroup().addTo(map),
      sos: L.layerGroup().addTo(map),
      units: L.layerGroup().addTo(map),
      baselineRoute: L.layerGroup().addTo(map),
      recommendedRoute: L.layerGroup().addTo(map),
    };

    appState.layerControl = L.control.layers(
      {
        "OpenStreetMap": osmTiles,
        "CARTO Street (Fallback)": cartoTiles,
      },
      {
        "Passable Roads": appState.layers.passableRoads,
        "Blocked / Inactive Roads": appState.layers.blockedRoads,
        "Road Junction Nodes": appState.layers.roadNodes,
        "Flood Hazards": appState.layers.hazards,
        "SOS Requests": appState.layers.sos,
        "Rescue Units": appState.layers.units,
        "Recommended Route": appState.layers.recommendedRoute,
        "Baseline Shortest Route": appState.layers.baselineRoute,
      },
      { collapsed: false }
    ).addTo(map);

    appState.map = map;
  }

  function updateReadOnlyInspector(title, htmlBody) {
    const box = document.getElementById("readonly-inspector");
    if (!box) return;
    box.innerHTML = `
      <div class="stack" style="gap: 0.65rem;">
        <h3 style="margin:0;font-size:1rem;color:var(--color-navy-dark);">${esc(title)}</h3>
        ${htmlBody}
      </div>
    `;
  }

  function buildSosIcon(sos, isSelected) {
    const L = window.L;
    const p = getPriorityColor(sos.priority_score);
    const size = isSelected ? 30 : 24;
    return L.divIcon({
      className: "",
      iconSize: [size, size],
      iconAnchor: [size / 2, size / 2],
      popupAnchor: [0, -size / 2],
      html: `<div class="sos-pin sos-pin--${p.tier}${isSelected ? " sos-pin--selected" : ""}">${sos.id}</div>`,
    });
  }

  function buildUnitIcon(unit) {
    const L = window.L;
    const statusCls = String(unit.status || "OFFLINE").toLowerCase();
    const shortType = unit.unit_type === "BOAT" ? "BOAT" : "TRK";
    const shortLabel = `${shortType} ${unit.id}`;
    return L.divIcon({
      className: "",
      iconSize: [74, 24],
      iconAnchor: [37, 12],
      popupAnchor: [0, -12],
      html: `<div class="unit-pin unit-pin--${esc(statusCls)}">${esc(shortLabel)}</div>`,
    });
  }

  function renderMapDataLayers(data) {
    const L = window.L;
    Object.values(appState.layers).forEach((layer) => layer.clearLayers());
    appState.sosMarkersById = {};

    // 1. Road Edges (deduplicate symmetric bidirectional pairs so popups remain clean)
    const seenPairs = new Set();
    (data.edges || []).forEach((edge) => {
      const pairKey = [
        Math.min(edge.from_node_id, edge.to_node_id),
        Math.max(edge.from_node_id, edge.to_node_id),
        edge.is_blocked ? 1 : 0,
        edge.is_active ? 1 : 0,
        edge.water_depth_cm,
      ].join(":");
      if (seenPairs.has(pairKey)) return;
      seenPairs.add(pairKey);

      const style = getRoadStyle(edge);
      const targetLayer =
        !edge.is_active || edge.is_blocked
          ? appState.layers.blockedRoads
          : appState.layers.passableRoads;

      const line = L.polyline(
        [
          [edge.from_lat, edge.from_lon],
          [edge.to_lat, edge.to_lon],
        ],
        {
          color: style.color,
          weight: style.weight,
          opacity: style.opacity,
          dashArray: style.dashArray,
        }
      );

      const truckPassable =
        edge.is_active && !edge.is_blocked && Number(edge.water_depth_cm) <= 30;
      const popupHtml = `
        <div class="popup-title">Road Segment #${edge.id} (${esc(edge.road_type)})</div>
        <div class="popup-meta">Condition: <strong>${esc(style.label)}</strong></div>
        <div>Distance: <strong>${Number(edge.distance_km).toFixed(2)} km</strong></div>
        <div>Water depth: <strong>${Number(edge.water_depth_cm).toFixed(0)} cm</strong></div>
        <div>Truck passable (&le;30 cm): <strong>${truckPassable ? "Yes" : "No"}</strong></div>
        <div>Boat passable: <strong>${edge.is_active && !edge.is_blocked ? "Yes" : "No (blocked/inactive)"}</strong></div>
      `;
      line.bindPopup(popupHtml);
      line.on("click", () => {
        updateReadOnlyInspector(`Road Segment #${edge.id}`, popupHtml);
      });
      line.addTo(targetLayer);
    });

    // 2. Road Junction Nodes
    (data.nodes || []).forEach((node) => {
      const marker = L.circleMarker([node.latitude, node.longitude], {
        radius: 4,
        color: "#0B1728",
        fillColor: "#F7F4ED",
        fillOpacity: 0.95,
        weight: 1.5,
      });
      marker.bindPopup(
        `<div class="popup-title">${esc(node.name)}</div>
         <div class="popup-meta">Node ID: #${node.id}</div>
         <div class="font-mono">${Number(node.latitude).toFixed(5)}, ${Number(node.longitude).toFixed(5)}</div>`
      );
      marker.addTo(appState.layers.roadNodes);
    });

    // 3. Flood Hazards
    (data.hazards || []).forEach((h) => {
      const color = getHazardColor(h.severity);
      const circle = L.circle([h.latitude, h.longitude], {
        radius: Number(h.radius_m || 150),
        color,
        weight: 2,
        fillColor: color,
        fillOpacity: 0.22,
      });
      const popupHtml = `
        <div class="popup-title">${esc(h.name)}</div>
        <div class="popup-meta">${esc(h.hazard_type)} · Severity: <strong>${esc(h.severity)}</strong></div>
        <div>Water depth: <strong>${Number(h.water_depth_cm).toFixed(0)} cm</strong></div>
        <div>Impact radius: <strong>${Number(h.radius_m).toFixed(0)} m</strong></div>
        ${h.description ? `<div style="margin-top:4px;">${esc(h.description)}</div>` : ""}
      `;
      circle.bindPopup(popupHtml);
      circle.on("click", () => {
        updateReadOnlyInspector(`Hazard: ${h.name}`, popupHtml);
      });
      circle.addTo(appState.layers.hazards);
    });

    // 4. Rescue Units
    (data.units || []).forEach((u) => {
      const marker = L.marker([u.latitude, u.longitude], {
        icon: buildUnitIcon(u),
        zIndexOffset: 200,
      });
      const depthText =
        u.max_depth_cm == null ? "No configured depth limit" : `${u.max_depth_cm} cm max`;
      const assignText = u.current_assignment
        ? `<div>Active assignment: <strong>#${u.current_assignment.id} (${esc(u.current_assignment.status)})</strong> for SOS #${u.current_assignment.sos_id}</div>`
        : "<div>Active assignment: None</div>";
      const popupHtml = `
        <div class="popup-title">${esc(u.name)}</div>
        <div class="popup-meta">${esc(u.unit_type)} · Status: <strong>${esc(u.status)}</strong></div>
        <div>Capacity: <strong>${u.capacity} people</strong></div>
        <div>Depth limit: <strong>${esc(depthText)}</strong></div>
        ${assignText}
      `;
      marker.bindPopup(popupHtml);
      marker.on("click", () => {
        updateReadOnlyInspector(`Rescue Unit: ${u.name}`, popupHtml);
      });
      marker.addTo(appState.layers.units);
    });

    // 5. SOS Requests
    (data.sos_requests || []).forEach((sos) => {
      const isSelected = String(appState.selectedSosId) === String(sos.id);
      const marker = L.marker([sos.latitude, sos.longitude], {
        icon: buildSosIcon(sos, isSelected),
        zIndexOffset: isSelected ? 500 : 300,
      });
      const flagsText =
        sos.validation_flags && sos.validation_flags.length
          ? sos.validation_flags.join(", ")
          : "none";
      const actionBtn = appState.canViewRoutes
        ? `<div style="margin-top:8px;"><button type="button" class="btn btn--primary btn--sm" data-map-select-sos="${sos.id}">Recommend Routes</button> <a href="/sos/${sos.id}/" class="btn btn--secondary btn--sm">Details</a></div>`
        : `<div style="margin-top:8px;"><a href="/sos/${sos.id}/" class="btn btn--secondary btn--sm">Inspect SOS Details</a></div>`;
      const popupHtml = `
        <div class="popup-title">SOS #${sos.id} · ${esc(sos.location_name)}</div>
        <div class="popup-meta">Priority: <strong>${Number(sos.priority_score).toFixed(2)}</strong> · Status: <strong>${esc(sos.status)}</strong></div>
        <div>Stranded: <strong>${sos.stranded_count}</strong> · Urgency: <strong>${esc(sos.urgency)}${sos.medical_urgency ? " (Medical)" : ""}</strong></div>
        <div>Flood severity: <strong>${esc(sos.flood_severity)}</strong></div>
        <div>Flags: <span class="font-mono">${esc(flagsText)}</span></div>
        ${actionBtn}
      `;
      marker.bindPopup(popupHtml);
      marker.on("click", () => {
        updateReadOnlyInspector(`SOS #${sos.id}: ${sos.location_name}`, popupHtml);
      });
      marker.addTo(appState.layers.sos);
      appState.sosMarkersById[sos.id] = marker;
    });

    fitMapToAllData();
  }

  function refreshSosMarkerStyles() {
    if (!appState.data) return;
    (appState.data.sos_requests || []).forEach((sos) => {
      const marker = appState.sosMarkersById[sos.id];
      if (!marker) return;
      const isSelected = String(appState.selectedSosId) === String(sos.id);
      marker.setIcon(buildSosIcon(sos, isSelected));
      marker.setZIndexOffset(isSelected ? 500 : 300);
    });
  }

  function fitMapToAllData() {
    if (!appState.map || !appState.data) return;
    const L = window.L;
    const points = [];
    (appState.data.nodes || []).forEach((n) => points.push([n.latitude, n.longitude]));
    (appState.data.sos_requests || []).forEach((s) => points.push([s.latitude, s.longitude]));
    (appState.data.units || []).forEach((u) => points.push([u.latitude, u.longitude]));
    if (points.length > 0) {
      appState.map.fitBounds(L.latLngBounds(points), { padding: [28, 28] });
    }
  }

  function clearRouteOverlays() {
    if (appState.layers.recommendedRoute) appState.layers.recommendedRoute.clearLayers();
    if (appState.layers.baselineRoute) appState.layers.baselineRoute.clearLayers();
  }

  function drawRoutesOnMap(rec) {
    const L = window.L;
    clearRouteOverlays();
    if (!rec || !rec.route_available || !Array.isArray(rec.route) || rec.route.length === 0) {
      return;
    }

    const boundsPoints = [];

    // Baseline shortest-distance route (dashed orange)
    if (Array.isArray(rec.baseline_route) && rec.baseline_route.length > 0) {
      const baseLatLngs = rec.baseline_route.map((pt) => [pt.latitude, pt.longitude]);
      baseLatLngs.forEach((p) => boundsPoints.push(p));
      const baseLine = L.polyline(baseLatLngs, {
        color: "#D96B35",
        weight: 4,
        opacity: 0.9,
        dashArray: "8, 8",
      });
      baseLine.bindPopup(
        `<div class="popup-title">Baseline Shortest Distance Route</div>
         <div>Distance: <strong>${rec.baseline_distance_km} km</strong></div>
         <div>Max water depth: <strong>${rec.baseline_max_depth_cm != null ? rec.baseline_max_depth_cm + " cm" : "—"}</strong></div>
         <div>Synthetic risk cost: <strong>${rec.baseline_risk_cost != null ? rec.baseline_risk_cost : "—"}</strong></div>`
      );
      baseLine.addTo(appState.layers.baselineRoute);
    }

    // Recommended risk-aware route (navy casing + green solid core)
    const recLatLngs = rec.route.map((pt) => [pt.latitude, pt.longitude]);
    recLatLngs.forEach((p) => boundsPoints.push(p));

    const casing = L.polyline(recLatLngs, {
      color: "#0B1728",
      weight: 9,
      opacity: 0.75,
    });
    const recLine = L.polyline(recLatLngs, {
      color: "#2E8B67",
      weight: 5,
      opacity: 0.95,
    });
    recLine.bindPopup(
      `<div class="popup-title">Recommended Risk-Aware Route (${esc(rec.unit_name)})</div>
       <div>Distance: <strong>${rec.distance_km} km</strong> (Detour: ${rec.detour_km >= 0 ? "+" : ""}${rec.detour_km} km)</div>
       <div>Synthetic risk cost: <strong>${rec.risk_cost}</strong></div>
       <div>Max water depth: <strong>${rec.max_water_depth_cm} cm</strong></div>`
    );
    casing.addTo(appState.layers.recommendedRoute);
    recLine.addTo(appState.layers.recommendedRoute);

    // Waypoint dots
    rec.route.forEach((pt, idx) => {
      if (idx === 0 || idx === rec.route.length - 1) return;
      L.circleMarker([pt.latitude, pt.longitude], {
        radius: 4.5,
        color: "#0B1728",
        fillColor: "#2E8B67",
        fillOpacity: 1,
        weight: 1.5,
      })
        .bindTooltip(`${idx + 1}. ${pt.name}`)
        .addTo(appState.layers.recommendedRoute);
    });

    // Start & destination markers
    const startPt = rec.start_coords || rec.route[0];
    const destPt = rec.destination_coords || rec.route[rec.route.length - 1];

    if (startPt) {
      L.marker([startPt.latitude, startPt.longitude], {
        icon: L.divIcon({
          className: "",
          iconSize: [78, 24],
          iconAnchor: [39, 28],
          html: `<div class="route-endpoint-pin route-endpoint-pin--start">START</div>`,
        }),
        zIndexOffset: 600,
      })
        .bindPopup(`<div class="popup-title">Start Node: ${esc(startPt.name)}</div><div>Nearest road node to ${esc(rec.unit_name)}</div>`)
        .addTo(appState.layers.recommendedRoute);
    }

    if (destPt) {
      L.marker([destPt.latitude, destPt.longitude], {
        icon: L.divIcon({
          className: "",
          iconSize: [78, 24],
          iconAnchor: [39, -6],
          html: `<div class="route-endpoint-pin route-endpoint-pin--dest">TARGET</div>`,
        }),
        zIndexOffset: 600,
      })
        .bindPopup(`<div class="popup-title">Destination Node: ${esc(destPt.name)}</div><div>Nearest road node to SOS #${rec.sos_id}</div>`)
        .addTo(appState.layers.recommendedRoute);
    }

    if (boundsPoints.length > 0) {
      appState.map.fitBounds(L.latLngBounds(boundsPoints), { padding: [45, 45] });
    }
  }

  function populateSosSelector(sosList) {
    const select = document.getElementById("map-sos-select");
    if (!select) return;
    const current = appState.selectedSosId ? String(appState.selectedSosId) : "";
    select.innerHTML =
      '<option value="">Choose an SOS request or click a map marker...</option>' +
      (sosList || [])
        .map(
          (s) =>
            `<option value="${s.id}">#${s.id} · ${esc(s.location_name)} (Score ${Number(
              s.priority_score
            ).toFixed(1)}, ${s.stranded_count} ppl, ${esc(s.status)})</option>`
        )
        .join("");
    if (current) {
      select.value = current;
      renderSelectedSosSummary(current);
    }
  }

  function renderSelectedSosSummary(sosId) {
    const summaryEl = document.getElementById("selected-sos-summary");
    const linkEl = document.getElementById("selected-sos-link");
    if (!summaryEl || !appState.data) return;

    const sos = (appState.data.sos_requests || []).find(
      (s) => String(s.id) === String(sosId)
    );
    if (!sos) {
      summaryEl.innerHTML = "";
      if (linkEl) linkEl.hidden = true;
      return;
    }

    if (linkEl) {
      linkEl.href = `/sos/${sos.id}/`;
      linkEl.hidden = false;
    }

    const flaggedNote =
      sos.status === "FLAGGED"
        ? `<div class="alert alert--warning" style="margin-top:0.5rem;">
             <div><strong>Flagged SOS:</strong> Validation flags require coordinator review before proposing an assignment.</div>
           </div>`
        : "";

    summaryEl.innerHTML = `
      <div class="metric-box">
        <div class="row" style="justify-content:space-between;">
          <strong>#${sos.id} · ${esc(sos.location_name)}</strong>
          <div class="row" style="gap:0.3rem;">${fmt.scoreChip(sos.priority_score)} ${fmt.statusBadge(sos.status)}</div>
        </div>
        <div class="text-xs text-muted" style="margin-top:0.35rem;">
          Stranded: <strong>${sos.stranded_count}</strong> · Urgency: <strong>${esc(sos.urgency)}</strong>${sos.medical_urgency ? " (Medical)" : ""} · Flood: <strong>${esc(sos.flood_severity)}</strong>
        </div>
        <div style="margin-top:0.4rem;">${fmt.flagBadges(sos.validation_flags)}</div>
      </div>
      ${flaggedNote}
    `;
  }

  function renderActiveRouteCard(rec, routeData) {
    const card = document.getElementById("active-route-card");
    const titleEl = document.getElementById("active-route-title");
    const subEl = document.getElementById("active-route-subtitle");
    const badgeEl = document.getElementById("active-route-badge");
    const bodyEl = document.getElementById("active-route-body");
    if (!card) return;

    if (!rec) {
      card.hidden = true;
      return;
    }

    card.hidden = false;
    titleEl.textContent = `${rec.unit_name} (${rec.unit_type})`;
    subEl.textContent =
      rec.start_node && rec.destination_node
        ? `${rec.start_node} -> ${rec.destination_node}`
        : `Status: ${rec.unit_status}`;

    if (rec.overall_eligible) {
      badgeEl.className = "badge badge--success";
      badgeEl.textContent = "Eligible";
    } else if (rec.route_available) {
      badgeEl.className = "badge badge--warning";
      badgeEl.textContent = "Unsuitable";
    } else {
      badgeEl.className = "badge badge--danger";
      badgeEl.textContent = "No Safe Route";
    }

    if (!rec.route_available) {
      bodyEl.innerHTML = `
        <div class="alert alert--danger">
          <div>
            <strong>No traversable route available.</strong>
            ${esc(rec.route_explanation || rec.reason || "Check blocked roads and vehicle depth limits.")}
          </div>
        </div>
      `;
      return;
    }

    const depthLimitText =
      rec.vehicle_depth_limit_cm == null
        ? "Unlimited (Boat)"
        : `${rec.vehicle_depth_limit_cm} cm max`;

    const detourSign = rec.detour_km > 0 ? "+" : "";
    const eligibleList = (routeData.recommendations || []).filter((r) => r.overall_eligible);
    const topUnitId = eligibleList.length > 0 ? eligibleList[0].unit_id : null;
    const isOverride = Boolean(topUnitId && topUnitId !== rec.unit_id);
    const sosEligibleForProposal = ["PENDING", "VERIFIED"].includes(routeData.sos_status);

    let proposalHtml = "";
    if (appState.canPropose && rec.overall_eligible && sosEligibleForProposal) {
      proposalHtml = `
        <div style="border-top:1px solid var(--color-border);padding-top:0.85rem;" class="form-stack">
          ${
            isOverride
              ? `
            <div class="form-group">
              <label for="override-reason-input" class="form-label">Override reason (mandatory — not the top-ranked unit)</label>
              <input type="text" id="override-reason-input" class="form-control" placeholder="Explain why this unit was chosen over the top recommendation...">
              <span class="form-error" id="override-reason-error"></span>
            </div>
          `
              : ""
          }
          <div class="row" style="justify-content:space-between;">
            <span class="text-xs text-muted">Creates a <strong>PROPOSED</strong> assignment; requires dispatcher confirmation.</span>
            <button type="button" class="btn btn--primary btn--sm" id="propose-from-map-btn" data-unit-id="${rec.unit_id}">
              Propose Assignment
            </button>
          </div>
        </div>
      `;
    } else if (appState.canPropose && rec.overall_eligible && !sosEligibleForProposal) {
      proposalHtml = `
        <div class="alert alert--warning">
          <div>Assignment proposals are disabled because this SOS has status <strong>${esc(routeData.sos_status)}</strong>.</div>
        </div>
      `;
    }

    bodyEl.innerHTML = `
      <div class="route-metrics-grid">
        <div class="metric-box">
          <div class="metric-box__label">Recommended Distance</div>
          <div class="metric-box__value">${Number(rec.distance_km).toFixed(3)} km</div>
        </div>
        <div class="metric-box">
          <div class="metric-box__label">Synthetic Risk Cost</div>
          <div class="metric-box__value">${Number(rec.risk_cost).toFixed(3)}</div>
        </div>
        <div class="metric-box">
          <div class="metric-box__label">Baseline Shortest</div>
          <div class="metric-box__value">${rec.baseline_distance_km != null ? Number(rec.baseline_distance_km).toFixed(3) + " km" : "—"}</div>
        </div>
        <div class="metric-box">
          <div class="metric-box__label">Detour vs Baseline</div>
          <div class="metric-box__value">${rec.detour_km != null ? detourSign + Number(rec.detour_km).toFixed(3) + " km" : "—"}</div>
        </div>
        <div class="metric-box">
          <div class="metric-box__label">Max Route Water Depth</div>
          <div class="metric-box__value">${Number(rec.max_water_depth_cm).toFixed(1)} cm</div>
        </div>
        <div class="metric-box">
          <div class="metric-box__label">Vehicle Depth &amp; Capacity</div>
          <div class="metric-box__value" style="font-size:0.85rem;">${esc(depthLimitText)} · Cap ${rec.capacity}/${routeData.stranded_count}</div>
        </div>
      </div>

      <div class="alert alert--info">
        <div>
          <strong style="display:block;margin-bottom:0.2rem;">Why this route was selected</strong>
          ${esc(rec.route_explanation || rec.message)}
        </div>
      </div>

      ${
        rec.eligibility_reasons && rec.eligibility_reasons.length > 0
          ? `<div class="alert alert--warning"><div><strong>Unit Suitability Warning:</strong> ${esc(
              rec.eligibility_reasons.join(" ")
            )}</div></div>`
          : ""
      }

      ${proposalHtml}
    `;

    const proposeBtn = document.getElementById("propose-from-map-btn");
    if (proposeBtn) {
      proposeBtn.addEventListener("click", () => handleProposeAssignment(rec, isOverride));
    }
  }

  async function handleProposeAssignment(rec, isOverride) {
    const btn = document.getElementById("propose-from-map-btn");
    const reasonInput = document.getElementById("override-reason-input");
    const reasonErr = document.getElementById("override-reason-error");
    const overrideReason = reasonInput ? reasonInput.value.trim() : "";

    if (isOverride && !overrideReason) {
      if (reasonErr) reasonErr.textContent = "Override reason is required.";
      if (reasonInput) reasonInput.classList.add("is-invalid");
      return;
    }

    const confirmed = await window.HachieUI.confirmModal({
      title: `Propose ${rec.unit_name} for SOS #${appState.selectedSosId}`,
      body: "This creates a PROPOSED assignment awaiting human dispatcher confirmation. It does NOT automatically dispatch or confirm the rescue unit.",
      confirmText: "Create Proposal",
      variant: "primary",
    });
    if (!confirmed) return;

    window.HachieUI.setButtonLoading(btn, true, "Proposing...");
    try {
      const payload = { unit_id: rec.unit_id };
      if (overrideReason) payload.override_reason = overrideReason;
      const res = await window.HachieAPI.post(`/api/sos/${appState.selectedSosId}/assign/`, payload);
      const created = res.data.assignment;
      window.HachieUI.toast(
        `Proposal #${created.id} created (PROPOSED). Human dispatcher approval required.`,
        "success",
        6000
      );
      const statusArea = document.getElementById("route-status-area");
      if (statusArea) {
        statusArea.innerHTML = `
          <div class="alert alert--success">
            <div>
              <strong>Proposal #${created.id} created with status PROPOSED.</strong>
              Assigned unit: ${esc(created.unit_name)}. A human dispatcher must confirm this proposal before dispatch.
              <a href="/assignments/${created.id}/" style="font-weight:700;text-decoration:underline;margin-left:6px;">Open Assignment #${created.id}</a>
              <a href="/sos/${created.sos_id}/" style="font-weight:700;text-decoration:underline;margin-left:6px;">View SOS Details</a>
            </div>
          </div>
        `;
      }
    } catch (err) {
      window.HachieUI.toast(err.message || "Could not create assignment proposal.", "danger");
    } finally {
      window.HachieUI.setButtonLoading(btn, false);
    }
  }

  function renderUnitComparison(routeData) {
    const card = document.getElementById("unit-compare-card");
    const body = document.getElementById("unit-compare-body");
    if (!card || !body) return;

    const recs = routeData.recommendations || [];
    if (recs.length === 0) {
      card.hidden = false;
      window.HachieUI.renderState(body, {
        type: "empty",
        title: "No active rescue units found",
        message: "No active rescue units exist in the database to evaluate.",
      });
      return;
    }

    card.hidden = false;
    const topEligibleId = (recs.find((r) => r.overall_eligible) || {}).unit_id;

    body.innerHTML = `<div class="unit-compare-list">${recs
      .map((rec) => {
        const isSelected = String(appState.selectedUnitId) === String(rec.unit_id);
        const isTop = topEligibleId && rec.unit_id === topEligibleId;
        const badge = isTop
          ? '<span class="badge badge--success">Top Recommended</span>'
          : rec.overall_eligible
          ? '<span class="badge badge--info">Eligible</span>'
          : '<span class="badge badge--danger">Rejected</span>';

        const availBadge = rec.unit_available
          ? '<span class="badge badge--success">Available</span>'
          : `<span class="badge badge--warning">${esc(rec.unit_status)}</span>`;

        const capBadge = rec.can_accommodate
          ? `<span class="badge badge--success">Cap ${rec.capacity}/${routeData.stranded_count}</span>`
          : `<span class="badge badge--danger">Cap ${rec.capacity}/${routeData.stranded_count}</span>`;

        const routeBadge = rec.route_available
          ? `<span class="badge badge--info">${Number(rec.distance_km).toFixed(2)} km · Risk ${Number(
              rec.risk_cost
            ).toFixed(2)}</span>`
          : '<span class="badge badge--danger">No Passable Route</span>';

        const depthBadge =
          rec.vehicle_depth_limit_cm == null
            ? '<span class="badge badge--neutral">Depth: Unlimited</span>'
            : `<span class="badge badge--neutral">Depth limit: ${rec.vehicle_depth_limit_cm} cm</span>`;

        const reasonsList =
          rec.eligibility_reasons && rec.eligibility_reasons.length > 0
            ? `<ul class="unit-card__reasons">${rec.eligibility_reasons
                .map((msg) => `<li>${esc(msg)}</li>`)
                .join("")}</ul>`
            : "";

        return `
          <div class="unit-card${isSelected ? " is-selected" : ""}${
          rec.overall_eligible ? "" : " is-rejected"
        }">
            <div class="unit-card__head">
              <div>
                <h3 class="unit-card__title">${esc(rec.unit_name)} (${esc(rec.unit_type)})</h3>
              </div>
              ${badge}
            </div>
            <div class="unit-card__checks">
              ${availBadge}
              ${capBadge}
              ${depthBadge}
              ${routeBadge}
            </div>
            ${reasonsList}
            ${
              rec.route_available
                ? `<div class="unit-card__actions">
                     <button type="button" class="btn btn--${isSelected ? "navy" : "secondary"} btn--sm" data-show-unit-route="${rec.unit_id}">
                       ${isSelected ? "Showing Route" : "Show Route on Map"}
                     </button>
                   </div>`
                : ""
            }
          </div>
        `;
      })
      .join("")}</div>`;

    body.querySelectorAll("[data-show-unit-route]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const uid = btn.getAttribute("data-show-unit-route");
        const rec = recs.find((r) => String(r.unit_id) === String(uid));
        if (!rec) return;
        appState.selectedUnitId = rec.unit_id;
        drawRoutesOnMap(rec);
        renderActiveRouteCard(rec, routeData);
        renderUnitComparison(routeData);
      });
    });
  }

  async function generateRoutesForSos(sosId) {
    if (!appState.canViewRoutes) return;
    const statusArea = document.getElementById("route-status-area");
    const generateBtn = document.getElementById("generate-routes-btn");

    if (!sosId) {
      window.HachieUI.toast("Select an SOS request first.", "warning");
      return;
    }

    appState.selectedSosId = sosId;
    const select = document.getElementById("map-sos-select");
    if (select) select.value = String(sosId);
    renderSelectedSosSummary(sosId);
    refreshSosMarkerStyles();
    clearRouteOverlays();

    window.HachieUI.setButtonLoading(generateBtn, true, "Calculating...");
    if (statusArea) {
      statusArea.innerHTML = `
        <div class="card"><div class="card__body" id="route-loading-inner"></div></div>
      `;
      window.HachieUI.renderState(document.getElementById("route-loading-inner"), {
        type: "loading",
        title: `Calculating routes for SOS #${sosId}...`,
        message: "Evaluating passable roads, flood depths, hazards, and vehicle limits.",
      });
    }

    try {
      const res = await window.HachieAPI.get(`/api/sos/${sosId}/routes/?include_unavailable=true`);
      const routeData = res.data;
      appState.routeResponse = routeData;

      if (statusArea) {
        if (routeData.no_safe_route_notice) {
          statusArea.innerHTML = `
            <div class="alert alert--danger" role="alert">
              <div>
                <strong>No Safe / Eligible Recommendation:</strong>
                ${esc(routeData.no_safe_route_notice)}
              </div>
            </div>
          `;
        } else {
          statusArea.innerHTML = "";
        }
      }

      const recs = routeData.recommendations || [];
      const firstShowable =
        recs.find((r) => r.overall_eligible) ||
        recs.find((r) => r.route_available) ||
        recs[0] ||
        null;

      appState.selectedUnitId = firstShowable ? firstShowable.unit_id : null;
      if (firstShowable && firstShowable.route_available) {
        drawRoutesOnMap(firstShowable);
      }
      renderActiveRouteCard(firstShowable, routeData);
      renderUnitComparison(routeData);
    } catch (err) {
      if (statusArea) {
        statusArea.innerHTML = `
          <div class="alert alert--danger" role="alert">
            <div>${esc(err.message || "Could not generate route recommendations.")}</div>
          </div>
        `;
      }
      const activeCard = document.getElementById("active-route-card");
      const compareCard = document.getElementById("unit-compare-card");
      if (activeCard) activeCard.hidden = true;
      if (compareCard) compareCard.hidden = true;
    } finally {
      window.HachieUI.setButtonLoading(generateBtn, false);
    }
  }

  async function loadMapDataset() {
    const stateEl = document.getElementById("map-load-state");
    const workspaceEl = document.getElementById("map-workspace");
    const statsBadge = document.getElementById("map-stats-badge");
    const refreshBtn = document.getElementById("map-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Refreshing...");
    if (workspaceEl.hidden) {
      window.HachieUI.renderState(stateEl, {
        type: "loading",
        title: "Loading synthetic flood map...",
        message: "Fetching road network, flood hazards, rescue units, and SOS markers.",
      });
    }

    try {
      const res = await window.HachieAPI.get("/api/map/");
      const data = res.data;
      appState.data = data;

      stateEl.innerHTML = "";
      workspaceEl.hidden = false;

      if (!appState.map) {
        initLeafletMap();
      }
      renderMapDataLayers(data);
      window.setTimeout(() => {
        if (appState.map) {
          appState.map.invalidateSize(true);
          if (!appState.selectedSosId) {
            fitMapToAllData();
          }
        }
      }, 150);

      const blockedCount = (data.edges || []).filter((e) => e.is_blocked || !e.is_active).length;
      statsBadge.textContent =
        `${data.sos_requests.length} SOS · ${data.units.length} Units · ` +
        `${data.hazards.length} Hazards · ${data.nodes.length} Nodes · ${blockedCount} Blocked Edges`;

      if (appState.canViewRoutes) {
        populateSosSelector(data.sos_requests);
        if (appState.selectedSosId) {
          await generateRoutesForSos(appState.selectedSosId);
        }
      }
    } catch (err) {
      workspaceEl.hidden = true;
      window.HachieUI.renderState(stateEl, {
        type: "error",
        title: "Could not load flood map",
        message: err.message || "Unexpected error loading map data.",
      });
      statsBadge.textContent = "Map error";
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("flood-map-root");
    if (!root) return;

    appState.canViewRoutes = root.dataset.canViewRoutes === "true";
    appState.canPropose = root.dataset.canPropose === "true";
    if (root.dataset.initialSosId) {
      appState.selectedSosId = root.dataset.initialSosId;
    }

    // Delegated listener for "Recommend Routes" inside Leaflet popups
    document.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-map-select-sos]");
      if (!btn) return;
      const sosId = btn.getAttribute("data-map-select-sos");
      if (sosId) generateRoutesForSos(sosId);
    });

    const sosSelect = document.getElementById("map-sos-select");
    if (sosSelect) {
      sosSelect.addEventListener("change", () => {
        appState.selectedSosId = sosSelect.value || null;
        renderSelectedSosSummary(appState.selectedSosId);
        refreshSosMarkerStyles();
      });
    }

    const genBtn = document.getElementById("generate-routes-btn");
    if (genBtn) {
      genBtn.addEventListener("click", () => {
        const sid = (sosSelect && sosSelect.value) || appState.selectedSosId;
        generateRoutesForSos(sid);
      });
    }

    const clearBtn = document.getElementById("map-clear-route-btn");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        clearRouteOverlays();
        appState.selectedUnitId = null;
        const activeCard = document.getElementById("active-route-card");
        const statusArea = document.getElementById("route-status-area");
        if (activeCard) activeCard.hidden = true;
        if (statusArea) statusArea.innerHTML = "";
        if (appState.routeResponse) renderUnitComparison(appState.routeResponse);
        fitMapToAllData();
      });
    }

    document.getElementById("map-fit-btn").addEventListener("click", fitMapToAllData);
    document.getElementById("map-refresh-btn").addEventListener("click", loadMapDataset);

    loadMapDataset();
  });
})();
