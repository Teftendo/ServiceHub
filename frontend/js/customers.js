import { api, esc, date, submit, message } from "./common.js";
import { pagination, repairTable } from "./workspace-ui.js";

export function customerViews(context) {
  const {
    content,
    openDialog,
    dialog,
    heading,
    toast,
    fail,
    isCurrent,
    newRepair,
    readOnly,
  } = context;
  let page = 1,
    query = "",
    sort = "name",
    load = 0;
  function editor(customer = null, refresh = renderList) {
    openDialog(
      customer ? "Edit customer" : "New customer",
      `<form id="customer-form" method="post"><label>Full name<input name="name" value="${esc(customer?.name || "")}" maxlength="100" required></label><label>Email<input name="email" type="email" value="${esc(customer?.email || "")}" maxlength="254" required></label><label>Phone<input name="phone" value="${esc(customer?.phone || "")}" maxlength="40"></label>${customer ? '<p class="tiny muted">Contact changes apply to this customer’s repairs.</p>' : ""}<div id="customer-message" class="form-message" role="status"></div><button class="button primary" type="submit">Save customer</button></form>`,
    );
    const form = document.querySelector("#customer-form");
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, document.querySelector("#customer-message"), async () => {
        const body = Object.fromEntries(new FormData(form));
        if (customer) body.version = customer.version;
        const result = await api(
          customer ? `/customers/${customer.id}` : "/customers",
          { method: customer ? "PATCH" : "POST", body },
        );
        dialog.close();
        toast("Customer saved.");
        if (!customer) return location.assign(`/staff/customers/${result.id}`);
        await refresh();
      });
    });
  }
  async function renderList() {
    const run = ++load;
    const data = await api(
      `/customers?${new URLSearchParams({ q: query, sort, page: String(page) })}`,
    );
    if (run !== load || !isCurrent("customers")) return;
    content.innerHTML =
      heading(
        "Customers",
        "Contact details and repair history.",
        readOnly
          ? ""
          : '<button id="add-customer" class="button primary">Add customer</button>',
      ) +
      `<form id="customer-filters" class="toolbar"><label class="search-field">Search<input name="q" maxlength="100" value="${esc(query)}" placeholder="Name, email or phone"></label><label>Sort by<select name="sort"><option value="name" ${sort === "name" ? "selected" : ""}>Name</option><option value="newest" ${sort === "newest" ? "selected" : ""}>Newest first</option><option value="oldest" ${sort === "oldest" ? "selected" : ""}>Oldest first</option></select></label><button class="button secondary" type="submit">Apply</button><button class="button secondary" type="reset">Reset</button></form><section class="table-panel"><div class="table-scroll"><table><thead><tr><th>Customer</th><th>Email</th><th>Phone</th><th>Repairs</th><th></th></tr></thead><tbody>${data.items.map((customer) => `<tr><td>${esc(customer.name)}<small>Added ${esc(date(customer.created_at))}</small></td><td>${esc(customer.email)}</td><td>${esc(customer.phone || "—")}</td><td>${customer.repair_count}</td><td><a class="table-link" href="/staff/customers/${customer.id}">Open</a></td></tr>`).join("") || '<tr><td colspan="5" class="empty">No customers match this view.</td></tr>'}</tbody></table></div></section>${pagination(data, "previous-customer", "next-customer", "customers")}`;
    document
      .querySelector("#add-customer")
      ?.addEventListener("click", () => editor());
    document
      .querySelector("#customer-filters")
      .addEventListener("submit", (event) => {
        event.preventDefault();
        const values = new FormData(event.target);
        query = values.get("q");
        sort = values.get("sort");
        page = 1;
        renderList().catch(fail);
      });
    document
      .querySelector("#customer-filters")
      .addEventListener("reset", (event) => {
        event.preventDefault();
        query = "";
        sort = "name";
        page = 1;
        renderList().catch(fail);
      });
    document
      .querySelector("#previous-customer")
      .addEventListener("click", () => {
        page--;
        renderList().catch(fail);
      });
    document.querySelector("#next-customer").addEventListener("click", () => {
      page++;
      renderList().catch(fail);
    });
  }
  async function renderCard(id, historyPage = 1) {
    const [customer, repairs] = await Promise.all([
      api(`/customers/${id}`),
      api(`/customers/${id}/repairs?page=${historyPage}`),
    ]);
    content.innerHTML =
      heading(
        esc(customer.name),
        "Customer profile",
        '<a class="button secondary" href="/staff#customers">Back to customers</a>',
      ) +
      `<section class="panel customer-profile"><div><p><a class="inline-link" href="mailto:${esc(customer.email)}">${esc(customer.email)}</a>${customer.phone ? `<br>${esc(customer.phone)}` : ""}</p><p class="tiny muted">Added ${esc(date(customer.created_at))} · Updated ${esc(date(customer.updated_at))}</p></div>${readOnly ? "" : '<div class="actions"><button id="edit-customer" class="button secondary">Edit customer</button><button id="customer-new-repair" class="button primary">New repair</button></div>'}</section><dl class="metrics customer-metrics"><div class="metric"><dt>Total repairs</dt><dd>${customer.repair_count}</dd></div><div class="metric"><dt>Active repairs</dt><dd>${customer.active_repairs}</dd></div><div class="metric"><dt>Completed repairs</dt><dd>${customer.completed_repairs}</dd></div></dl><section class="table-panel"><div class="table-heading"><h2>Repair history</h2></div>${repairTable(repairs.items, true)}</section>${pagination(repairs, "previous-history", "next-history", "repairs")}`;
    document
      .querySelector("#edit-customer")
      ?.addEventListener("click", () =>
        editor(customer, () => renderCard(id, historyPage)),
      );
    document
      .querySelector("#customer-new-repair")
      ?.addEventListener("click", () => newRepair(customer).catch(fail));
    document
      .querySelector("#previous-history")
      .addEventListener("click", () =>
        renderCard(id, historyPage - 1).catch(fail),
      );
    document
      .querySelector("#next-history")
      .addEventListener("click", () =>
        renderCard(id, historyPage + 1).catch(fail),
      );
  }
  return { renderList, renderCard };
}
