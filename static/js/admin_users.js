/* Admin User Management — Provision users, assign RBAC roles, toggle activation status. */
(function () {
  "use strict";

  const PAGE_SIZE = 20;
  const esc = (v) => window.HachieUI.escapeHtml(v);

  const state = {
    currentUserId: null,
    page: 1,
    q: "",
    role: "",
    is_active: "",
    availableRoles: [],
    usersCache: {},
  };

  function populateRoleSelects(roles) {
    const filterEl = document.getElementById("users-role-filter");
    const newEl = document.getElementById("new-user-role");
    const editEl = document.getElementById("edit-user-role");

    if (filterEl) {
      filterEl.innerHTML =
        '<option value="">All roles</option>' +
        roles
          .map((r) => `<option value="${esc(r)}"${r === state.role ? " selected" : ""}>${esc(r)}</option>`)
          .join("");
    }
    const roleOptions = roles.map((r) => `<option value="${esc(r)}">${esc(r)}</option>`).join("");
    if (newEl && !newEl.options.length) newEl.innerHTML = roleOptions;
    if (editEl) editEl.innerHTML = roleOptions;
  }

  function renderRoleDescriptions(descriptions) {
    const container = document.getElementById("role-descriptions-container");
    if (!container || !descriptions) return;
    const entries = Object.entries(descriptions);
    if (entries.length === 0) return;

    container.innerHTML = `<div class="module-grid">${entries
      .map(
        ([role, desc]) => `
      <div class="metric-box">
        <div style="margin-bottom:0.35rem;"><span class="badge badge--info">${esc(role)}</span></div>
        <div class="text-xs text-secondary">${esc(desc)}</div>
      </div>
    `
      )
      .join("")}</div>`;
  }

  async function loadUsers() {
    const container = document.getElementById("users-table-container");
    const totalBadge = document.getElementById("users-total-badge");
    const pageInfo = document.getElementById("users-page-info");
    const prevBtn = document.getElementById("users-prev-btn");
    const nextBtn = document.getElementById("users-next-btn");
    const refreshBtn = document.getElementById("users-refresh-btn");

    window.HachieUI.setButtonLoading(refreshBtn, true, "Loading...");
    window.HachieUI.renderState(container, {
      type: "loading",
      title: "Loading users...",
      message: "Fetching accounts and Django RBAC roles.",
    });

    const params = new URLSearchParams();
    params.set("page", String(state.page));
    params.set("page_size", String(PAGE_SIZE));
    if (state.q) params.set("q", state.q);
    if (state.role) params.set("role", state.role);
    if (state.is_active) params.set("is_active", state.is_active);

    try {
      const res = await window.HachieAPI.get(`/api/admin/users/?${params.toString()}`);
      const data = res.data;
      const rows = data.results || [];
      state.availableRoles = data.available_roles || [];
      state.usersCache = {};
      rows.forEach((u) => {
        state.usersCache[u.id] = u;
      });

      populateRoleSelects(state.availableRoles);
      renderRoleDescriptions(data.role_descriptions);

      totalBadge.textContent = `${data.total_count} user account(s)`;
      const totalPages = Math.max(data.total_pages || 1, 1);
      pageInfo.textContent = `Page ${data.page} of ${totalPages} · ${data.total_count} user(s)`;
      prevBtn.disabled = !data.has_previous;
      nextBtn.disabled = !data.has_next;

      if (rows.length === 0) {
        window.HachieUI.renderState(container, {
          type: "empty",
          title: "No users match your filters",
          message: "Try clearing search or role filters.",
        });
        return;
      }

      container.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Username</th>
              <th>Email</th>
              <th>Primary Role</th>
              <th>Staff / Superuser</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map((u) => {
                const isSelf = String(u.id) === String(state.currentUserId);
                return `
                  <tr>
                    <td class="font-mono">#${u.id}</td>
                    <td>
                      <strong>${esc(u.username)}</strong>
                      ${isSelf ? ' <span class="badge badge--accent">You</span>' : ""}
                      ${u.first_name || u.last_name ? `<div class="text-xs text-muted">${esc((u.first_name + " " + u.last_name).trim())}</div>` : ""}
                    </td>
                    <td class="text-sm">${u.email ? esc(u.email) : '<span class="text-muted">—</span>'}</td>
                    <td><span class="badge badge--info">${esc(u.primary_role || "Citizen")}</span></td>
                    <td class="text-xs text-muted">
                      ${u.is_superuser ? "Superuser" : u.is_staff ? "Staff" : "Standard"}
                    </td>
                    <td>
                      ${
                        u.is_active
                          ? '<span class="badge badge--success">Active</span>'
                          : '<span class="badge badge--danger">Inactive</span>'
                      }
                    </td>
                    <td>
                      <button type="button" class="btn btn--secondary btn--sm" data-edit-user="${u.id}">Edit</button>
                    </td>
                  </tr>
                `;
              })
              .join("")}
          </tbody>
        </table>
      `;

      container.querySelectorAll("[data-edit-user]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const user = state.usersCache[btn.getAttribute("data-edit-user")];
          if (user) openEditModal(user);
        });
      });
    } catch (err) {
      totalBadge.textContent = "Error";
      window.HachieUI.renderState(container, {
        type: "error",
        title: "Could not load users",
        message: err.message || "Unexpected error loading user accounts.",
      });
    } finally {
      window.HachieUI.setButtonLoading(refreshBtn, false);
    }
  }

  function openEditModal(user) {
    const modal = document.getElementById("edit-user-modal");
    const alertBox = document.getElementById("edit-user-alert");
    const isSelf = String(user.id) === String(state.currentUserId);

    alertBox.hidden = true;
    document.getElementById("edit-user-title").textContent = `Edit User: ${user.username}`;
    document.getElementById("edit-user-id").value = String(user.id);
    document.getElementById("edit-user-email").value = user.email || "";
    const roleSelect = document.getElementById("edit-user-role");
    roleSelect.value = user.primary_role || "Citizen";
    roleSelect.disabled = isSelf || user.is_superuser;
    const activeBox = document.getElementById("edit-user-active");
    activeBox.checked = Boolean(user.is_active);
    activeBox.disabled = isSelf;
    modal.hidden = false;
  }

  function setupModals() {
    // Create modal
    const createModal = document.getElementById("create-user-modal");
    const createForm = document.getElementById("create-user-form");
    const createAlert = document.getElementById("create-user-alert");
    const createSubmit = document.getElementById("create-user-submit");

    const closeCreate = () => (createModal.hidden = true);
    document.getElementById("open-create-user-btn").addEventListener("click", () => {
      createAlert.hidden = true;
      createModal.hidden = false;
      document.getElementById("new-user-username").focus();
    });
    document.getElementById("create-user-x").addEventListener("click", closeCreate);
    document.getElementById("create-user-cancel").addEventListener("click", closeCreate);

    createForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      createAlert.hidden = true;

      const username = document.getElementById("new-user-username").value.trim();
      const password = document.getElementById("new-user-password").value;
      const role = document.getElementById("new-user-role").value;

      if (!username || !password) {
        createAlert.textContent = "Username and password are required.";
        createAlert.hidden = false;
        return;
      }

      window.HachieUI.setButtonLoading(createSubmit, true, "Creating...");
      try {
        const res = await window.HachieAPI.post("/api/admin/users/", {
          username,
          email: document.getElementById("new-user-email").value.trim(),
          first_name: document.getElementById("new-user-first").value.trim(),
          last_name: document.getElementById("new-user-last").value.trim(),
          password,
          role,
        });
        closeCreate();
        createForm.reset();
        window.HachieUI.toast(`Created user '${res.data.user.username}' (${role}).`, "success");
        loadUsers();
      } catch (err) {
        createAlert.textContent = err.message || "Could not create user.";
        createAlert.hidden = false;
      } finally {
        window.HachieUI.setButtonLoading(createSubmit, false);
      }
    });

    // Edit modal
    const editModal = document.getElementById("edit-user-modal");
    const editForm = document.getElementById("edit-user-form");
    const editAlert = document.getElementById("edit-user-alert");
    const editSubmit = document.getElementById("edit-user-submit");

    const closeEdit = () => (editModal.hidden = true);
    document.getElementById("edit-user-x").addEventListener("click", closeEdit);
    document.getElementById("edit-user-cancel").addEventListener("click", closeEdit);

    editForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      editAlert.hidden = true;
      const userId = document.getElementById("edit-user-id").value;
      const roleSelect = document.getElementById("edit-user-role");
      const activeBox = document.getElementById("edit-user-active");

      const payload = {
        email: document.getElementById("edit-user-email").value.trim(),
      };
      if (!roleSelect.disabled) payload.role = roleSelect.value;
      if (!activeBox.disabled) payload.is_active = activeBox.checked;

      window.HachieUI.setButtonLoading(editSubmit, true, "Saving...");
      try {
        await window.HachieAPI.post(`/api/admin/users/${userId}/`, payload);
        closeEdit();
        window.HachieUI.toast("User account updated.", "success");
        loadUsers();
      } catch (err) {
        editAlert.textContent = err.message || "Could not update user.";
        editAlert.hidden = false;
      } finally {
        window.HachieUI.setButtonLoading(editSubmit, false);
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!createModal.hidden) closeCreate();
        if (!editModal.hidden) closeEdit();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("admin-users-root");
    if (!root) return;
    state.currentUserId = root.dataset.currentUserId;

    setupModals();

    document.getElementById("users-filter-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.q = document.getElementById("users-q").value.trim();
      state.role = document.getElementById("users-role-filter").value;
      state.is_active = document.getElementById("users-active-filter").value;
      state.page = 1;
      loadUsers();
    });

    document.getElementById("users-clear-btn").addEventListener("click", () => {
      document.getElementById("users-q").value = "";
      document.getElementById("users-role-filter").value = "";
      document.getElementById("users-active-filter").value = "";
      state.q = "";
      state.role = "";
      state.is_active = "";
      state.page = 1;
      loadUsers();
    });

    document.getElementById("users-prev-btn").addEventListener("click", () => {
      if (state.page > 1) {
        state.page -= 1;
        loadUsers();
      }
    });

    document.getElementById("users-next-btn").addEventListener("click", () => {
      state.page += 1;
      loadUsers();
    });

    document.getElementById("users-refresh-btn").addEventListener("click", loadUsers);
    loadUsers();
  });
})();
