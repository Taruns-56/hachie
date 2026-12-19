/* HachieAPI — CSRF-aware wrapper around the standardized JSON API envelope. */
(function () {
  "use strict";

  function getCookie(name) {
    if (!document.cookie) return "";
    const pairs = document.cookie.split(";");
    for (let i = 0; i < pairs.length; i += 1) {
      const part = pairs[i].trim();
      if (part.startsWith(name + "=")) {
        return decodeURIComponent(part.slice(name.length + 1));
      }
    }
    return "";
  }

  function getCsrfToken() {
    const cookieToken = getCookie("csrftoken");
    if (cookieToken) return cookieToken;
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  async function request(url, options) {
    const opts = Object.assign({ method: "GET" }, options || {});
    const method = opts.method.toUpperCase();
    const headers = Object.assign(
      { Accept: "application/json" },
      opts.headers || {}
    );

    if (opts.body !== undefined && typeof opts.body !== "string") {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }

    if (!["GET", "HEAD", "OPTIONS", "TRACE"].includes(method)) {
      const csrfToken = getCsrfToken();
      if (csrfToken) {
        headers["X-CSRFToken"] = csrfToken;
      }
    }

    let response;
    try {
      response = await fetch(url, {
        method,
        headers,
        body: opts.body,
        credentials: "same-origin",
      });
    } catch (_networkErr) {
      const err = new Error("Network error. Please verify the server is running and try again.");
      err.status = 0;
      throw err;
    }

    let payload = null;
    try {
      payload = await response.json();
    } catch (_parseErr) {
      payload = null;
    }

    if (!response.ok || (payload && payload.success === false)) {
      const message =
        (payload && payload.error) ||
        `Request failed with status ${response.status}.`;
      const err = new Error(message);
      err.status = response.status;
      err.details = payload && payload.details ? payload.details : null;
      throw err;
    }

    return payload || { success: true, data: {}, message: "" };
  }

  window.HachieAPI = {
    getCsrfToken,
    request,
    get: (url) => request(url, { method: "GET" }),
    post: (url, body) => request(url, { method: "POST", body: body || {} }),
  };
})();
