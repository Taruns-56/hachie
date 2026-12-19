/* Layout interactions — Mobile sidebar drawer, user popover, CSRF-protected logout. */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", () => {
    const body = document.body;
    const openBtn = document.getElementById("sidebar-open-btn");
    const closeBtn = document.getElementById("sidebar-close-btn");
    const backdrop = document.getElementById("sidebar-backdrop");

    function setSidebar(open) {
      body.classList.toggle("sidebar-open", open);
      if (openBtn) openBtn.setAttribute("aria-expanded", String(open));
    }

    if (openBtn) openBtn.addEventListener("click", () => setSidebar(true));
    if (closeBtn) closeBtn.addEventListener("click", () => setSidebar(false));
    if (backdrop) backdrop.addEventListener("click", () => setSidebar(false));

    // User profile popover
    const profileBtn = document.getElementById("user-menu-btn");
    const profileMenu = document.getElementById("user-menu-popover");

    function setPopover(open) {
      if (!profileMenu || !profileBtn) return;
      profileMenu.hidden = !open;
      profileBtn.setAttribute("aria-expanded", String(open));
    }

    if (profileBtn && profileMenu) {
      profileBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        setPopover(profileMenu.hidden);
      });
      document.addEventListener("click", (e) => {
        if (!profileMenu.hidden && !profileMenu.contains(e.target) && e.target !== profileBtn) {
          setPopover(false);
        }
      });
    }

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        setSidebar(false);
        setPopover(false);
      }
    });

    // Logout buttons (topbar and popover)
    const logoutBtns = document.querySelectorAll("[data-action='logout']");
    logoutBtns.forEach((btn) => {
      btn.addEventListener("click", async () => {
        const confirmed = await window.HachieUI.confirmModal({
          title: "Sign out of Hachie",
          body: "Your current session will be closed and you will return to the sign-in screen.",
          confirmText: "Sign out",
          variant: "navy",
        });
        if (!confirmed) return;

        window.HachieUI.setButtonLoading(btn, true, "Signing out...");
        try {
          await window.HachieAPI.post("/api/auth/logout/", {});
          window.location.href = "/login/";
        } catch (err) {
          window.HachieUI.setButtonLoading(btn, false);
          window.HachieUI.toast(err.message || "Could not sign out. Please try again.", "danger");
        }
      });
    });
  });
})();
