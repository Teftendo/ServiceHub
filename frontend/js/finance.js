import {
  api,
  esc,
  money,
  cents,
  priceInput,
  date,
  dateTime,
  submit,
} from "./common.js";
import { pagination } from "./workspace-ui.js";

const expenseCategories = {
  parts_purchase: "Parts purchase",
  rent: "Rent",
  equipment: "Equipment",
  transport: "Transport",
  other: "Other",
};
const paymentMethods = {
  cash: "Cash",
  card: "Card",
  bank_transfer: "Bank transfer",
};
const statusLabels = {
  draft: "Draft",
  issued: "Issued",
  partially_paid: "Partially paid",
  paid: "Paid",
  overdue: "Overdue",
  cancelled: "Cancelled",
};
const choices = (options, selected = "") =>
  Object.entries(options)
    .map(
      ([key, label]) =>
        `<option value="${key}" ${key === selected ? "selected" : ""}>${label}</option>`,
    )
    .join("");
const query = (values) =>
  new URLSearchParams(
    Object.fromEntries(
      Object.entries(values).filter(
        ([, value]) => value !== "" && value != null,
      ),
    ),
  );
const dayInput = (stamp) => new Date(stamp * 1000).toISOString().slice(0, 10);
const dayStamp = (value) =>
  Math.floor(new Date(`${value}T00:00:00Z`).getTime() / 1000);
const dateField = (name, stamp) =>
  `<input name="${name}" type="date" value="${dayInput(stamp)}" required>`;
const status = (value) =>
  `<span class="finance-status finance-${esc(value)}">${esc(statusLabels[value] || value)}</span>`;

export function financeChart(rows, currency) {
  if (!rows.length)
    return '<p class="empty">No financial activity in this period.</p>';
  const width = 920,
    height = 250,
    left = 58,
    right = 12,
    top = 12,
    bottom = height - 38,
    plotHeight = bottom - top,
    groupWidth = (width - left - right) / rows.length,
    barWidth = Math.max(3, Math.min(18, groupWidth * 0.3));
  const values = rows.flatMap((row) => [
    Number(row.income_cents),
    Number(row.expense_cents),
  ]);
  const minimum = Math.min(0, ...values);
  let maximum = Math.max(0, ...values);
  if (minimum === maximum) maximum = 1;
  const scale = maximum - minimum;
  const y = (value) => top + ((maximum - value) / scale) * plotHeight;
  const baseline = y(0);
  const ticks = [...new Set([maximum, 0, minimum])].sort((a, b) => b - a);
  const bar = (value, x, className) => {
    const end = y(value);
    return `<rect class="chart-bar ${className}" x="${x}" y="${Math.min(baseline, end)}" width="${barWidth}" height="${Math.abs(end - baseline)}" rx="2"></rect>`;
  };

  return `<div class="chart-legend"><span class="legend-created">Net payments</span><span class="legend-completed">Expenses</span></div><div class="activity-chart financial-chart"><svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Net payments and expenses by month"><title>Net payments and expenses, ${rows.length} months</title>${ticks
    .map(
      (value) =>
        `<line class="chart-grid" x1="${left}" y1="${y(value)}" x2="${width - right}" y2="${y(value)}"></line><text class="chart-axis" x="4" y="${y(value) + 4}">${esc(money(value, currency))}</text>`,
    )
    .join("")}${rows
    .map((row, index) => {
      const center = left + groupWidth * index + groupWidth / 2;
      const income = Number(row.income_cents);
      const expense = Number(row.expense_cents);
      return `<g tabindex="0" aria-label="${esc(row.month)}: net payments ${esc(money(income, currency))}, expenses ${esc(money(expense, currency))}"><title>${esc(row.month)} · Net payments ${esc(money(income, currency))} · Expenses ${esc(money(expense, currency))}</title>${bar(income, center - barWidth - 1, "chart-created finance-income")}${bar(expense, center + 1, "chart-completed finance-expense")}<text class="chart-axis chart-day" x="${center}" y="${height - 8}" text-anchor="middle">${esc(row.month)}</text></g>`;
    })
    .join("")}</svg></div>`;
}

export function financeViews(context) {
  const {
    content,
    settings,
    heading,
    openDialog,
    dialog,
    toast,
    fail,
    isCurrent,
    readOnly,
  } = context;
  const currency = settings.currency;
  let sequence = 0,
    paymentPage = 1,
    expensePage = 1,
    invoicePage = 1;
  let paymentFilter = { repair_id: "" };
  let expenseFilter = { q: "", category: "", sort: "newest" };
  let invoiceFilter = { q: "", state: "" };
  let range = {
    start: dayStamp(dayInput(Math.floor(Date.now() / 1000) - 90 * 86400)),
    end: dayStamp(dayInput(Math.floor(Date.now() / 1000) + 86400)),
  };

  function showError(error) {
    fail(error);
  }
  function bindPage(data, previous, next, render, set) {
    content.querySelector(`#${previous}`)?.addEventListener("click", () => {
      set(data.page - 1);
      render().catch(showError);
    });
    content.querySelector(`#${next}`)?.addEventListener("click", () => {
      set(data.page + 1);
      render().catch(showError);
    });
  }
  function formSubmit(id, build, url, method, done) {
    const form = dialog.querySelector(`#${id}`);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, dialog.querySelector("#finance-form-message"), async () => {
        const result = await api(url, { method, body: build(form) });
        dialog.close();
        toast("Saved.");
        await done(result);
      });
    });
  }
  const methodField = (selected = "card") =>
    `<label>Method<select name="method">${choices(paymentMethods, selected)}</select></label>`;

  async function renderDashboard() {
    const run = ++sequence;
    const data = await api(`/finances/dashboard?${query(range)}`);
    if (!isCurrent("finances") || run !== sequence) return;
    content.innerHTML =
      heading(
        "Finances",
        "Cash movement and completed, invoiced repair margin.",
      ) +
      `<form id="finance-period" class="toolbar"><label>From${dateField("start", range.start)}</label><label>To${dateField("end", range.end - 86400)}</label><button class="button secondary" type="submit">Apply</button></form>` +
      `<dl class="metrics finance-metrics">${[
        ["Payments received", data.received_cents],
        ["Refunds & reversals", data.refunds_cents],
        ["Expenses", data.expenses_cents],
        ["Net cash flow", data.net_cash_flow_cents],
        ["Unpaid invoices issued in period", data.unpaid_invoices_cents],
        ["Repair costs", data.repair_cost_cents],
        ["Gross repair profit", data.gross_profit_cents],
      ]
        .map(
          ([label, value]) =>
            `<div class="metric"><dt>${label}</dt><dd class="money-metric">${esc(money(value, currency))}</dd></div>`,
        )
        .join("")}</dl>` +
      `<section class="panel"><h2>Income & expenses</h2>${financeChart(data.monthly, currency)}</section>` +
      `<div class="finance-grid"><section class="panel"><h2>Popular services</h2>${data.top_services.map((item) => `<p class="finance-pair"><span>${esc(item.name)}</span><strong>${item.completed}</strong></p>`).join("") || '<p class="empty">No completed repairs in this period.</p>'}</section><section class="panel"><h2>Expense categories</h2>${data.expense_categories.map((item) => `<p class="finance-pair"><span>${esc(expenseCategories[item.category])}</span><strong>${esc(money(item.amount_cents, currency))}</strong></p>`).join("") || '<p class="empty">No expenses in this period.</p>'}</section></div>` +
      `<section class="table-panel"><div class="table-heading"><h2>Completed repair margins</h2></div><div class="table-scroll"><table><thead><tr><th>Repair</th><th>Invoiced</th><th>Cost</th><th>Gross profit</th></tr></thead><tbody>${data.repair_profitability.map((item) => `<tr><td><a class="inline-link" href="/staff/repairs/${item.repair_id}">${esc(item.reference)}</a></td><td>${esc(money(item.revenue_cents, currency))}</td><td>${esc(money(item.cost_cents, currency))}</td><td>${esc(money(item.gross_profit_cents, currency))}</td></tr>`).join("") || '<tr><td colspan="4" class="empty">No completed, invoiced repairs in this period.</td></tr>'}</tbody></table></div></section>` +
      `<section class="panel"><h2>CSV export</h2><div class="actions">${["payments", "expenses", "invoices"].map((kind) => `<a class="button secondary small-button" href="/api/v1/finances/export.csv?kind=${kind}&${query(range)}">${kind[0].toUpperCase() + kind.slice(1)} CSV</a>`).join("")}</div></section>`;
    content
      .querySelector("#finance-period")
      .addEventListener("submit", (event) => {
        event.preventDefault();
        const values = Object.fromEntries(new FormData(event.target));
        range = {
          start: dayStamp(values.start),
          end: dayStamp(values.end) + 86400,
        };
        renderDashboard().catch(showError);
      });
  }

  async function paymentDialog(
    kind,
    repairId = "",
    original = null,
    done = renderPayments,
  ) {
    const correction = kind === "correct";
    openDialog(
      correction
        ? "Correct payment"
        : kind === "refund"
          ? "Record refund"
          : "Record payment",
      `<form id="payment-form" method="post">${correction ? `<p class="muted small">Original ${esc(money(original.amount_cents, currency))} · ${esc(paymentMethods[original.method])}</p>` : `<label>Repair ID<input name="repair_id" type="number" min="1" value="${esc(repairId)}" required></label>`}<label>${correction ? "Correct amount" : "Amount"} (${esc(currency)})<input name="amount" inputmode="decimal" value="${correction ? priceInput(original.amount_cents) : "0.00"}" required></label>${methodField(original?.method)}<label>Reason<input name="reason" maxlength="500" minlength="${kind === "receipt" ? 0 : 3}" ${kind === "receipt" ? "" : "required"}></label><p id="finance-form-message" class="form-message" role="status"></p><button class="button primary" type="submit">${correction ? "Save correction" : kind === "refund" ? "Record refund" : "Record payment"}</button></form>`,
    );
    const key = crypto.randomUUID();
    formSubmit(
      "payment-form",
      (form) => ({
        request_key: key,
        ...(correction
          ? {}
          : { repair_id: Number(form.elements.repair_id.value) }),
        amount_cents:
          correction &&
          /^0(?:[.,]0{1,2})?$/.test(form.elements.amount.value.trim())
            ? 0
            : cents(form.elements.amount.value),
        method: form.elements.method.value,
        reason: form.elements.reason.value,
      }),
      correction
        ? `/finances/payments/${original.id}/correct`
        : kind === "refund"
          ? "/finances/refunds"
          : "/finances/payments",
      "POST",
      done,
    );
  }

  async function renderPayments() {
    const run = ++sequence;
    const data = await api(
      `/finances/payments?${query({ ...paymentFilter, page: paymentPage })}`,
    );
    if (!isCurrent("payments") || run !== sequence) return;
    content.innerHTML =
      heading(
        "Payments",
        "Recorded receipts, refunds and corrections.",
        '<div class="actions"><button id="new-payment" class="button primary">Record payment</button><button id="new-refund" class="button secondary">Record refund</button></div>',
      ) +
      `<form id="payment-filter" class="toolbar"><label>Repair ID<input name="repair_id" type="number" min="1" value="${esc(paymentFilter.repair_id)}" placeholder="All repairs"></label><button type="submit" class="button secondary">Apply</button><button type="reset" class="button secondary">Reset</button></form>` +
      `<section class="table-panel"><div class="table-scroll"><table><thead><tr><th>Date</th><th>Repair</th><th>Type</th><th>Amount</th><th>Method</th><th>Employee</th><th></th></tr></thead><tbody>${data.items.map((row) => `<tr><td>${esc(dateTime(row.created_at))}</td><td><a class="inline-link" href="/staff/repairs/${row.repair_id}">#${row.repair_id}</a></td><td>${esc(row.kind.replaceAll("_", " "))}</td><td>${esc(money(row.amount_cents, currency))}</td><td>${esc(paymentMethods[row.method])}</td><td>${esc(row.actor)}</td><td>${["received", "correction_replacement"].includes(row.kind) && !row.is_corrected ? `<button class="table-link" data-correct="${row.id}">Correct</button>` : ""}</td></tr>`).join("") || '<tr><td colspan="7" class="empty">No payments match this view.</td></tr>'}</tbody></table></div></section>${pagination(data, "payment-previous", "payment-next", "payments")}`;
    content
      .querySelector("#new-payment")
      .addEventListener("click", () =>
        paymentDialog("receipt", paymentFilter.repair_id),
      );
    content
      .querySelector("#new-refund")
      .addEventListener("click", () =>
        paymentDialog("refund", paymentFilter.repair_id),
      );
    content.querySelectorAll("[data-correct]").forEach((button) =>
      button.addEventListener("click", () =>
        paymentDialog(
          "correct",
          "",
          data.items.find((item) => item.id === Number(button.dataset.correct)),
        ),
      ),
    );
    content
      .querySelector("#payment-filter")
      .addEventListener("submit", (event) => {
        event.preventDefault();
        paymentFilter = Object.fromEntries(new FormData(event.target));
        paymentPage = 1;
        renderPayments().catch(showError);
      });
    content
      .querySelector("#payment-filter")
      .addEventListener("reset", (event) => {
        event.preventDefault();
        paymentFilter = { repair_id: "" };
        paymentPage = 1;
        renderPayments().catch(showError);
      });
    bindPage(
      data,
      "payment-previous",
      "payment-next",
      renderPayments,
      (n) => (paymentPage = n),
    );
  }

  async function expenseDialog(row = null) {
    const suppliers = [];
    let page = 1,
      result;
    do {
      result = await api(
        `/inventory/suppliers?active=all&page_size=50&page=${page++}`,
      );
      suppliers.push(...result.items);
    } while (suppliers.length < result.total && result.items.length);
    openDialog(
      row ? "Edit expense" : "New expense",
      `<form id="expense-form" method="post"><label>Category<select name="category">${choices(expenseCategories, row?.category || "other")}</select></label><label>Amount (${esc(currency)})<input name="amount" inputmode="decimal" value="${priceInput(row?.amount_cents || 0)}" required></label><label>Date${dateField("date", row?.occurred_at || Math.floor(Date.now() / 1000))}</label><label>Description<input name="description" minlength="3" maxlength="500" value="${esc(row?.description || "")}" required></label><label>Supplier<select name="supplier_id"><option value="">None</option>${suppliers.map((item) => `<option value="${item.id}" ${item.id === row?.supplier_id ? "selected" : ""}>${esc(item.name)}</option>`).join("")}</select></label><label>Linked stock receipt ID (optional)<input name="stock_movement_id" type="number" min="1" value="${row?.stock_movement_id || ""}"></label><p class="tiny muted">Stock receipts do not count as cash expenses until recorded here. A receipt can be linked once.</p><p id="finance-form-message" class="form-message" role="status"></p><button class="button primary" type="submit">Save expense</button></form>`,
    );
    formSubmit(
      "expense-form",
      (form) => ({
        category: form.elements.category.value,
        amount_cents: cents(form.elements.amount.value),
        description: form.elements.description.value,
        occurred_at: dayStamp(form.elements.date.value),
        supplier_id: Number(form.elements.supplier_id.value) || null,
        stock_movement_id:
          Number(form.elements.stock_movement_id.value) || null,
        ...(row ? { version: row.version } : {}),
      }),
      row ? `/finances/expenses/${row.id}` : "/finances/expenses",
      row ? "PATCH" : "POST",
      renderExpenses,
    );
  }

  async function renderExpenses() {
    const run = ++sequence;
    const data = await api(
      `/finances/expenses?${query({ ...expenseFilter, page: expensePage })}`,
    );
    if (!isCurrent("expenses") || run !== sequence) return;
    content.innerHTML =
      heading(
        "Expenses",
        "Recorded cash outflows and linked stock purchases.",
        '<button id="new-expense" class="button primary">Add expense</button>',
      ) +
      `<form id="expense-filter" class="toolbar"><label>Search<input name="q" value="${esc(expenseFilter.q)}" maxlength="100" placeholder="Description"></label><label>Category<select name="category"><option value="">All categories</option>${choices(expenseCategories, expenseFilter.category)}</select></label><label>Sort<select name="sort">${choices({ newest: "Newest", oldest: "Oldest", highest: "Highest", lowest: "Lowest" }, expenseFilter.sort)}</select></label><button class="button secondary" type="submit">Apply</button><button class="button secondary" type="reset">Reset</button></form>` +
      `<section class="table-panel"><div class="table-scroll"><table><thead><tr><th>Date</th><th>Category</th><th>Description</th><th>Supplier</th><th>Amount</th><th></th></tr></thead><tbody>${data.items.map((row) => `<tr><td>${esc(date(row.occurred_at))}</td><td>${esc(expenseCategories[row.category])}</td><td>${esc(row.description)}</td><td>${esc(row.supplier || "—")}</td><td>${esc(money(row.amount_cents, currency))}</td><td><button class="table-link" data-expense="${row.id}">Details</button></td></tr>`).join("") || '<tr><td colspan="6" class="empty">No expenses match this view.</td></tr>'}</tbody></table></div></section>${pagination(data, "expense-previous", "expense-next", "expenses")}`;
    content
      .querySelector("#new-expense")
      .addEventListener("click", () => expenseDialog().catch(showError));
    content
      .querySelectorAll("[data-expense]")
      .forEach((button) =>
        button.addEventListener("click", () =>
          expenseDetails(Number(button.dataset.expense)).catch(showError),
        ),
      );
    const form = content.querySelector("#expense-filter");
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      expenseFilter = Object.fromEntries(new FormData(form));
      expensePage = 1;
      renderExpenses().catch(showError);
    });
    form.addEventListener("reset", (event) => {
      event.preventDefault();
      expenseFilter = { q: "", category: "", sort: "newest" };
      expensePage = 1;
      renderExpenses().catch(showError);
    });
    bindPage(
      data,
      "expense-previous",
      "expense-next",
      renderExpenses,
      (n) => (expensePage = n),
    );
  }

  async function expenseDetails(id) {
    const row = await api(`/finances/expenses/${id}`);
    openDialog(
      "Expense history",
      `<p><strong>${esc(row.description)}</strong> · ${esc(money(row.amount_cents, currency))}</p><p class="muted small">${esc(expenseCategories[row.category])} · ${esc(date(row.occurred_at))} · ${esc(row.supplier || "No supplier")}</p><button id="edit-expense" class="button secondary small-button">Edit expense</button><div class="finance-history">${row.changes
        .slice()
        .reverse()
        .map(
          (change) =>
            `<div class="change-entry"><strong>${esc(change.actor)}</strong><small>${esc(dateTime(change.created_at))}</small><p>${change.before.amount_cents == null ? "Created" : `${esc(money(change.before.amount_cents, currency))} → ${esc(money(change.after.amount_cents, currency))}`}</p></div>`,
        )
        .join("")}</div>`,
    );
    dialog
      .querySelector("#edit-expense")
      .addEventListener("click", () => expenseDialog(row).catch(showError));
  }

  async function invoiceDialog(repairId = "") {
    openDialog(
      "New invoice",
      `<form id="invoice-form" method="post"><label>Repair ID<input name="repair_id" type="number" min="1" value="${esc(repairId)}" required></label><label>Discount (${esc(currency)})<input name="discount" inputmode="decimal" value="0.00" required></label><label>Tax rate (%)<input name="tax" type="number" min="0" max="100" step="0.01" value="0" required></label><label>Due date${dateField("due_at", Math.floor(Date.now() / 1000) + 30 * 86400)}</label><p class="tiny muted">Lines and totals are calculated from saved work and used parts. Review the draft before issuing.</p><p id="finance-form-message" class="form-message" role="status"></p><button class="button primary" type="submit">Create draft</button></form>`,
    );
    formSubmit(
      "invoice-form",
      (form) => ({
        repair_id: Number(form.elements.repair_id.value),
        discount_cents: cents(form.elements.discount.value),
        tax_rate_bps: Math.round(Number(form.elements.tax.value) * 100),
        due_at: dayStamp(form.elements.due_at.value) + 86399,
      }),
      "/finances/invoices",
      "POST",
      (result) => {
        location.assign(`/staff/invoices/${result.id}`);
      },
    );
  }

  async function renderInvoices() {
    const run = ++sequence;
    const data = await api(
      `/finances/invoices?${query({ ...invoiceFilter, page: invoicePage })}`,
    );
    if (!isCurrent("invoices") || run !== sequence) return;
    content.innerHTML =
      heading(
        "Invoices",
        "Draft, issued and settled repair invoices.",
        readOnly
          ? ""
          : '<button id="new-invoice" class="button primary">New invoice</button>',
      ) +
      `<form id="invoice-filter" class="toolbar"><label>Search<input name="q" value="${esc(invoiceFilter.q)}" maxlength="100" placeholder="Invoice or repair reference"></label><label>Status<select name="state"><option value="">All states</option>${choices({ draft: "Draft", issued: "Issued / paid", cancelled: "Cancelled" }, invoiceFilter.state)}</select></label><button class="button secondary" type="submit">Apply</button><button class="button secondary" type="reset">Reset</button></form>` +
      `<section class="table-panel"><div class="table-scroll"><table><thead><tr><th>Invoice</th><th>Customer</th><th>Issued</th><th>Due</th><th>Status</th><th>Total</th><th>Balance</th><th></th></tr></thead><tbody>${data.items.map((row) => `<tr><td>${esc(row.number)}</td><td>${esc(row.customer_snapshot.name)}</td><td>${row.issued_at ? esc(date(row.issued_at)) : "—"}</td><td>${row.due_at ? esc(date(row.due_at)) : "—"}</td><td>${status(row.status)}</td><td>${esc(money(row.total_cents, currency))}</td><td>${esc(money(row.balance_cents, currency))}</td><td><a class="table-link" href="/staff/invoices/${row.id}">Open</a></td></tr>`).join("") || '<tr><td colspan="8" class="empty">No invoices match this view.</td></tr>'}</tbody></table></div></section>${pagination(data, "invoice-previous", "invoice-next", "invoices")}`;
    content
      .querySelector("#new-invoice")
      ?.addEventListener("click", () => invoiceDialog());
    const form = content.querySelector("#invoice-filter");
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      invoiceFilter = Object.fromEntries(new FormData(form));
      invoicePage = 1;
      renderInvoices().catch(showError);
    });
    form.addEventListener("reset", (event) => {
      event.preventDefault();
      invoiceFilter = { q: "", state: "" };
      invoicePage = 1;
      renderInvoices().catch(showError);
    });
    bindPage(
      data,
      "invoice-previous",
      "invoice-next",
      renderInvoices,
      (n) => (invoicePage = n),
    );
  }

  async function renderInvoice(id) {
    content.innerHTML = '<p class="muted small">Loading invoice…</p>';
    const row = await api(`/finances/invoices/${id}`);
    const history = await api(
      `/finances/payments?repair_id=${row.repair_id}&page_size=50`,
    );
    const editable = !readOnly && row.state === "draft";
    content.innerHTML =
      heading(
        esc(row.number),
        `Repair #${row.repair_id} · ${statusLabels[row.status]}`,
        '<a class="button secondary" href="/staff#invoices">Back to invoices</a>',
      ) +
      `<section class="panel invoice-preview"><div class="invoice-head"><div><p class="eyebrow">${row.workshop_snapshot.is_demo ? "PORTFOLIO DEMO · FICTIONAL DATA" : "INVOICE"}</p><h2>${esc(row.workshop_snapshot.name)}</h2><p class="muted small">${esc(row.workshop_snapshot.address)}<br>${esc(row.workshop_snapshot.email)}<br>${esc(row.workshop_snapshot.phone)}</p></div><div class="invoice-head-right">${status(row.status)}<p>Issued: ${row.issued_at ? esc(date(row.issued_at)) : "Draft"}<br>Due: ${esc(date(row.due_at))}</p></div></div><div class="invoice-customer"><strong>Bill to</strong><p>${esc(row.customer_snapshot.name)}<br>${esc(row.customer_snapshot.email)}<br>${esc(row.customer_snapshot.phone)}</p></div><div class="table-scroll"><table><thead><tr><th>Description</th><th>Qty</th><th>Unit</th><th>Total</th></tr></thead><tbody>${row.lines.map((line) => `<tr><td>${esc(line.description)}</td><td>${line.quantity}</td><td>${esc(money(line.unit_price_cents, row.currency))}</td><td>${esc(money(line.unit_price_cents * line.quantity, row.currency))}</td></tr>`).join("")}</tbody></table></div><div class="invoice-totals"><p><span>Subtotal</span><strong>${esc(money(row.subtotal_cents, row.currency))}</strong></p><p><span>Discount</span><strong>${esc(money(row.discount_cents, row.currency))}</strong></p><p><span>Tax (${(row.tax_rate_bps / 100).toFixed(2)}%)</span><strong>${esc(money(row.tax_cents, row.currency))}</strong></p><p class="grand-total"><span>Total</span><strong>${esc(money(row.total_cents, row.currency))}</strong></p><p><span>Paid</span><strong>${esc(money(row.paid_cents, row.currency))}</strong></p><p><span>Balance</span><strong>${esc(money(row.balance_cents, row.currency))}</strong></p></div><div class="actions invoice-actions"><a class="button secondary small-button" href="/api/v1/finances/invoices/${id}/pdf">Download PDF</a>${editable ? '<button id="edit-invoice" class="button secondary small-button">Edit draft</button><button id="refresh-invoice" class="button secondary small-button">Refresh lines</button><button id="issue-invoice" class="button primary small-button">Issue invoice</button>' : ""}${!readOnly && row.state !== "cancelled" ? '<button id="cancel-invoice" class="button secondary small-button">Cancel invoice</button>' : ""}${!readOnly && row.state === "issued" ? '<button id="invoice-payment" class="button primary small-button">Record payment</button><button id="invoice-refund" class="button secondary small-button">Refund</button>' : ""}</div></section>` +
      `<section class="table-panel"><div class="table-heading"><h2>Payment history</h2></div><div class="table-scroll"><table><thead><tr><th>Date</th><th>Type</th><th>Amount</th><th>Method</th><th>Employee</th><th></th></tr></thead><tbody>${history.items.map((item) => `<tr><td>${esc(dateTime(item.created_at))}</td><td>${esc(item.kind.replaceAll("_", " "))}</td><td>${esc(money(item.amount_cents, row.currency))}</td><td>${esc(paymentMethods[item.method])}</td><td>${esc(item.actor)}</td><td>${!readOnly && ["received", "correction_replacement"].includes(item.kind) && !item.is_corrected ? `<button class="table-link" data-correct="${item.id}">Correct</button>` : ""}</td></tr>`).join("") || '<tr><td colspan="6" class="empty">No payments recorded.</td></tr>'}</tbody></table></div></section>`;
    const mutate = async (action) => {
      try {
        await api(`/finances/invoices/${id}/${action}`, {
          method: "POST",
          body: { version: row.version },
        });
        toast("Invoice saved.");
        await renderInvoice(id);
      } catch (error) {
        showError(error);
      }
    };
    content
      .querySelector("#refresh-invoice")
      ?.addEventListener("click", () => mutate("refresh"));
    content
      .querySelector("#issue-invoice")
      ?.addEventListener("click", () => mutate("issue"));
    content
      .querySelector("#cancel-invoice")
      ?.addEventListener("click", () => mutate("cancel"));
    content
      .querySelector("#invoice-payment")
      ?.addEventListener("click", () =>
        paymentDialog("receipt", row.repair_id, null, () => renderInvoice(id)),
      );
    content
      .querySelector("#invoice-refund")
      ?.addEventListener("click", () =>
        paymentDialog("refund", row.repair_id, null, () => renderInvoice(id)),
      );
    content.querySelectorAll("[data-correct]").forEach((button) =>
      button.addEventListener("click", () =>
        paymentDialog(
          "correct",
          "",
          history.items.find(
            (item) => item.id === Number(button.dataset.correct),
          ),
          () => renderInvoice(id),
        ),
      ),
    );
    content.querySelector("#edit-invoice")?.addEventListener("click", () => {
      openDialog(
        "Edit draft",
        `<form id="edit-invoice-form" method="post"><label>Discount (${esc(currency)})<input name="discount" inputmode="decimal" value="${priceInput(row.discount_cents)}" required></label><label>Tax rate (%)<input name="tax" type="number" min="0" max="100" step="0.01" value="${row.tax_rate_bps / 100}" required></label><label>Due date${dateField("due_at", row.due_at)}</label><p id="finance-form-message" class="form-message" role="status"></p><button class="button primary" type="submit">Save draft</button></form>`,
      );
      formSubmit(
        "edit-invoice-form",
        (form) => ({
          version: row.version,
          discount_cents: cents(form.elements.discount.value),
          tax_rate_bps: Math.round(Number(form.elements.tax.value) * 100),
          due_at: dayStamp(form.elements.due_at.value) + 86399,
        }),
        `/finances/invoices/${id}`,
        "PATCH",
        () => renderInvoice(id),
      );
    });
  }

  async function renderRepairFinance(repair, target) {
    const [balance, history] = await Promise.all([
      api(`/finances/repairs/${repair.id}/balance`),
      api(`/finances/payments?repair_id=${repair.id}&page_size=5`),
    ]);
    target.innerHTML = `<div class="table-heading"><h3>Finances</h3>${balance.invoice_id ? `<a class="table-link" href="/staff/invoices/${balance.invoice_id}">Open invoice</a>` : readOnly ? "" : `<button id="repair-invoice" class="table-link">Create invoice</button>`}</div><div class="finance-pair"><span>Order balance</span><strong>${esc(money(balance.balance_cents, currency))}</strong></div><div class="finance-pair"><span>Recorded payments</span><strong>${esc(money(balance.paid_cents, currency))}</strong></div><div class="finance-pair"><span>Labor cost</span><strong>${esc(money(repair.labor_cost_cents, currency))}</strong></div>${readOnly ? "" : '<div class="actions"><button id="repair-payment" class="button secondary small-button">Record payment</button><button id="repair-refund" class="button secondary small-button">Refund</button><button id="repair-labor-cost" class="button secondary small-button">Set labor cost</button></div>'}<p class="tiny muted">${history.total} recorded payment entries.</p>`;
    target
      .querySelector("#repair-invoice")
      ?.addEventListener("click", () => invoiceDialog(repair.id));
    target
      .querySelector("#repair-payment")
      ?.addEventListener("click", () =>
        paymentDialog("receipt", repair.id, null, () =>
          renderRepairFinance(repair, target),
        ),
      );
    target
      .querySelector("#repair-refund")
      ?.addEventListener("click", () =>
        paymentDialog("refund", repair.id, null, () =>
          renderRepairFinance(repair, target),
        ),
      );
    target.querySelector("#repair-labor-cost")?.addEventListener("click", () => {
      openDialog(
        "Labor cost",
        `<form id="labor-cost-form" method="post"><label>Internal labor cost (${esc(currency)})<input name="amount" inputmode="decimal" value="${priceInput(repair.labor_cost_cents)}" required></label><p id="finance-form-message" class="form-message" role="status"></p><button class="button primary" type="submit">Save labor cost</button></form>`,
      );
      formSubmit(
        "labor-cost-form",
        (form) => ({
          amount_cents: cents(form.elements.amount.value),
          version: repair.version,
        }),
        `/finances/repairs/${repair.id}/labor-cost`,
        "PATCH",
        () => location.reload(),
      );
    });
  }

  return {
    renderDashboard,
    renderPayments,
    renderExpenses,
    renderInvoices,
    renderInvoice,
    renderRepairFinance,
    invoiceDialog,
    paymentDialog,
  };
}
