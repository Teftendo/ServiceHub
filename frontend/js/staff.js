import { inventoryViews } from "./inventory.js";
import { financeViews } from "./finance.js";
import { repairTable, pagination } from "./workspace-ui.js";
import { activityChart, bindActivityChart } from "./activity-chart.js";
import { createRepairDialog } from "./repair-create.js";
import { customerViews as createCustomerViews } from "./customers.js";
import { repairPage as renderRepairPage } from "./repair-page.js";
import {
  api,
  ApiError,
  esc,
  money,
  cents,
  priceInput,
  dateTime,
  submit,
  message,
  categories,
  statuses,
  setCsrf,
  publicSettings,
  globalError,
} from "./common.js";

const content = document.querySelector("#workspace-content");
const dialog = document.querySelector("#editor-dialog");
const dialogContent = document.querySelector("#dialog-content");
let user,
  settings,
  assignees = [],
  currentView = "overview",
  repairPage = 1;
let repairFilters = {
  q: "",
  status: "",
  assignee: "",
  category: "",
  sort: "newest",
};
let activityDays = 7,
  dashboardLoad = 0,
  repairsLoad = 0,
  customers,
  inventory,
  finance;
let toastTimer;
function toast(text) {
  const target = document.querySelector("#toast");
  target.textContent = text;
  target.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (target.hidden = true), 4000);
}
function fail(error) {
  if (error.status === 401) location.assign("/login");
  else if (dialog.open) {
    message(document.querySelector("#dialog-error"), error.message);
    dialog.scrollTop = 0;
  } else toast(error.message);
}
function heading(title, description, action = "") {
  return `<div class="section-heading"><div><h1>${title}</h1>${description ? `<p class="muted small">${description}</p>` : ""}</div>${action}</div>`;
}
function openDialog(title, html) {
  message(document.querySelector("#dialog-error"), "");
  document.querySelector("#dialog-title").textContent = title;
  dialogContent.innerHTML = html;
  if (!dialog.open) dialog.showModal();
}
document
  .querySelector("#close-dialog")
  .addEventListener("click", () => dialog.close());
dialog.addEventListener("click", (event) => {
  if (event.target === dialog) {
    const r = dialog.getBoundingClientRect();
    if (
      event.clientX < r.left ||
      event.clientX > r.right ||
      event.clientY < r.top ||
      event.clientY > r.bottom
    )
      dialog.close();
  }
});
document.querySelector("#logout").addEventListener("click", async (event) => {
  event.target.disabled = true;
  try {
    await api("/auth/logout", { method: "POST" });
    location.assign("/login");
  } catch (error) {
    fail(error);
    event.target.disabled = false;
  }
});
function rowsTable(rows) {
  return repairTable(rows, user.role === "admin");
}
const viewLabels = {
  overview: "Overview",
  repairs: "Repairs",
  customers: "Customers",
  inventory: "Parts",
  stock: "Movements",
  suppliers: "Suppliers",
  finances: "Finances",
  payments: "Payments",
  expenses: "Expenses",
  invoices: "Invoices",
  services: "Services",
  team: "Team",
  settings: "Settings",
  audit: "Activity",
  account: "Account",
};
function navigation(view) {
  document.querySelectorAll("[data-view]").forEach((button) => {
    const selected = button.dataset.view === view;
    button.classList.toggle("active", selected);
    if (selected) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  const location = document.querySelector("#workspace-location");
  if (location)
    location.textContent = `Workshop / ${viewLabels[view] || "Details"}`;
}
function viewFromHash() {
  const view = location.hash.slice(1);
  const allowed = [
    "overview",
    "repairs",
    "customers",
    "inventory",
    "stock",
    "suppliers",
    "finances",
    "payments",
    "expenses",
    "invoices",
    "services",
    "team",
    "settings",
    "audit",
    "account",
  ];
  const viewerAllowed = [
    "overview",
    "repairs",
    "customers",
    "inventory",
    "finances",
    "invoices",
  ];
  return allowed.includes(view) &&
    (user?.role !== "viewer" || viewerAllowed.includes(view))
    ? view
    : "overview";
}
window.addEventListener("hashchange", () => {
  if (user && location.pathname === "/staff") switchView(viewFromHash());
});
const workspaceContext = () => ({
  content,
  user,
  settings,
  assignees,
  finance,
  readOnly: user?.role === "viewer",
  openDialog,
  dialog,
  heading,
  toast,
  fail,
});
const newRepair = (customer) =>
  createRepairDialog(workspaceContext(), customer);

async function switchView(view) {
  currentView = view;
  navigation(view);
  content.innerHTML = '<p class="muted small">Loading…</p>';
  try {
    await {
      overview: renderOverview,
      customers: customers.renderList,
      inventory: inventory.renderInventory,
      stock: inventory.renderMovements,
      suppliers: inventory.renderSuppliers,
      finances: finance.renderDashboard,
      payments: finance.renderPayments,
      expenses: finance.renderExpenses,
      invoices: finance.renderInvoices,
      repairs: renderRepairs,
      services: renderServices,
      team: renderTeam,
      settings: renderSettings,
      audit: renderAudit,
      account: renderAccount,
    }[view]();
  } catch (error) {
    if (error.status === 401) return location.assign("/login");
    content.innerHTML = `<div class="notice">${esc(error.message)} <button id="retry-view" class="button secondary small-button">Try again</button></div>`;
    document
      .querySelector("#retry-view")
      .addEventListener("click", () => switchView(view));
  }
}
function refresh() {
  return switchView(currentView);
}

async function renderOverview() {
  const run = ++dashboardLoad;
  const data = await api(`/dashboard?days=${activityDays}`);
  if (currentView !== "overview" || run !== dashboardLoad) return;
  content.innerHTML =
    heading(
      "Overview",
      user.role === "admin"
        ? ""
        : user.role === "technician"
          ? "The repairs assigned to you."
          : "",
      user.role === "viewer"
        ? ""
        : '<button id="overview-new-repair" class="button primary"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M12 5v14M5 12h14" /></svg>New repair</button>',
    ) +
    `<dl class="metrics"><div class="metric"><dt>Active repairs</dt><dd>${data.active_repairs}</dd></div><div class="metric"><dt>New requests</dt><dd>${data.new_repairs}</dd></div><div class="metric"><dt>Completed repairs</dt><dd>${data.completed_repairs}</dd></div><div class="metric"><dt>Ready for collection</dt><dd>${data.ready_repairs}</dd></div></dl><section class="panel activity-panel"><div class="section-heading"><div><h2>Repair activity</h2><p class="tiny muted">${data.total_repairs} repairs overall</p></div><label class="compact-label"><span class="visually-hidden">Period</span><select id="activity-period">${[7, 14, 30].map((days) => `<option value="${days}" ${days === activityDays ? "selected" : ""}>Last ${days} days</option>`).join("")}</select></label></div>${activityChart(data.activity)}</section><section class="table-panel overview-table"><div class="table-heading"><h2>Recent repairs</h2><a href="/staff#repairs" class="table-link">View all repairs</a></div>${rowsTable(data.recent)}</section><div class="pipeline">${Object.entries(
      statuses,
    )
      .filter(([key]) => !["completed", "cancelled"].includes(key))
      .map(
        ([key, label]) =>
          `<button data-status-filter="${key}"><span>${label}</span><strong>${data.statuses[key] || 0}</strong></button>`,
      )
      .join("")}</div>`;
  bindActivityChart(content, data.activity);
  document
    .querySelector("#overview-new-repair")
    ?.addEventListener("click", () => newRepair());
  document
    .querySelector("#activity-period")
    .addEventListener("change", (event) => {
      activityDays = Number(event.target.value);
      renderOverview().catch(fail);
    });
  content.querySelectorAll("[data-status-filter]").forEach((button) =>
    button.addEventListener("click", () => {
      repairFilters = {
        q: "",
        status: button.dataset.statusFilter,
        assignee: "",
        category: "",
        sort: "newest",
      };
      repairPage = 1;
      location.hash = "repairs";
    }),
  );
}

async function renderRepairs() {
  const run = ++repairsLoad;
  const filters = { ...repairFilters };
  if (filters.assignee === "unassigned") {
    delete filters.assignee;
    filters.unassigned = "true";
  }
  const params = new URLSearchParams({
    page: String(repairPage),
    ...Object.fromEntries(
      Object.entries(filters).filter(([, value]) => value !== ""),
    ),
  });
  const data = await api(`/repairs?${params}`);
  if (currentView !== "repairs" || run !== repairsLoad) return;
  content.innerHTML =
    heading(
      "Repairs",
      user.role !== "technician"
        ? "Every request, from intake to collection."
        : "Your assigned repairs and their next steps.",
      user.role === "admin"
        ? '<button id="new-repair" class="button primary">New repair</button>'
        : "",
    ) +
    `<form id="repair-filters" class="toolbar"><label class="search-field">Search<input name="q" value="${esc(repairFilters.q)}" maxlength="100" placeholder="Reference, device or customer"></label><label>Status<select name="status"><option value="">All statuses</option>${Object.entries(
      statuses,
    )
      .map(
        ([key, label]) =>
          `<option value="${key}" ${key === repairFilters.status ? "selected" : ""}>${label}</option>`,
      )
      .join(
        "",
      )}</select></label><label>Category<select name="category"><option value="">All devices</option>${Object.entries(
      categories,
    )
      .map(
        ([key, label]) =>
          `<option value="${key}" ${key === repairFilters.category ? "selected" : ""}>${label}</option>`,
      )
      .join(
        "",
      )}</select></label>${user.role === "admin" ? `<label>Assigned to<select name="assignee"><option value="">Everyone</option><option value="unassigned" ${repairFilters.assignee === "unassigned" ? "selected" : ""}>Unassigned</option>${assignees.map((person) => `<option value="${person.id}" ${String(person.id) === repairFilters.assignee ? "selected" : ""}>${esc(person.name)}</option>`).join("")}</select></label>` : ""}<label>Sort by<select name="sort">${Object.entries(
      {
        newest: "Newest first",
        oldest: "Oldest first",
        updated: "Recently updated",
        reference: "Reference",
        customer: "Customer name",
        cost_asc: "Lowest estimate",
        cost_desc: "Highest estimate",
      },
    )
      .map(
        ([key, label]) =>
          `<option value="${key}" ${key === repairFilters.sort ? "selected" : ""}>${label}</option>`,
      )
      .join(
        "",
      )}</select></label><button class="button secondary" type="submit">Apply</button><button class="button secondary" type="reset">Reset</button></form><section class="table-panel">${rowsTable(data.items)}</section>${pagination(data, "previous-page", "next-page", "repairs")}`;
  document
    .querySelector("#new-repair")
    ?.addEventListener("click", () => newRepair().catch(fail));
  document
    .querySelector("#repair-filters")
    .addEventListener("submit", (event) => {
      event.preventDefault();
      repairFilters = {
        q: "",
        status: "",
        assignee: "",
        category: "",
        sort: "newest",
        ...Object.fromEntries(new FormData(event.target)),
      };
      repairPage = 1;
      renderRepairs().catch(fail);
    });
  document
    .querySelector("#repair-filters")
    .addEventListener("reset", (event) => {
      event.preventDefault();
      repairFilters = {
        q: "",
        status: "",
        assignee: "",
        category: "",
        sort: "newest",
      };
      repairPage = 1;
      renderRepairs().catch(fail);
    });
  document.querySelector("#previous-page").addEventListener("click", () => {
    repairPage--;
    renderRepairs().catch(fail);
  });
  document.querySelector("#next-page").addEventListener("click", () => {
    repairPage++;
    renderRepairs().catch(fail);
  });
}

async function renderServices() {
  const rows = await api("/services");
  if (currentView !== "services") return;
  content.innerHTML =
    heading(
      "Services",
      "Your public catalogue. Archive a service to hide it from new requests.",
      '<button id="new-service" class="button primary">Add service</button>',
    ) +
    `<section class="table-panel"><div class="table-scroll"><table><thead><tr><th>Service</th><th>Category</th><th>Starting price</th><th>Availability</th><th></th></tr></thead><tbody>${rows.map((row) => `<tr><td>${esc(row.name)}<small>${row.duration_minutes} min</small></td><td>${esc(categories[row.category])}</td><td>${esc(money(row.price_cents, settings.currency))}</td><td>${row.is_active ? "Published" : "Archived"}</td><td><button class="table-link" data-edit-service="${row.id}">Edit</button></td></tr>`).join("") || '<tr><td colspan="5" class="empty">No services yet. Add your first service.</td></tr>'}</tbody></table></div></section>`;
  document
    .querySelector("#new-service")
    .addEventListener("click", () => editService());
  content
    .querySelectorAll("[data-edit-service]")
    .forEach((button) =>
      button.addEventListener("click", () =>
        editService(
          rows.find((row) => row.id === Number(button.dataset.editService)),
        ),
      ),
    );
}
function editService(row) {
  openDialog(
    row ? "Edit service" : "New service",
    `<form id="service-form" method="post"><label>Service name<input name="name" value="${esc(row?.name || "")}" minlength="2" maxlength="120" required></label><label>Category<select name="category">${Object.entries(
      categories,
    )
      .map(
        ([key, label]) =>
          `<option value="${key}" ${key === row?.category ? "selected" : ""}>${label}</option>`,
      )
      .join(
        "",
      )}</select></label><label>Description<textarea name="description" rows="3" minlength="5" maxlength="600" required>${esc(row?.description || "")}</textarea></label><div class="form-grid"><label>Starting price (${settings.currency})<input name="price" inputmode="decimal" value="${priceInput(row?.price_cents || 0)}" required></label><label>Typical time (minutes)<input name="duration_minutes" type="number" min="1" max="10080" value="${row?.duration_minutes || 60}" required></label></div><label class="checkbox"><input name="is_active" type="checkbox" ${!row || row.is_active ? "checked" : ""}><span>Published in the public catalogue</span></label><div id="service-message" class="form-message" role="status"></div><button class="button primary" type="submit">Save service</button></form>`,
  );
  const form = document.querySelector("#service-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit(form, document.querySelector("#service-message"), async () => {
      const values = Object.fromEntries(new FormData(form));
      const body = {
        name: values.name,
        description: values.description,
        category: values.category,
        price_cents: cents(values.price),
        duration_minutes: Number(values.duration_minutes),
        is_active: form.elements.is_active.checked,
      };
      await api(row ? `/services/${row.id}` : "/services", {
        method: row ? "PUT" : "POST",
        body,
      });
      dialog.close();
      toast("Service saved.");
      await renderServices();
    });
  });
}

async function renderTeam() {
  const rows = await api("/team");
  if (currentView !== "team") return;
  content.innerHTML =
    heading(
      "Team",
      "Manage staff accounts.",
      '<button id="new-user" class="button primary">Add employee</button>',
    ) +
    `<section class="table-panel"><div class="table-scroll"><table><thead><tr><th>Employee</th><th>Role</th><th>Access</th><th></th></tr></thead><tbody>${rows.map((row) => `<tr><td>${esc(row.name)}<small>${esc(row.email)}</small></td><td>${row.role === "admin" ? "Administrator" : row.role === "viewer" ? "Viewer" : "Technician"}</td><td>${row.is_active ? "Active" : "Disabled"}</td><td>${row.id === user.id ? '<span class="tiny muted">Current account</span>' : `<button class="table-link" data-edit-user="${row.id}">Manage access</button>`}</td></tr>`).join("")}</tbody></table></div></section>`;
  document
    .querySelector("#new-user")
    .addEventListener("click", () => editUser());
  content
    .querySelectorAll("[data-edit-user]")
    .forEach((button) =>
      button.addEventListener("click", () =>
        editUser(
          rows.find((row) => row.id === Number(button.dataset.editUser)),
        ),
      ),
    );
}
function editUser(row) {
  openDialog(
    row ? "Manage employee access" : "New employee",
    `<form id="user-form" method="post">${row ? `<p>${esc(row.name)}<br><span class="muted small">${esc(row.email)}</span></p>` : '<label>Full name<input name="name" maxlength="100" required></label><label>Email<input name="email" type="email" maxlength="254" autocomplete="off" required></label>'}<label>Role<select name="role"><option value="technician" ${row?.role === "technician" || !row ? "selected" : ""}>Technician — assigned repairs</option><option value="viewer" ${row?.role === "viewer" ? "selected" : ""}>Viewer — demo read-only access</option><option value="admin" ${row?.role === "admin" ? "selected" : ""}>Administrator — full workshop access</option></select></label>${row ? `<label class="checkbox"><input name="is_active" type="checkbox" ${row.is_active ? "checked" : ""}><span>Allow sign in</span></label><p class="muted tiny">Saving access changes revokes this employee’s existing sessions.</p>` : '<label>Password<input name="password" type="password" minlength="12" maxlength="128" autocomplete="new-password" required></label><label>Confirm password<input name="confirm_password" type="password" minlength="12" maxlength="128" autocomplete="new-password" required></label>'}<div id="user-message" class="form-message" role="status"></div><button class="button primary" type="submit">${row ? "Save access" : "Create employee"}</button></form>`,
  );
  const form = document.querySelector("#user-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit(form, document.querySelector("#user-message"), async () => {
      const values = Object.fromEntries(new FormData(form));
      let body;
      if (row)
        body = {
          role: values.role,
          is_active: form.elements.is_active.checked,
        };
      else {
        if (values.password !== values.confirm_password)
          throw new Error("Passwords do not match.");
        body = {
          name: values.name,
          email: values.email,
          role: values.role,
          password: values.password,
        };
      }
      await api(row ? `/team/${row.id}` : "/team", {
        method: row ? "PATCH" : "POST",
        body,
      });
      dialog.close();
      toast("Employee saved.");
      assignees = await api("/assignees");
      await renderTeam();
    });
  });
}

async function renderSettings() {
  const data = await api("/settings");
  if (currentView !== "settings") return;
  content.innerHTML =
    heading("Settings", "Workshop details shown on the public website.") +
    `<form id="settings-form" class="panel narrow-panel" method="post"><label>Workshop name<input name="name" maxlength="100" value="${esc(data.name)}" required></label><label>Tagline<input name="tagline" minlength="5" maxlength="180" value="${esc(data.tagline)}" required></label><div class="form-grid"><label>Email<input name="email" type="email" maxlength="254" value="${esc(data.email)}"></label><label>Phone<input name="phone" maxlength="40" value="${esc(data.phone)}"></label></div><label>Address<input name="address" maxlength="200" value="${esc(data.address)}"></label><label>Opening hours<input name="opening_hours" maxlength="150" value="${esc(data.opening_hours)}"></label><label>Currency<select name="currency">${["EUR", "USD", "GBP"].map((currency) => `<option value="${currency}" ${data.currency === currency ? "selected" : ""}>${currency}</option>`).join("")}</select></label><p class="muted tiny">Currency can change only before adding services, repairs or parts.</p><label class="checkbox"><input name="is_demo" type="checkbox" ${data.is_demo ? "checked" : ""}><span>Show the portfolio demo label</span></label><div id="settings-message" class="form-message" role="status"></div><button class="button primary" type="submit">Save settings</button></form>`;
  const form = document.querySelector("#settings-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit(form, document.querySelector("#settings-message"), async () => {
      const body = {
        ...Object.fromEntries(new FormData(form)),
        is_demo: form.elements.is_demo.checked,
      };
      settings = await api("/settings", { method: "PUT", body });
      document
        .querySelectorAll("[data-demo]")
        .forEach((node) => (node.hidden = !settings.is_demo));
      message(
        document.querySelector("#settings-message"),
        "Settings saved.",
        "success",
      );
    });
  });
}

let auditPage = 1;
async function renderAudit() {
  const data = await api(`/audit?page=${auditPage}`);
  if (currentView !== "audit") return;
  content.innerHTML =
    heading("Activity", "Recent activity.") +
    `<section class="table-panel"><div class="table-scroll"><table><thead><tr><th>Action</th><th>Actor</th><th>Record</th><th>Time</th></tr></thead><tbody>${data.items.map((row) => `<tr><td>${esc(row.action)}</td><td>${esc(row.actor)}</td><td>${esc(row.entity_type)}${row.entity_id ? ` #${row.entity_id}` : ""}</td><td>${esc(dateTime(row.created_at))}</td></tr>`).join("") || '<tr><td colspan="4">No activity yet.</td></tr>'}</tbody></table></div></section><div class="pagination"><span>${data.total} entries · Page ${auditPage}</span><div><button id="previous-audit" class="button secondary small-button" ${auditPage <= 1 ? "disabled" : ""}>Previous</button><button id="next-audit" class="button secondary small-button" ${auditPage * 30 >= data.total ? "disabled" : ""}>Next</button></div></div>`;
  document.querySelector("#previous-audit").addEventListener("click", () => {
    auditPage--;
    renderAudit().catch(fail);
  });
  document.querySelector("#next-audit").addEventListener("click", () => {
    auditPage++;
    renderAudit().catch(fail);
  });
}

function renderAccount() {
  content.innerHTML =
    heading("Account", "Change your password and revoke previous sessions.") +
    `<form id="password-form" class="panel narrow-panel" method="post"><p>${esc(user.name)}<br><span class="muted small">${esc(user.email)}</span></p><label>Current password<input name="current_password" type="password" autocomplete="current-password" maxlength="128" required></label><label>New password<input name="new_password" type="password" autocomplete="new-password" minlength="12" maxlength="128" required></label><label>Confirm new password<input name="confirm_password" type="password" autocomplete="new-password" minlength="12" maxlength="128" required></label><div id="password-message" class="form-message" role="status"></div><button class="button primary" type="submit">Change password & sign out</button></form>`;
  const form = document.querySelector("#password-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit(form, document.querySelector("#password-message"), async () => {
      const values = Object.fromEntries(new FormData(form));
      if (values.new_password !== values.confirm_password)
        throw new Error("Passwords do not match.");
      await api("/auth/password", {
        method: "POST",
        body: {
          current_password: values.current_password,
          new_password: values.new_password,
        },
      });
      location.assign("/login");
    });
  });
}

try {
  const auth = await api("/auth/me");
  user = auth.user;
  setCsrf(auth.csrf_token);
  [settings, assignees] = await Promise.all([
    publicSettings(),
    api("/assignees"),
  ]);
  document.querySelector("#workspace-user").textContent = user.name;
  document.querySelector("#workspace-role").textContent =
    user.role === "admin"
      ? "Administrator"
      : user.role === "viewer"
        ? "Viewer"
        : "Technician";
  document.querySelector("#workspace-avatar").textContent = user.name
    .split(/\s+/)
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
  document
    .querySelectorAll("[data-admin]")
    .forEach((node) => (node.hidden = user.role !== "admin"));
  if (user.role === "viewer") {
    document
      .querySelectorAll("[data-viewer]")
      .forEach((node) => (node.hidden = false));
    document
      .querySelectorAll("[data-no-viewer]")
      .forEach((node) => (node.hidden = true));
  }
  document.querySelector("#staff-loading").hidden = true;
  document.querySelector("#staff-app").hidden = false;
  customers = createCustomerViews({
    ...workspaceContext(),
    isCurrent: (view) => currentView === view,
    newRepair,
  });
  inventory = inventoryViews({
    ...workspaceContext(),
    isCurrent: (view) => currentView === view,
  });
  finance = financeViews({
    ...workspaceContext(),
    isCurrent: (view) => currentView === view,
  });
  const repairMatch = location.pathname.match(/^\/staff\/repairs\/(\d+)$/);
  const customerMatch = location.pathname.match(/^\/staff\/customers\/(\d+)$/);
  const partMatch = location.pathname.match(/^\/staff\/parts\/(\d+)$/);
  const supplierMatch = location.pathname.match(/^\/staff\/suppliers\/(\d+)$/);
  const invoiceMatch = location.pathname.match(/^\/staff\/invoices\/(\d+)$/);
  if (invoiceMatch) {
    currentView = "invoice";
    navigation("invoices");
    await finance.renderInvoice(Number(invoiceMatch[1]));
  } else if (partMatch) {
    currentView = "part";
    navigation("inventory");
    await inventory.renderPart(Number(partMatch[1]));
  } else if (supplierMatch) {
    currentView = "supplier";
    navigation("suppliers");
    await inventory.renderSupplier(Number(supplierMatch[1]));
  } else if (repairMatch) {
    currentView = "repair";
    navigation("repairs");
    await renderRepairPage(workspaceContext(), Number(repairMatch[1]));
  } else if (customerMatch) {
    currentView = "customer";
    navigation("customers");
    await customers.renderCard(Number(customerMatch[1]));
  } else await switchView(viewFromHash());
} catch (error) {
  if (error instanceof ApiError && error.status === 401)
    location.replace("/login");
  else {
    document.querySelector("#staff-loading").hidden = true;
    content.innerHTML = "";
    globalError(error);
  }
}
