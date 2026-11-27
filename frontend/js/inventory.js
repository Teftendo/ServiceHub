import {
  api,
  esc,
  money,
  cents,
  priceInput,
  categories,
  submit,
} from "./common.js";
import { pagination } from "./workspace-ui.js";
import {
  availabilityBadge,
  partsTable,
  movementsTable,
  optionsHtml,
  editablePart,
  movementLabels,
} from "./inventory-ui.js";

const activeOptions = {
  active: "Active",
  archived: "Archived",
  all: "All records",
};
const sortOptions = {
  name: "Name",
  sku: "SKU",
  newest: "Newest first",
  available_asc: "Lowest availability",
  available_desc: "Highest availability",
  price_asc: "Lowest sale price",
  price_desc: "Highest sale price",
};
const blankParts = () => ({
  q: "",
  category: "",
  availability: "",
  active: "active",
  supplier_id: "",
  sort: "name",
});
const params = (data) =>
  new URLSearchParams(
    Object.fromEntries(
      Object.entries(data).filter(([, value]) => value !== ""),
    ),
  );

export function inventoryViews(context) {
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
  let partFilters = blankParts(),
    partPage = 1,
    supplierPage = 1,
    movementPage = 1;
  let supplierFilters = { q: "", active: "active", sort: "name" };
  let movementFilters = { q: "", kind: "", supplier_id: "", sort: "newest" };
  let sequence = 0;
  async function allSuppliers() {
    const rows = [];
    let page = 1,
      data;
    do {
      data = await api(
        `/inventory/suppliers?active=all&page_size=50&page=${page++}`,
      );
      rows.push(...data.items);
      if (!data.items.length) break;
    } while (rows.length < data.total);
    return rows;
  }
  function supplierChoices(suppliers, selected = "", includeInactive = true) {
    return (
      '<option value="">No supplier</option>' +
      suppliers
        .filter(
          (row) =>
            includeInactive || row.is_active || row.id === Number(selected),
        )
        .map(
          (row) =>
            `<option value="${row.id}" ${row.id === Number(selected) ? "selected" : ""}>${esc(row.name)}${row.is_active ? "" : " (archived)"}</option>`,
        )
        .join("")
    );
  }
  function paging(data, callback, prefix, noun) {
    return pagination(data, `${prefix}-previous`, `${prefix}-next`, noun);
  }
  function bindPaging(data, callback, prefix) {
    for (const [suffix, page] of [
      ["previous", data.page - 1],
      ["next", data.page + 1],
    ]) {
      const button = content.querySelector(`#${prefix}-${suffix}`);
      button.addEventListener("click", async () => {
        const label = button.textContent;
        button.disabled = true;
        button.textContent = "Loading…";
        try {
          await callback(page);
        } catch (error) {
          fail(error);
        } finally {
          if (button.isConnected) {
            button.disabled = false;
            button.textContent = label;
          }
        }
      });
    }
  }
  function bindFilters(id, set, reset, load) {
    const form = content.querySelector(`#${id}`);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      set(Object.fromEntries(new FormData(form)));
      submit(form, content.querySelector("#inventory-message"), load);
    });
    form.addEventListener("reset", (event) => {
      event.preventDefault();
      reset();
      load().catch(fail);
    });
  }
  async function renderInventory(page = partPage) {
    partPage = page;
    const run = ++sequence;
    const [summary, data, suppliers] = await Promise.all([
      api("/inventory/dashboard"),
      api(`/inventory/parts?${params({ ...partFilters, page: partPage })}`),
      allSuppliers(),
    ]);
    if (run !== sequence || !isCurrent("inventory")) return;
    content.innerHTML =
      heading(
        "Inventory",
        `${summary.total_skus} SKUs · ${summary.reserved_units} reserved units`,
        readOnly
          ? ""
          : '<button class="button primary" id="new-part">Add part</button>',
      ) +
      `<dl class="metrics"><div class="metric"><dt>Units on hand</dt><dd>${summary.total_units}</dd></div><div class="metric"><dt>Stock value</dt><dd class="money-metric">${esc(money(summary.stock_value_cents, currency))}</dd></div><div class="metric"><dt>Low stock</dt><dd>${summary.low_stock}</dd></div><div class="metric"><dt>Out of stock</dt><dd>${summary.out_of_stock}</dd></div></dl>
      <form class="toolbar" id="parts-filters"><label class="search-field">Search<input name="q" maxlength="100" value="${esc(partFilters.q)}" placeholder="SKU, part or compatible model"></label><label>Category<select name="category">${optionsHtml(categories, partFilters.category, "All devices")}</select></label><label>Availability<select name="availability">${optionsHtml({ in_stock: "In stock", low: "Low stock", out: "Out of stock" }, partFilters.availability, "All levels")}</select></label><label>Records<select name="active">${optionsHtml(activeOptions, partFilters.active)}</select></label><label>Supplier<select name="supplier_id">${supplierChoices(suppliers, partFilters.supplier_id).replace("No supplier", "All suppliers")}</select></label><label>Sort by<select name="sort">${optionsHtml(sortOptions, partFilters.sort)}</select></label><button class="button secondary" type="submit">Apply</button><button class="button secondary" type="reset">Reset</button></form><p class="form-message" id="inventory-message" role="status"></p><section class="table-panel">${partsTable(data.items, currency)}</section>${paging(data, renderInventory, "parts", "parts")}`;
    content
      .querySelector("#new-part")
      ?.addEventListener("click", () => partEditor().catch(fail));
    bindFilters(
      "parts-filters",
      (values) => {
        partFilters = values;
        partPage = 1;
      },
      () => {
        partFilters = blankParts();
        partPage = 1;
      },
      () => renderInventory(),
    );
    bindPaging(data, renderInventory, "parts");
  }
  async function partEditor(part = null, refresh = null) {
    const suppliers = await allSuppliers();
    openDialog(
      part ? "Edit part" : "New part",
      `<form id="part-form" method="post"><div class="form-grid"><label>SKU<input name="sku" value="${esc(part?.sku || "")}" pattern="[A-Za-z0-9][A-Za-z0-9._-]+" minlength="2" maxlength="64" required></label><label>Category<select name="category">${optionsHtml(categories, part?.category || "smartphone")}</select></label></div><label>Name<input name="name" minlength="2" maxlength="150" value="${esc(part?.name || "")}" required></label><label>Description<textarea name="description" rows="2" maxlength="2000">${esc(part?.description || "")}</textarea></label><label>Compatible models — one per line<textarea name="models" rows="3">${esc((part?.compatible_models || []).join("\n"))}</textarea></label><div class="form-grid"><label>Purchase price (${esc(currency)})<input name="purchase" inputmode="decimal" value="${priceInput(part?.purchase_price_cents || 0)}" required></label><label>Sale price (${esc(currency)})<input name="sale" inputmode="decimal" value="${priceInput(part?.sale_price_cents || 0)}" required></label><label>Minimum available stock<input name="minimum_stock" type="number" min="0" max="1000000" value="${part?.minimum_stock || 0}" required></label>${part ? "" : '<label>Opening quantity<input name="opening_quantity" type="number" min="0" max="1000000" value="0" required></label>'}</div><label>Supplier<select name="supplier_id">${supplierChoices(suppliers, part?.supplier_id, false)}</select></label><label class="checkbox"><input name="is_active" type="checkbox" ${!part || part.is_active ? "checked" : ""}><span>Active in catalog</span></label><p id="part-message" class="form-message" role="status"></p><button class="button primary" type="submit">Save part</button></form>`,
    );
    const form = document.querySelector("#part-form"),
      key = crypto.randomUUID();
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, document.querySelector("#part-message"), async () => {
        const values = Object.fromEntries(new FormData(form));
        const body = {
          sku: values.sku,
          name: values.name,
          description: values.description,
          category: values.category,
          compatible_models: values.models
            .split(/\r?\n/)
            .map((value) => value.trim())
            .filter(Boolean),
          purchase_price_cents: cents(values.purchase),
          sale_price_cents: cents(values.sale),
          minimum_stock: Number(values.minimum_stock),
          supplier_id: Number(values.supplier_id) || null,
          is_active: form.elements.is_active.checked,
        };
        if (part) body.version = part.version;
        else
          Object.assign(body, {
            request_key: key,
            opening_quantity: Number(values.opening_quantity),
          });
        const saved = await api(
          part ? `/inventory/parts/${part.id}` : "/inventory/parts",
          { method: part ? "PATCH" : "POST", body },
        );
        dialog.close();
        toast("Part saved.");
        if (refresh) await refresh();
        else location.assign(`/staff/parts/${saved.id}`);
      });
    });
  }
  async function stockEditor(part, refresh) {
    const suppliers = await allSuppliers();
    openDialog(
      "Stock movement",
      `<form id="stock-form" method="post"><p class="small">${esc(part.name)} · ${part.available} available</p><label>Operation<select name="kind">${optionsHtml({ receipt: "Receive delivery", write_off: "Write off unreserved stock", return: "Return unused stock", adjustment: "Adjust stock" }, "receipt")}</select></label><label>Quantity<input name="quantity" type="number" min="1" max="1000000" value="1" required></label><p id="adjustment-hint" class="tiny muted" hidden>Enter the signed change, such as -2 or 3.</p><div data-receipt-fields><label>Supplier<select name="supplier_id">${supplierChoices(suppliers, part.supplier_id, false)}</select></label><label>Receipt unit cost (${esc(currency)})<input name="purchase" inputmode="decimal" value="${priceInput(part.purchase_price_cents)}"></label></div><label>Reason<textarea name="reason" minlength="3" maxlength="500" rows="3" required></textarea></label><p class="tiny muted">For an installed repair part, use Return on its repair page.</p><p class="form-message" id="stock-message" role="status"></p><button class="button primary" type="submit">Record movement</button></form>`,
    );
    const form = document.querySelector("#stock-form"),
      key = crypto.randomUUID();
    form.elements.kind.addEventListener("change", () => {
      const kind = form.elements.kind.value;
      form.elements.quantity.min = kind === "adjustment" ? "-1000000" : "1";
      form.querySelector("[data-receipt-fields]").hidden = kind !== "receipt";
      document.querySelector("#adjustment-hint").hidden = kind !== "adjustment";
    });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, document.querySelector("#stock-message"), async () => {
        const values = Object.fromEntries(new FormData(form));
        const body = {
          request_key: key,
          version: part.version,
          kind: values.kind,
          quantity: Number(values.quantity),
          reason: values.reason,
        };
        if (values.kind === "receipt")
          Object.assign(body, {
            supplier_id: Number(values.supplier_id) || null,
            purchase_price_cents: cents(values.purchase),
          });
        await api(`/inventory/parts/${part.id}/movements`, {
          method: "POST",
          body,
        });
        dialog.close();
        toast("Stock movement recorded.");
        await refresh();
      });
    });
  }
  async function renderPart(id, page = 1) {
    const [part, movements] = await Promise.all([
      api(`/inventory/parts/${id}`),
      api(`/inventory/movements?part_id=${id}&page=${page}`),
    ]);
    content.innerHTML =
      heading(
        esc(part.name),
        esc(part.sku),
        '<a class="button secondary" href="/staff#inventory">Back to inventory</a>',
      ) +
      `<section class="panel inventory-profile"><div><p>${availabilityBadge(part)}</p><p class="preserve-lines">${esc(part.description || "No description added.")}</p><p class="small muted">${esc(categories[part.category])} · ${esc(part.compatible_models.join(", ") || "No compatible models recorded")}</p><p class="small">Supplier: ${part.supplier ? `<a class="inline-link" href="/staff/suppliers/${part.supplier.id}">${esc(part.supplier.name)}</a>` : "—"}</p></div>${readOnly ? "" : `<div class="actions"><button class="button secondary" id="edit-part">Edit part</button><button class="button secondary" id="archive-part">${part.is_active ? "Archive" : "Restore"}</button><button class="button primary" id="stock-movement">Record movement</button></div>`}</section><dl class="metrics"><div class="metric"><dt>On hand / reserved</dt><dd>${part.on_hand} / ${part.reserved}</dd></div><div class="metric"><dt>Available / minimum</dt><dd>${part.available} / ${part.minimum_stock}</dd></div><div class="metric"><dt>Purchase price</dt><dd>${esc(money(part.purchase_price_cents, currency))}</dd></div><div class="metric"><dt>Sale price</dt><dd>${esc(money(part.sale_price_cents, currency))}</dd></div></dl><section class="table-panel"><div class="table-heading"><h2>Stock history</h2></div>${movementsTable(movements.items, currency)}</section>${paging(movements, (p) => renderPart(id, p), "part-history", "movements")}`;
    content
      .querySelector("#edit-part")
      ?.addEventListener("click", () =>
        partEditor(part, () => renderPart(id, page)).catch(fail),
      );
    content
      .querySelector("#stock-movement")
      ?.addEventListener("click", () =>
        stockEditor(part, () => renderPart(id)).catch(fail),
      );
    content
      .querySelector("#archive-part")
      ?.addEventListener("click", async (event) => {
        event.target.disabled = true;
        try {
          await api(`/inventory/parts/${id}`, {
            method: "PATCH",
            body: { ...editablePart(part), is_active: !part.is_active },
          });
          toast(
            part.is_active
              ? "Part archived. History retained."
              : "Part restored.",
          );
          await renderPart(id, page);
        } catch (error) {
          event.target.disabled = false;
          fail(error);
        }
      });
    bindPaging(movements, (p) => renderPart(id, p), "part-history");
  }
  async function renderMovements(page = movementPage) {
    movementPage = page;
    const run = ++sequence;
    const [data, suppliers] = await Promise.all([
      api(`/inventory/movements?${params({ ...movementFilters, page })}`),
      allSuppliers(),
    ]);
    if (run !== sequence || !isCurrent("stock")) return;
    content.innerHTML =
      heading("Stock movements", "Receipts, reservations and actual usage.") +
      `<form class="toolbar" id="movement-filters"><label class="search-field">Search<input name="q" maxlength="100" value="${esc(movementFilters.q)}" placeholder="SKU, part or reason"></label><label>Operation<select name="kind">${optionsHtml(movementLabels, movementFilters.kind, "All operations")}</select></label><label>Supplier<select name="supplier_id">${supplierChoices(suppliers, movementFilters.supplier_id).replace("No supplier", "All suppliers")}</select></label><label>Sort by<select name="sort">${optionsHtml({ newest: "Newest first", oldest: "Oldest first" }, movementFilters.sort)}</select></label><button type="submit" class="button secondary">Apply</button><button type="reset" class="button secondary">Reset</button></form><p id="inventory-message" class="form-message" role="status"></p><section class="table-panel">${movementsTable(data.items, currency)}</section>${paging(data, renderMovements, "movements", "movements")}`;
    bindFilters(
      "movement-filters",
      (values) => {
        movementFilters = values;
        movementPage = 1;
      },
      () => {
        movementFilters = { q: "", kind: "", supplier_id: "", sort: "newest" };
        movementPage = 1;
      },
      () => renderMovements(),
    );
    bindPaging(data, renderMovements, "movements");
  }
  function supplierEditor(supplier = null, refresh = null) {
    openDialog(
      supplier ? "Edit supplier" : "New supplier",
      `<form id="supplier-form" method="post"><label>Name<input name="name" minlength="2" maxlength="120" value="${esc(supplier?.name || "")}" required></label><label>Contact person<input name="contact_name" maxlength="100" value="${esc(supplier?.contact_name || "")}"></label><div class="form-grid"><label>Email<input name="email" type="email" maxlength="254" value="${esc(supplier?.email || "")}"></label><label>Phone<input name="phone" maxlength="40" value="${esc(supplier?.phone || "")}"></label></div><label>Address<textarea name="address" maxlength="300" rows="2">${esc(supplier?.address || "")}</textarea></label><label>Notes<textarea name="notes" maxlength="2000" rows="2">${esc(supplier?.notes || "")}</textarea></label><label class="checkbox"><input type="checkbox" name="is_active" ${!supplier || supplier.is_active ? "checked" : ""}><span>Active supplier</span></label><p class="form-message" id="supplier-message" role="status"></p><button class="button primary" type="submit">Save supplier</button></form>`,
    );
    const form = document.querySelector("#supplier-form");
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, document.querySelector("#supplier-message"), async () => {
        const body = {
          ...Object.fromEntries(new FormData(form)),
          is_active: form.elements.is_active.checked,
        };
        if (supplier) body.version = supplier.version;
        const saved = await api(
          supplier
            ? `/inventory/suppliers/${supplier.id}`
            : "/inventory/suppliers",
          { method: supplier ? "PATCH" : "POST", body },
        );
        dialog.close();
        toast("Supplier saved.");
        if (refresh) await refresh();
        else location.assign(`/staff/suppliers/${saved.id}`);
      });
    });
  }
  async function renderSuppliers(page = supplierPage) {
    supplierPage = page;
    const run = ++sequence;
    const data = await api(
      `/inventory/suppliers?${params({ ...supplierFilters, page })}`,
    );
    if (run !== sequence || !isCurrent("suppliers")) return;
    content.innerHTML =
      heading(
        "Suppliers",
        "Contacts, supplied parts and delivery history.",
        readOnly
          ? ""
          : '<button class="button primary" id="new-supplier">Add supplier</button>',
      ) +
      `<form class="toolbar" id="supplier-filters"><label class="search-field">Search<input name="q" maxlength="100" value="${esc(supplierFilters.q)}" placeholder="Name, contact or email"></label><label>Records<select name="active">${optionsHtml(activeOptions, supplierFilters.active)}</select></label><label>Sort by<select name="sort">${optionsHtml({ name: "Name", newest: "Newest first" }, supplierFilters.sort)}</select></label><button class="button secondary" type="submit">Apply</button><button class="button secondary" type="reset">Reset</button></form><p id="inventory-message" class="form-message" role="status"></p><section class="table-panel"><div class="table-scroll"><table><thead><tr><th>Supplier</th><th>Contact</th><th>Email / phone</th><th>Records</th><th></th></tr></thead><tbody>${data.items.map((row) => `<tr><td>${esc(row.name)}</td><td>${esc(row.contact_name || "—")}</td><td>${esc(row.email || "—")}<small>${esc(row.phone)}</small></td><td>${row.is_active ? "Active" : "Archived"}</td><td><a class="table-link" href="/staff/suppliers/${row.id}">Open</a></td></tr>`).join("") || '<tr><td class="empty" colspan="5">No suppliers match this view.</td></tr>'}</tbody></table></div></section>${paging(data, renderSuppliers, "suppliers", "suppliers")}`;
    content
      .querySelector("#new-supplier")
      ?.addEventListener("click", () => supplierEditor());
    bindFilters(
      "supplier-filters",
      (values) => {
        supplierFilters = values;
        supplierPage = 1;
      },
      () => {
        supplierFilters = { q: "", active: "active", sort: "name" };
        supplierPage = 1;
      },
      () => renderSuppliers(),
    );
    bindPaging(data, renderSuppliers, "suppliers");
  }
  async function renderSupplier(id, partsPage = 1, receiptsPage = 1) {
    const [supplier, parts, receipts] = await Promise.all([
      api(`/inventory/suppliers/${id}`),
      api(
        `/inventory/parts?supplier_id=${id}&active=all&page=${partsPage}&page_size=10`,
      ),
      api(
        `/inventory/movements?supplier_id=${id}&incoming=true&page=${receiptsPage}&page_size=10`,
      ),
    ]);
    content.innerHTML =
      heading(
        esc(supplier.name),
        supplier.is_active ? "Supplier" : "Archived supplier",
        '<a class="button secondary" href="/staff#suppliers">Back to suppliers</a>',
      ) +
      `<section class="panel inventory-profile"><div><p>${esc(supplier.contact_name || "No contact person")}</p><p>${supplier.email ? `<a class="inline-link" href="mailto:${esc(supplier.email)}">${esc(supplier.email)}</a>` : ""}${supplier.phone ? `<br>${esc(supplier.phone)}` : ""}</p><p class="small muted preserve-lines">${esc(supplier.address)}</p><p class="small preserve-lines">${esc(supplier.notes)}</p></div>${readOnly ? "" : '<button class="button secondary" id="edit-supplier">Edit supplier</button>'}</section><section class="table-panel"><div class="table-heading"><h2>Supplied parts</h2><span class="tiny muted">${supplier.part_count} SKUs</span></div>${partsTable(parts.items, currency)}</section>${paging(parts, (p) => renderSupplier(id, p, receiptsPage), "supplier-parts", "parts")}<section class="table-panel"><div class="table-heading"><h2>Delivery history</h2></div>${movementsTable(receipts.items, currency)}</section>${paging(receipts, (p) => renderSupplier(id, partsPage, p), "supplier-receipts", "deliveries")}`;
    content
      .querySelector("#edit-supplier")
      ?.addEventListener("click", () =>
        supplierEditor(supplier, () =>
          renderSupplier(id, partsPage, receiptsPage),
        ),
      );
    bindPaging(
      parts,
      (p) => renderSupplier(id, p, receiptsPage),
      "supplier-parts",
    );
    bindPaging(
      receipts,
      (p) => renderSupplier(id, partsPage, p),
      "supplier-receipts",
    );
  }
  return {
    renderInventory,
    renderMovements,
    renderSuppliers,
    renderPart,
    renderSupplier,
  };
}
