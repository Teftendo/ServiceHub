import test, { afterEach } from "node:test";
import assert from "node:assert/strict";
import { trackingProgress } from "../frontend/js/tracking-ui.js";
import { activityChart } from "../frontend/js/activity-chart.js";
import { financeChart } from "../frontend/js/finance.js";
import { historyHtml } from "../frontend/js/repair-page.js";
import { repairPartsHtml } from "../frontend/js/repair-parts.js";
import { movementsTable } from "../frontend/js/inventory-ui.js";
import {
  api,
  ApiError,
  esc,
  cents,
  priceInput,
  money,
  setCsrf,
  submit,
  publicSettings,
} from "../frontend/js/common.js";

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
  setCsrf("");
});

test("finalized repairs keep part history and totals without stock action buttons", () => {
  const html = repairPartsHtml({
    status: "completed",
    currency: "EUR",
    labor_total_cents: 3000,
    parts_total_cents: 1010,
    total_cents: 4010,
    parts: [
      {
        id: 1,
        name: "<script>private</script>",
        sku: "QA-1",
        quantity: 1,
        state: "used",
        sale_price_cents: 1010,
      },
    ],
  });
  assert.ok(!html.includes("<script>"));
  assert.ok(!html.includes("data-part-action"));
  assert.ok(!html.includes('id="reserve-part"'));
  assert.match(html, /40\.10/);
  assert.match(html, /Used/);
});

test("movement history escapes stored reasons and shows the signed balance changes", () => {
  const html = movementsTable(
    [
      {
        id: 1,
        part_id: 2,
        name: "Part",
        sku: "QA-2",
        kind: "adjustment",
        quantity: 2,
        delta_on_hand: -2,
        delta_reserved: 0,
        on_hand_after: 3,
        reserved_after: 1,
        purchase_price_cents: 505,
        reason: '<img src=x onerror="x">',
        created_at: 1,
        actor: "Example Employee",
        supplier: null,
        repair_id: null,
      },
    ],
    "EUR",
  );
  assert.ok(!html.includes("<img"));
  assert.match(html, /-2 stock/);
  assert.match(html, /3 on hand/);
  assert.match(html, /Example Employee/);
  assert.match(html, /5\.05/);
});

test("tracking waiting stages reflect whether actual repair work has begun", () => {
  const beforeWork = trackingProgress("awaiting_parts", [
    { status: "diagnosing" },
  ]);
  const afterWork = trackingProgress("awaiting_parts", [
    { status: "in_progress" },
  ]);
  assert.equal((beforeWork.match(/is-done/g) || []).length, 1);
  assert.equal((afterWork.match(/is-done/g) || []).length, 2);
  assert.equal((afterWork.match(/aria-current="step"/g) || []).length, 1);
  assert.equal(
    (
      trackingProgress("diagnosing", [{ status: "ready" }]).match(/is-done/g) ||
      []
    ).length,
    1,
  );
});

test("cancelled tracking retains progress without claiming an active or completed stage", () => {
  const html = trackingProgress("cancelled", [
    { status: "received" },
    { status: "in_progress" },
    { status: "awaiting_parts" },
    { status: "cancelled" },
  ]);
  assert.equal((html.match(/is-done/g) || []).length, 2);
  assert.ok(!html.includes('aria-current="step"'));
  assert.match(html, /This repair was cancelled/);
});

test("activity chart handles empty and zero series and totals actual API values", () => {
  assert.match(activityChart([]), /No activity/);
  const zero = activityChart([
    { date: "2026-11-26", created: 0, completed: 0 },
  ]);
  assert.ok(!/NaN|Infinity/.test(zero));
  assert.match(zero, /Created 0 · Completed 0/);
  const html = activityChart([
    { date: '<svg onload="x">', created: 3, completed: 1 },
    { date: "2026-11-26", created: 2, completed: 4 },
  ]);
  assert.match(html, /Created 5 · Completed 5/);
  assert.ok(!html.includes("<svg onload="));
});

test("finance chart is CSP-safe and plots zero and negative values around its baseline", () => {
  assert.match(financeChart([], "EUR"), /No financial activity/);
  const html = financeChart(
    [
      { month: "2026-10", income_cents: 0, expense_cents: 0 },
      { month: "2026-11", income_cents: -2500, expense_cents: 1200 },
    ],
    "EUR",
  );
  assert.ok(!html.includes('style="'));
  assert.ok(!/NaN|Infinity/.test(html));
  assert.match(html, /finance-income/);
  assert.match(html, /Net payments -€25\.00/);
  const zeroBars = [...html.matchAll(/height="0"/g)];
  assert.equal(zeroBars.length, 2);
});

test("change history escapes saved differences and formats monetary values", () => {
  const html = historyHtml(
    [
      {
        id: 1,
        kind: "repair.item_updated",
        actor: '<img src=x onerror="x">',
        created_at: 1,
        details: {
          description: { before: "Old", after: "<script>alert(1)</script>" },
          unit_price_cents: { before: 100, after: 505 },
        },
      },
    ],
    "EUR",
  );
  assert.ok(!html.includes("<script>"));
  assert.ok(!html.includes("<img"));
  assert.match(html, /5\.05/);
  assert.match(html, /Old → &lt;script&gt;/);
});

test("escapes text and attributes before inserting database values into HTML", () => {
  assert.equal(
    esc(`<img src=x onerror="alert('x')">&`),
    "&lt;img src=x onerror=&quot;alert(&#39;x&#39;)&quot;&gt;&amp;",
  );
  assert.equal(esc(null), "");
});

test("converts decimal prices to exact integer cents", () => {
  assert.equal(cents("0.29"), 29);
  assert.equal(cents("12,05"), 1205);
  assert.equal(cents("1.1"), 110);
  assert.equal(cents("0"), 0);
  assert.equal(cents("1000000.00"), 100000000);
  assert.equal(priceInput(101), "1.01");
  assert.match(money(12345, "EUR"), /123\.45/);
});

for (const value of ["-1", "1.001", "1e3", "NaN", "", "1000000.01"]) {
  test(`rejects invalid price ${JSON.stringify(value)}`, () =>
    assert.throws(() => cents(value)));
}

test("JSON mutations send same-origin marker, credentials and session CSRF", async () => {
  let captured;
  globalThis.fetch = async (url, options) => {
    captured = { url, options };
    return { ok: true, json: async () => ({ saved: true }) };
  };
  setCsrf("test-synchronizer-token");
  assert.deepEqual(
    await api("/repairs/1/status", {
      method: "PATCH",
      body: { status: "diagnosing", version: 1 },
    }),
    { saved: true },
  );
  assert.equal(captured.url, "/api/v1/repairs/1/status");
  assert.equal(
    captured.options.headers["X-CSRF-Token"],
    "test-synchronizer-token",
  );
  assert.equal(captured.options.headers["X-ServiceHub-Request"], "1");
  assert.equal(captured.options.credentials, "same-origin");
  assert.equal(captured.options.cache, "no-store");
  assert.ok(captured.options.signal instanceof AbortSignal);
  assert.equal(JSON.parse(captured.options.body).version, 1);
});

test("GET requests do not copy the CSRF token into unrelated headers", async () => {
  let options;
  globalThis.fetch = async (_url, init) => {
    options = init;
    return { ok: true, json: async () => [] };
  };
  setCsrf("private-csrf-token");
  await api("/public/services");
  assert.equal(options.headers["X-CSRF-Token"], undefined);
  assert.equal(options.body, undefined);
});

test("turns validation responses into useful field errors", async () => {
  globalThis.fetch = async () => ({
    ok: false,
    status: 422,
    json: async () => ({
      detail: [{ loc: ["body", "email"], msg: "Invalid email" }],
    }),
  });
  await assert.rejects(
    api("/auth/login", { method: "POST", body: {} }),
    (error) =>
      error instanceof ApiError &&
      error.status === 422 &&
      error.message === "email: Invalid email",
  );
});

test("keeps unauthorized and rate limit errors actionable", async () => {
  for (const status of [401, 403, 409, 429, 503]) {
    globalThis.fetch = async () => ({
      ok: false,
      status,
      json: async () => ({ detail: "Try again later." }),
    });
    await assert.rejects(
      api("/dashboard"),
      (error) =>
        error.status === status && error.message === "Try again later.",
    );
  }
});

test("reports network failures and invalid JSON", async () => {
  globalThis.fetch = async () => {
    throw new TypeError("offline");
  };
  await assert.rejects(api("/dashboard"), (error) => error.status === 0);
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    json: async () => {
      throw new SyntaxError("broken JSON");
    },
  });
  await assert.rejects(api("/dashboard"), /unexpected response/);
});

test("submit exposes loading, restores the action and keeps server errors visible", async () => {
  const button = { disabled: false, textContent: "Save" };
  const form = { querySelector: () => button };
  const target = { textContent: "", dataset: {} };
  let release;
  const waiting = new Promise((resolve) => (release = resolve));
  const pending = submit(form, target, () => waiting);
  assert.equal(button.disabled, true);
  release();
  await pending;
  assert.equal(button.disabled, false);
  assert.equal(button.textContent, "Save");
  await submit(form, target, async () => {
    throw new Error("Version conflict");
  });
  assert.equal(target.textContent, "Version conflict");
  assert.equal(button.disabled, false);
});

test("workshop name, tagline and demo label come from the database response", async () => {
  const nodes = {
    "[data-workshop-name]": [{ textContent: "" }],
    "[data-workshop-tagline]": [{ textContent: "" }],
    "[data-demo]": [{ hidden: true }],
  };
  globalThis.document = {
    querySelectorAll: (selector) => nodes[selector] || [],
  };
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => ({
      name: "Fictional workshop",
      tagline: "Repair with care.",
      is_demo: true,
    }),
  });
  await publicSettings();
  assert.equal(
    nodes["[data-workshop-name]"][0].textContent,
    "Fictional workshop",
  );
  assert.equal(
    nodes["[data-workshop-tagline]"][0].textContent,
    "Repair with care.",
  );
  assert.equal(nodes["[data-demo]"][0].hidden, false);
  delete globalThis.document;
});
