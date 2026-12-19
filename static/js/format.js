/* HachieFormat — Shared formatting helpers for badges, scores, flags, and dates. */
(function () {
  "use strict";

  const esc = (v) => window.HachieUI.escapeHtml(v);

  function statusBadge(status) {
    const map = {
      PENDING: "badge--info",
      VERIFIED: "badge--success",
      FLAGGED: "badge--danger",
      ASSIGNED: "badge--accent",
      RESOLVED: "badge--success",
      PROPOSED: "badge--warning",
      CONFIRMED: "badge--info",
      IN_PROGRESS: "badge--accent",
      COMPLETED: "badge--success",
      CANCELLED: "badge--neutral",
      AVAILABLE: "badge--success",
      BUSY: "badge--warning",
      OFFLINE: "badge--neutral",
    };
    const cls = map[status] || "badge--neutral";
    const label = String(status || "UNKNOWN").replace(/_/g, " ");
    return `<span class="badge ${cls}">${esc(label)}</span>`;
  }

  function severityBadge(severity) {
    const map = {
      EXTREME: "badge--danger",
      HIGH: "badge--accent",
      MODERATE: "badge--warning",
      LOW: "badge--success",
    };
    const cls = map[severity] || "badge--neutral";
    return `<span class="badge ${cls}">${esc(severity || "N/A")}</span>`;
  }

  function urgencyBadge(urgency, medical) {
    const map = {
      CRITICAL: "badge--danger",
      HIGH: "badge--accent",
      MEDIUM: "badge--warning",
      LOW: "badge--neutral",
    };
    const cls = map[urgency] || "badge--neutral";
    const medTag = medical
      ? ' <span class="badge badge--danger" title="Medical emergency">Medical</span>'
      : "";
    return `<span class="badge ${cls}">${esc(urgency || "N/A")}</span>${medTag}`;
  }

  function scoreTier(score) {
    const val = Number(score || 0);
    if (val >= 75) return "critical";
    if (val >= 55) return "high";
    if (val >= 35) return "medium";
    return "low";
  }

  function scoreChip(score) {
    const val = Number(score || 0);
    const tier = scoreTier(val);
    return `<span class="score-chip score-chip--${tier}">${val.toFixed(2)}</span>`;
  }

  function flagBadges(flags) {
    if (!Array.isArray(flags) || flags.length === 0) {
      return '<span class="badge badge--success">No flags</span>';
    }
    const labelMap = {
      incomplete: ["Incomplete", "badge--danger"],
      possible_duplicate: ["Duplicate?", "badge--danger"],
      stale: ["Stale", "badge--warning"],
      low_confidence: ["Low confidence", "badge--warning"],
      unverified: ["Unverified", "badge--neutral"],
      future_report_time: ["Future time", "badge--danger"],
      invalid_latitude: ["Invalid lat", "badge--danger"],
      invalid_longitude: ["Invalid lon", "badge--danger"],
      invalid_headcount: ["Invalid count", "badge--danger"],
      invalid_vulnerable_count: ["Check vulnerable", "badge--danger"],
    };
    return `<div class="flag-list">${flags
      .map((f) => {
        const entry = labelMap[f] || [f.replace(/_/g, " "), "badge--warning"];
        return `<span class="badge ${entry[1]}">${esc(entry[0])}</span>`;
      })
      .join("")}</div>`;
  }

  function formatDateTime(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return d.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatRelativeTime(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    const diffMin = Math.round((Date.now() - d.getTime()) / 60000);
    if (diffMin < 1) return "Just now";
    if (diffMin < 60) return `${diffMin}m ago`;
    const diffHr = Math.round(diffMin / 60);
    if (diffHr < 24) return `${diffHr}h ago`;
    const diffDays = Math.round(diffHr / 24);
    return `${diffDays}d ago`;
  }

  window.HachieFormat = {
    statusBadge,
    severityBadge,
    urgencyBadge,
    scoreTier,
    scoreChip,
    flagBadges,
    formatDateTime,
    formatRelativeTime,
  };
})();
