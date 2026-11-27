import { esc, money, date, badge } from "./common.js";

export function repairTable(rows, canOpenCustomer = false) {
  return `<div class="table-scroll"><table><thead><tr><th>Repair</th><th>Customer</th><th>Status</th><th>Assigned to</th><th>Estimate</th><th></th></tr></thead><tbody>${rows.length ? rows.map((row) => `<tr><td>${esc(row.device)}<small class="mono">${esc(row.reference)}</small></td><td>${canOpenCustomer ? `<a class="inline-link" href="/staff/customers/${row.customer.id}">${esc(row.customer.name)}</a>` : esc(row.customer.name)}<small>${esc(date(row.created_at))}</small></td><td>${badge(row.status)}</td><td>${esc(row.assignee?.name || "Unassigned")}</td><td>${esc(money(row.total_cents, row.currency))}</td><td><a class="table-link" href="/staff/repairs/${row.id}">Open</a></td></tr>`).join("") : '<tr><td colspan="6" class="empty">No repairs match this view.</td></tr>'}</tbody></table></div>`;
}

export function pagination(
  data,
  previous = "previous-page",
  next = "next-page",
  noun = "records",
) {
  return `<div class="pagination"><span>${data.total} ${noun} · Page ${data.page} of ${Math.max(1, Math.ceil(data.total / data.page_size))}</span><div><button id="${previous}" class="button secondary small-button" ${data.page <= 1 ? "disabled" : ""}>Previous</button><button id="${next}" class="button secondary small-button" ${data.page * data.page_size >= data.total ? "disabled" : ""}>Next</button></div></div>`;
}

export function customerPickerHtml(current = null) {
  return `<div data-customer-picker><div class="customer-search"><label>Find customer<input data-customer-search maxlength="100" placeholder="Name, email or phone"></label><button data-customer-find class="button secondary small-button" type="button">Find</button></div><label>Customer<select data-customer-select required><option value="">Choose a customer</option>${current ? `<option value="${current.id}" selected>${esc(current.name)} · ${esc(current.email)}</option>` : ""}</select></label><p class="form-message" data-customer-message role="status"></p></div>`;
}

export async function bindCustomerPicker(root, api, current = null) {
  const box = root.querySelector("[data-customer-picker]");
  const input = box.querySelector("[data-customer-search]");
  const select = box.querySelector("[data-customer-select]");
  const find = box.querySelector("[data-customer-find]");
  const error = box.querySelector("[data-customer-message]");
  let sequence = 0;
  async function search() {
    const run = ++sequence;
    find.disabled = true;
    error.textContent = "";
    try {
      const data = await api(
        `/customers?page_size=50&q=${encodeURIComponent(input.value)}`,
      );
      if (run !== sequence) return;
      const selected = select.value;
      const rows = data.items.slice();
      if (current && !rows.some((row) => row.id === current.id))
        rows.unshift(current);
      select.innerHTML =
        '<option value="">Choose a customer</option>' +
        rows
          .map(
            (row) =>
              `<option value="${row.id}">${esc(row.name)} · ${esc(row.email)}</option>`,
          )
          .join("");
      select.value = rows.some((row) => String(row.id) === selected)
        ? selected
        : "";
      if (!data.total && !current)
        error.textContent =
          "No matching customers. Create a new customer instead.";
    } catch (reason) {
      error.textContent = reason.message;
    } finally {
      if (run === sequence) find.disabled = false;
    }
  }
  find.addEventListener("click", search);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      search();
    }
  });
  await search();
  return select;
}
