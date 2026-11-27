import test, { afterEach } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { setTimeout as delay } from "node:timers/promises";
import { JSDOM, VirtualConsole } from "jsdom";
import { repairPage } from "../frontend/js/repair-page.js";
import { createRepairDialog } from "../frontend/js/repair-create.js";
import { customerViews } from "../frontend/js/customers.js";
import { inventoryViews } from "../frontend/js/inventory.js";
import { financeViews } from "../frontend/js/finance.js";

const now = Math.floor(Date.now() / 1000);
const person = {
  id: 1,
  name: "Example Customer",
  email: "customer@example.com",
  phone: "",
  created_at: now,
  updated_at: now,
  version: 1,
};
const user = {
  id: 1,
  name: "Admin",
  email: "admin@example.com",
  role: "admin",
  is_active: true,
};
const settings = {
  name: "Example Workshop",
  tagline: "Phone and computer repairs",
  is_demo: false,
  currency: "EUR",
};
const originalFetch = globalThis.fetch,
  originalFormData = globalThis.FormData;
let dom;
afterEach(() => {
  dom?.window.close();
  delete globalThis.document;
  delete globalThis.window;
  delete globalThis.location;
  delete globalThis.history;
  globalThis.fetch = originalFetch;
  globalThis.FormData = originalFormData;
});

function mount(
  path = "/staff",
  html = '<main id="workspace-content"></main><dialog id="editor-dialog"><h2 id="dialog-title"></h2><div id="dialog-error"></div><div id="dialog-content"></div></dialog>',
) {
  dom = new JSDOM(html, {
    url: "http://localhost" + path,
    virtualConsole: new VirtualConsole(),
  });
  const { window } = dom;
  const navigation = [];
  globalThis.window = window;
  globalThis.document = window.document;
  globalThis.FormData = window.FormData;
  globalThis.history = window.history;
  globalThis.location = {
    get pathname() {
      return window.location.pathname;
    },
    get hash() {
      return window.location.hash;
    },
    set hash(value) {
      window.location.hash = value;
    },
    get origin() {
      return window.location.origin;
    },
    assign: (value) => navigation.push(value),
    replace: (value) => navigation.push(value),
  };
  window.HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  window.HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  const content = document.querySelector("#workspace-content"),
    dialog = document.querySelector("#editor-dialog");
  const notifications = [];
  return {
    content,
    dialog,
    user,
    settings,
    assignees: [{ id: 2, name: "Assigned Technician" }],
    navigation,
    notifications,
    heading: (title, description, action = "") =>
      `<h1>${title}</h1><p>${description}</p>${action}`,
    openDialog: (title, html) => {
      document.querySelector("#dialog-title").textContent = title;
      document.querySelector("#dialog-content").innerHTML = html;
      dialog.open = true;
    },
    toast: (message) => notifications.push(message),
    fail: (error) => notifications.push(error.message),
    isCurrent: () => true,
  };
}
function repair() {
  return {
    id: 1,
    reference: "SH-TEST",
    device: "Example laptop",
    category: "laptop",
    issue: "An example display issue.",
    status: "diagnosing",
    version: 1,
    customer: person,
    assignee: { id: 2, name: "Assigned Technician" },
    internal_notes: "Saved notes",
    service_id: null,
    currency: "EUR",
    created_at: now,
    updated_at: now,
    total_cents: 1000,
    items: [
      { id: 1, description: "Diagnosis", quantity: 1, unit_price_cents: 1000 },
    ],
    history: [{ status: "received", created_at: now }],
    comments: [],
    changes: [],
    tracking_path: "/track#" + "a".repeat(43),
    allowed_statuses: ["in_progress", "cancelled"],
  };
}
function mockFetch(handler) {
  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    const path = new URL(url, "http://localhost").pathname.replace(
      "/api/v1",
      "",
    );
    const body = options.body ? JSON.parse(options.body) : null;
    calls.push({ path, body, options, url });
    const result = await handler(path, options.method || "GET", body, url);
    return { ok: true, status: 200, json: async () => structuredClone(result) };
  };
  return calls;
}
async function waitFor(predicate) {
  for (let attempt = 0; attempt < 150; attempt++) {
    if (predicate()) return;
    await delay(10);
  }
  throw new Error("Expected form/page update did not occur");
}
function send(form) {
  form.dispatchEvent(
    new dom.window.Event("submit", { bubbles: true, cancelable: true }),
  );
}

test("existing workspace boots with live counts, activity chart and customer navigation", async () => {
  const html = await readFile(
    new URL("../frontend/pages/staff.html", import.meta.url),
    "utf8",
  );
  const ctx = mount("/staff", html);
  mockFetch((path) => {
    if (path === "/auth/me") return { user, csrf_token: "fixture-csrf" };
    if (path === "/public/settings") return settings;
    if (path === "/assignees") return [];
    if (path === "/dashboard")
      return {
        total_repairs: 12,
        active_repairs: 6,
        new_repairs: 2,
        completed_repairs: 5,
        ready_repairs: 1,
        statuses: { received: 2 },
        recent: [],
        activity: [
          { date: "2026-11-25", created: 2, completed: 1 },
          { date: "2026-11-26", created: 1, completed: 2 },
        ],
      };
    throw new Error(path);
  });
  await import(`../frontend/js/staff.js?case=${crypto.randomUUID()}`);
  assert.match(ctx.content.textContent, /Active repairs6/);
  assert.equal(ctx.content.querySelectorAll(".metric").length, 4);
  assert.equal(ctx.content.querySelectorAll(".activity-chart .chart-bar").length, 4);
  assert.equal(document.querySelector('[data-view="customers"]').hidden, false);
  assert.equal(
    document.querySelector('[data-view="repairs"]').getAttribute("href"),
    "/staff#repairs",
  );
});

test("viewer navigation and repair details expose no write actions", async () => {
  const html = await readFile(
    new URL("../frontend/pages/staff.html", import.meta.url),
    "utf8",
  );
  const viewer = { ...user, id: 9, name: "Demo Viewer", role: "viewer" };
  const ctx = mount("/staff", html);
  mockFetch((path) => {
    if (path === "/auth/me") return { user: viewer, csrf_token: "fixture-csrf" };
    if (path === "/public/settings") return { ...settings, is_demo: true };
    if (path === "/assignees") return [];
    if (path === "/dashboard")
      return {
        total_repairs: 1,
        active_repairs: 1,
        new_repairs: 1,
        completed_repairs: 0,
        ready_repairs: 0,
        statuses: { received: 1 },
        recent: [],
        activity: [],
      };
    throw new Error(path);
  });
  await import(`../frontend/js/staff.js?case=${crypto.randomUUID()}`);
  for (const view of ["customers", "inventory", "finances", "invoices"])
    assert.equal(document.querySelector(`[data-view="${view}"]`).hidden, false);
  assert.equal(document.querySelector('[data-view="team"]').hidden, true);
  assert.equal(document.querySelector("[data-no-viewer]").hidden, true);
  assert.equal(document.querySelector("#overview-new-repair"), null);
  assert.equal(document.querySelector("#workspace-role").textContent, "Viewer");

  ctx.user = viewer;
  ctx.readOnly = true;
  ctx.finance = { renderRepairFinance: async () => {} };
  mockFetch(() => repair());
  await repairPage(ctx, 1);
  for (const selector of [
    "#status-form",
    "#notes-form",
    "#comment-form",
    "#item-form",
    "#reserve-part",
    "#replace-link",
    "#edit-order",
  ])
    assert.equal(document.querySelector(selector), null, selector);
});

test("technician page preserves the assigned employee when saving notes after status changes", async () => {
  const ctx = mount("/staff/repairs/1");
  ctx.user = { ...user, id: 2, role: "technician" };
  let row = repair();
  const calls = mockFetch((path, method, body) => {
    if (method === "PATCH" && path.endsWith("/status")) {
      row = {
        ...row,
        status: body.status,
        version: 2,
        allowed_statuses: ["testing"],
      };
      return row;
    }
    if (method === "PATCH") {
      row = { ...row, internal_notes: body.internal_notes, version: 3 };
      return row;
    }
    return row;
  });
  await repairPage(ctx, 1);
  document.querySelector("#notes-form textarea").value =
    "Unsaved notes retained during status update";
  send(document.querySelector("#status-form"));
  await waitFor(
    () =>
      document.querySelector(".repair-title .badge")?.textContent ===
      "In progress",
  );
  assert.equal(
    document.querySelector("#notes-form textarea").value,
    "Unsaved notes retained during status update",
  );
  assert.equal(document.querySelector("#notes-form select").value, "2");
  send(document.querySelector("#notes-form"));
  await waitFor(() =>
    calls.some(
      (call) =>
        call.body?.internal_notes ===
        "Unsaved notes retained during status update",
    ),
  );
  assert.equal(
    calls.find((call) => call.body?.internal_notes).body.assigned_to_id,
    2,
  );
});

test("public comment selector sends the chosen visibility and clears only the saved draft", async () => {
  const ctx = mount("/staff/repairs/1");
  let row = repair();
  const calls = mockFetch((path, method, body) => {
    if (path.endsWith("/comments")) {
      row = {
        ...row,
        version: 2,
        comments: [
          {
            id: 1,
            body: body.body,
            visibility: body.visibility,
            author: "Admin",
            created_at: now,
          },
        ],
      };
      return row;
    }
    return row;
  });
  await repairPage(ctx, 1);
  document.querySelector("#notes-form textarea").value =
    "Keep this private draft";
  const form = document.querySelector("#comment-form");
  form.elements.visibility.value = "public";
  form.elements.body.value = "The replacement display has arrived.";
  send(form);
  await waitFor(() => document.querySelector(".comment"));
  assert.equal(
    calls.find((call) => call.path.endsWith("/comments")).body.visibility,
    "public",
  );
  assert.equal(document.querySelector("#comment-form textarea").value, "");
  assert.equal(
    document.querySelector("#notes-form textarea").value,
    "Keep this private draft",
  );
});

test("stored comment HTML is rendered as text rather than inserted as executable markup", async () => {
  const ctx = mount("/staff/repairs/1");
  const row = repair();
  row.comments = [
    {
      id: 1,
      visibility: "public",
      body: '<img src=x onerror="alert(1)">',
      author: "Admin",
      created_at: now,
    },
  ];
  mockFetch(() => row);
  await repairPage(ctx, 1);
  assert.equal(document.querySelector(".comments-list img"), null);
  assert.match(document.querySelector(".comments-list").textContent, /<img/);
});

test("creating an order with a new customer sends one valid nested request and navigates to its card", async () => {
  const ctx = mount();
  const calls = mockFetch((path, method, body) => {
    if (path === "/services") return [];
    if (path === "/customers") return { items: [], total: 0 };
    if (path === "/repairs" && method === "POST") return { id: 42 };
    throw new Error(path);
  });
  await createRepairDialog(ctx);
  await delay(0);
  const form = document.querySelector("#staff-repair-form");
  form.elements.customer_mode.value = "new";
  form.elements.customer_mode.dispatchEvent(new dom.window.Event("change"));
  form.elements.customer_name.value = "Fictional User";
  form.elements.customer_email.value = "fiction@example.com";
  form.elements.device.value = "Example console";
  form.elements.category.value = "console";
  form.elements.issue.value = "The console does not display an image.";
  form.elements.estimate.value = "99.95";
  assert.equal(form.querySelector("[data-customer-select]").required, false);
  assert.equal(form.elements.customer_email.required, true);
  send(form);
  await waitFor(() => ctx.navigation.length);
  const request = calls.find((call) => call.path === "/repairs").body;
  assert.equal(request.estimate_cents, 9995);
  assert.equal(request.customer.email, "fiction@example.com");
  assert.equal("customer_id" in request, false);
  assert.equal(ctx.navigation[0], "/staff/repairs/42");
});

test("customer editor posts the current version and refreshes the saved profile", async () => {
  const ctx = mount("/staff/customers/1");
  let row = {
    ...person,
    repair_count: 0,
    active_repairs: 0,
    completed_repairs: 0,
  };
  const calls = mockFetch((path, method, body) => {
    if (path.endsWith("/repairs"))
      return { items: [], total: 0, page: 1, page_size: 10 };
    if (method === "PATCH") {
      row = { ...row, ...body, version: 2 };
      return row;
    }
    return row;
  });
  const views = customerViews({ ...ctx, newRepair: async () => {} });
  await views.renderCard(1);
  document.querySelector("#edit-customer").click();
  const form = document.querySelector("#customer-form");
  form.elements.name.value = "Updated Fictional Customer";
  send(form);
  await waitFor(
    () =>
      ctx.content.querySelector("h1")?.textContent ===
      "Updated Fictional Customer",
  );
  assert.equal(
    calls.find((call) => call.options.method === "PATCH").body.version,
    1,
  );
});

function stockPart() {
  return {
    id: 8,
    sku: "QA-BAT",
    name: "Example battery",
    description: "Battery for testing",
    category: "smartphone",
    compatible_models: ["Example phone"],
    purchase_price_cents: 505,
    sale_price_cents: 1010,
    minimum_stock: 2,
    supplier_id: null,
    supplier: null,
    is_active: true,
    on_hand: 5,
    reserved: 1,
    available: 4,
    availability: "in_stock",
    version: 3,
  };
}
const emptyPage = (size = 20) => ({
  items: [],
  total: 0,
  page: 1,
  page_size: size,
});

test("part editor sends integer prices, models and one opening operation key", async () => {
  const ctx = mount();
  const calls = mockFetch((path, method) => {
    if (path === "/inventory/suppliers") return emptyPage(50);
    if (path === "/inventory/dashboard")
      return {
        total_skus: 0,
        total_units: 0,
        reserved_units: 0,
        stock_value_cents: 0,
        low_stock: 0,
        out_of_stock: 0,
      };
    if (path === "/inventory/parts" && method === "POST") return { id: 8 };
    if (path === "/inventory/parts") return emptyPage(15);
    throw new Error(path);
  });
  const views = inventoryViews(ctx);
  await views.renderInventory();
  document.querySelector("#new-part").click();
  await waitFor(() => document.querySelector("#part-form"));
  const form = document.querySelector("#part-form");
  Object.assign(form.elements.sku, { value: "QA-BAT" });
  form.elements.name.value = "Example battery";
  form.elements.purchase.value = "5.05";
  form.elements.sale.value = "10.10";
  form.elements.models.value = "Example phone\nExample phone Pro";
  form.elements.opening_quantity.value = "4";
  send(form);
  await waitFor(() => ctx.navigation.length);
  const body = calls.find((call) => call.options.method === "POST").body;
  assert.equal(body.purchase_price_cents, 505);
  assert.equal(body.sale_price_cents, 1010);
  assert.deepEqual(body.compatible_models, [
    "Example phone",
    "Example phone Pro",
  ]);
  assert.equal(body.opening_quantity, 4);
  assert.match(body.request_key, /^[0-9a-f-]{36}$/);
  assert.equal(ctx.navigation[0], "/staff/parts/8");
});

test("stock adjustment retains its idempotency key after a failed response", async () => {
  const ctx = mount("/staff/parts/8");
  let part = stockPart(),
    attempts = 0;
  const calls = mockFetch((path, method, body) => {
    if (path === "/inventory/suppliers" || path === "/inventory/movements")
      return emptyPage();
    if (path.endsWith("/movements") && method === "POST") {
      if (++attempts === 1)
        throw new TypeError("Connection lost after submitting");
      part = { ...part, on_hand: 3, available: 2, version: 4 };
      return part;
    }
    return part;
  });
  await inventoryViews(ctx).renderPart(8);
  document.querySelector("#stock-movement").click();
  await waitFor(() => document.querySelector("#stock-form"));
  const form = document.querySelector("#stock-form");
  form.elements.kind.value = "adjustment";
  form.elements.kind.dispatchEvent(new dom.window.Event("change"));
  form.elements.quantity.value = "-2";
  form.elements.reason.value = "Cycle count correction";
  assert.equal(form.elements.quantity.min, "-1000000");
  assert.equal(form.querySelector("[data-receipt-fields]").hidden, true);
  send(form);
  await waitFor(() => document.querySelector("#stock-message")?.textContent);
  assert.equal(form.querySelector('[type="submit"]').disabled, false);
  send(form);
  await waitFor(() => ctx.notifications.includes("Stock movement recorded."));
  const requests = calls.filter((call) => call.options.method === "POST");
  assert.equal(requests.length, 2);
  assert.deepEqual(requests[0].body, requests[1].body);
  assert.equal(requests[0].body.quantity, -2);
  assert.equal("purchase_price_cents" in requests[0].body, false);
});

test("inventory filters reach the API and search resets pagination", async () => {
  const ctx = mount();
  const part = stockPart();
  const calls = mockFetch((path, method, body, url) => {
    if (path === "/inventory/suppliers") return emptyPage();
    if (path === "/inventory/dashboard")
      return {
        total_skus: 16,
        total_units: 20,
        reserved_units: 1,
        stock_value_cents: 505,
        low_stock: 1,
        out_of_stock: 0,
      };
    const params = new URL(url, "http://localhost").searchParams;
    return {
      items: [part],
      total: 16,
      page: Number(params.get("page")),
      page_size: 15,
    };
  });
  const views = inventoryViews(ctx);
  await views.renderInventory(2);
  const form = document.querySelector("#parts-filters");
  form.elements.q.value = "QA-BAT";
  form.elements.sort.value = "price_desc";
  form.elements.availability.value = "low";
  send(form);
  await waitFor(
    () => calls.filter((call) => call.path === "/inventory/parts").length === 2,
  );
  const last = calls.filter((call) => call.path === "/inventory/parts").at(-1);
  // Verify through fetch URL as well as the resulting controls.
  await waitFor(() => document.querySelector("#parts-filters") !== form);
  assert.equal(
    document.querySelector("#parts-filters").elements.sort.value,
    "price_desc",
  );
  assert.match(ctx.content.textContent, /Page 1 of 2/);
  const query = new URL(last.url, "http://localhost").searchParams;
  assert.equal(query.get("page"), "1");
  assert.equal(query.get("q"), "QA-BAT");
  assert.equal(query.get("sort"), "price_desc");
  assert.equal(query.get("availability"), "low");
});

test("repair reservation sends the selected stock version and preserves note drafts", async () => {
  const ctx = mount("/staff/repairs/1");
  let row = {
    ...repair(),
    parts: [],
    labor_total_cents: 1000,
    parts_total_cents: 0,
  };
  const part = stockPart();
  const calls = mockFetch((path, method, body) => {
    if (path.endsWith("/available-parts"))
      return { items: [part], total: 1, page: 1, page_size: 50 };
    if (path.endsWith("/parts") && method === "POST") {
      row = {
        ...row,
        version: 2,
        total_cents: 3020,
        parts_total_cents: 2020,
        parts: [
          {
            id: 1,
            part_id: part.id,
            sku: part.sku,
            name: part.name,
            quantity: body.quantity,
            state: "reserved",
            sale_price_cents: 1010,
          },
        ],
      };
    }
    return row;
  });
  await repairPage(ctx, 1);
  document.querySelector("#notes-form textarea").value =
    "Unsaved technician note";
  document.querySelector("#reserve-part").click();
  await waitFor(
    () => document.querySelector("#reserve-form select")?.options.length === 2,
  );
  const form = document.querySelector("#reserve-form");
  form.elements.part_id.value = String(part.id);
  form.elements.part_id.dispatchEvent(new dom.window.Event("change"));
  form.elements.quantity.value = "2";
  send(form);
  await waitFor(() => ctx.notifications.includes("Part reserved."));
  const body = calls.find((call) => call.options.method === "POST").body;
  assert.equal(body.part_version, 3);
  assert.equal(body.version, 1);
  assert.equal(body.quantity, 2);
  assert.match(document.querySelector(".cost-breakdown").textContent, /30\.20/);
  assert.equal(
    document.querySelector("#notes-form textarea").value,
    "Unsaved technician note",
  );
});

test("archiving uses the versioned catalog endpoint without sending a balance override", async () => {
  const ctx = mount("/staff/parts/8");
  let part = stockPart();
  const calls = mockFetch((path, method, body) => {
    if (path === "/inventory/movements") return emptyPage();
    if (method === "PATCH") part = { ...part, ...body, version: 4 };
    return part;
  });
  await inventoryViews(ctx).renderPart(8);
  document.querySelector("#archive-part").click();
  await waitFor(
    () => document.querySelector("#archive-part")?.textContent === "Restore",
  );
  const body = calls.find((call) => call.options.method === "PATCH").body;
  assert.equal(body.version, 3);
  assert.equal(body.is_active, false);
  assert.equal("on_hand" in body, false);
  assert.equal("reserved" in body, false);
});

test("finance dashboard renders actual API totals and applies the chosen period", async () => {
  const ctx = mount();
  const calls = mockFetch(() => ({
    received_cents: 14321,
    refunds_cents: 1200,
    expenses_cents: 3100,
    net_cash_flow_cents: 10021,
    unpaid_invoices_cents: 800,
    repair_cost_cents: 2000,
    gross_profit_cents: 7000,
    monthly: [{ month: "2026-11", income_cents: 13121, expense_cents: 3100 }],
    top_services: [{ name: "Display replacement", completed: 2 }],
    expense_categories: [{ category: "rent", amount_cents: 3100 }],
    repair_profitability: [
      {
        repair_id: 1,
        reference: "SH-ONE",
        revenue_cents: 9000,
        cost_cents: 2000,
        gross_profit_cents: 7000,
      },
    ],
  }));
  const views = financeViews(ctx);
  await views.renderDashboard();
  assert.match(ctx.content.textContent, /€143\.21/);
  assert.match(ctx.content.textContent, /Display replacement/);
  assert.equal(ctx.content.querySelectorAll(".financial-chart svg").length, 1);
  assert.equal(ctx.content.querySelectorAll(".financial-chart .chart-bar").length, 2);
  const form = ctx.content.querySelector("#finance-period");
  form.elements.start.value = "2026-11-01";
  form.elements.end.value = "2026-11-30";
  send(form);
  await waitFor(() => calls.length === 2);
  const params = new URL(calls.at(-1).url, "http://localhost").searchParams;
  assert.equal(params.get("start"), "1793491200");
  assert.equal(params.get("end"), "1796083200");
});

test("corrected payments have no dead correction action", async () => {
  const ctx = mount();
  mockFetch(() => ({
    items: [
      {
        id: 1,
        repair_id: 2,
        kind: "received",
        amount_cents: 1000,
        method: "cash",
        reason: "",
        actor: "Admin",
        created_at: now,
        is_corrected: true,
      },
      {
        id: 2,
        repair_id: 2,
        kind: "correction_replacement",
        amount_cents: 900,
        method: "card",
        reason: "Fix",
        actor: "Admin",
        created_at: now,
        is_corrected: false,
      },
    ],
    total: 2,
    page: 1,
    page_size: 20,
  }));
  await financeViews(ctx).renderPayments();
  assert.equal(ctx.content.querySelectorAll("[data-correct]").length, 1);
  assert.equal(
    ctx.content.querySelector("[data-correct]").dataset.correct,
    "2",
  );
});

test("invoice form sends tax and discount inputs without client-supplied totals", async () => {
  const ctx = mount();
  const calls = mockFetch(() => ({ id: 7 }));
  await financeViews(ctx).invoiceDialog(3);
  const form = document.querySelector("#invoice-form");
  form.elements.discount.value = "5.25";
  form.elements.tax.value = "17.50";
  send(form);
  await waitFor(() => ctx.navigation.length === 1);
  const request = calls.find((call) => call.options.method === "POST");
  assert.equal(request.body.repair_id, 3);
  assert.equal(request.body.discount_cents, 525);
  assert.equal(request.body.tax_rate_bps, 1750);
  assert.equal("total_cents" in request.body, false);
  assert.equal(ctx.navigation[0], "/staff/invoices/7");
});

test("issued invoice removes quote editing and part reservation controls", async () => {
  const ctx = mount("/staff/repairs/1");
  const row = { ...repair(), quote_locked: true, parts: [] };
  mockFetch(() => row);
  await repairPage(ctx, 1);
  assert.equal(ctx.content.querySelector("#item-form"), null);
  assert.equal(ctx.content.querySelector("#reserve-part"), null);
  assert.equal(ctx.content.querySelector("[data-edit-item]"), null);
  assert.match(
    ctx.content.textContent,
    /issued invoice locks quoted work and parts/,
  );
  assert.ok(ctx.content.querySelector("#comment-form"));
});

for (const enabled of [false, true]) {
  test(`demo entry availability ${enabled} and passwordless navigation`, async () => {
    const html = await readFile(new URL("../frontend/pages/login.html", import.meta.url), "utf8");
    const ctx = mount("/login", html);
    const calls = mockFetch((path, method) => {
      if (path === "/public/settings") return settings;
      if (path === "/auth/demo" && method === "GET") return { enabled };
      if (path === "/auth/demo" && method === "POST") return { user: { role: "viewer" } };
      throw new Error(path);
    });
    await import(`../frontend/js/login.js?case=${crypto.randomUUID()}`);
    await delay(20);
    assert.equal(document.querySelector("#demo-form").hidden, !enabled);
    if (enabled) {
      document.querySelector("#demo-button").click();
      await waitFor(() => ctx.navigation.includes("/staff"));
      const request = calls.find((call) => call.options.method === "POST");
      assert.equal(request.path, "/auth/demo");
      assert.deepEqual(request.body, {});
      assert.equal(request.options.headers["X-ServiceHub-Request"], "1");
    }
  });
}
