/* HachieUI — Reusable notifications, modals, loading/empty/error/success states. */
(function () {
  "use strict";

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function ensureToastContainer() {
    let container = document.getElementById("toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "toast-container";
      container.className = "toast-container";
      container.setAttribute("role", "status");
      container.setAttribute("aria-live", "polite");
      document.body.appendChild(container);
    }
    return container;
  }

  function toast(message, type, durationMs) {
    const variant = type || "info";
    const timeout = durationMs === undefined ? 4200 : durationMs;
    const container = ensureToastContainer();
    const el = document.createElement("div");
    el.className = `toast toast--${variant}`;
    el.innerHTML = `
      <span>${escapeHtml(message)}</span>
      <button type="button" class="toast__close" aria-label="Dismiss notification">&times;</button>
    `;
    const closeBtn = el.querySelector(".toast__close");
    const remove = () => {
      if (el.parentNode) el.parentNode.removeChild(el);
    };
    closeBtn.addEventListener("click", remove);
    container.appendChild(el);
    if (timeout > 0) {
      window.setTimeout(remove, timeout);
    }
    return el;
  }

  function setButtonLoading(button, isLoading, loadingText) {
    if (!button) return;
    if (isLoading) {
      if (!button.dataset.originalHtml) {
        button.dataset.originalHtml = button.innerHTML;
      }
      button.disabled = true;
      button.innerHTML = `<span class="btn__spinner" aria-hidden="true"></span><span>${escapeHtml(
        loadingText || "Processing..."
      )}</span>`;
    } else {
      button.disabled = false;
      if (button.dataset.originalHtml) {
        button.innerHTML = button.dataset.originalHtml;
        delete button.dataset.originalHtml;
      }
    }
  }

  function renderState(container, options) {
    if (!container) return;
    const opts = options || {};
    const type = opts.type || "empty";
    const title = opts.title || "No records found";
    const message = opts.message || "";
    const iconMap = {
      loading: '<span class="btn__spinner" style="border-color:rgba(20,38,61,0.2);border-top-color:#14263D;"></span>',
      empty: "&#9711;",
      error: "&#9888;",
      success: "&#10003;",
    };
    container.innerHTML = `
      <div class="state-panel state-panel--${escapeHtml(type)}" role="${
      type === "error" ? "alert" : "status"
    }">
        <div class="state-panel__icon" aria-hidden="true">${iconMap[type] || iconMap.empty}</div>
        <h3 class="state-panel__title">${escapeHtml(title)}</h3>
        ${message ? `<p class="state-panel__message">${escapeHtml(message)}</p>` : ""}
      </div>
    `;
  }

  function confirmModal(options) {
    const opts = options || {};
    const modal = document.getElementById("global-confirm-modal");
    if (!modal) {
      return Promise.resolve(window.confirm(opts.body || opts.title || "Confirm action?"));
    }

    const titleEl = modal.querySelector("[data-modal-title]");
    const bodyEl = modal.querySelector("[data-modal-body]");
    const confirmBtn = modal.querySelector("[data-modal-confirm]");
    const cancelBtns = modal.querySelectorAll("[data-modal-cancel]");

    titleEl.textContent = opts.title || "Confirm action";
    bodyEl.textContent = opts.body || "";
    confirmBtn.textContent = opts.confirmText || "Confirm";
    confirmBtn.className = `btn btn--${opts.variant || "primary"}`;

    modal.hidden = false;
    confirmBtn.focus();

    return new Promise((resolve) => {
      function cleanup(result) {
        modal.hidden = true;
        confirmBtn.removeEventListener("click", onConfirm);
        cancelBtns.forEach((btn) => btn.removeEventListener("click", onCancel));
        document.removeEventListener("keydown", onKeydown);
        resolve(result);
      }
      function onConfirm() {
        cleanup(true);
      }
      function onCancel() {
        cleanup(false);
      }
      function onKeydown(e) {
        if (e.key === "Escape") cleanup(false);
      }
      confirmBtn.addEventListener("click", onConfirm);
      cancelBtns.forEach((btn) => btn.addEventListener("click", onCancel));
      document.addEventListener("keydown", onKeydown);
    });
  }

  window.HachieUI = {
    escapeHtml,
    toast,
    setButtonLoading,
    renderState,
    confirmModal,
  };
})();
