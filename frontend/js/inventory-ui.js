import { esc, money, dateTime, categories } from "./common.js";

export const movementLabels = {
  opening: "Opening stock",
  receipt: "Receipt",
  reserve: "Reservation",
  use: "Used in repair",
  release: "Released",
  return: "Return",
  write_off: "Write-off",
  adjustment: "Adjustment",
};
export function availabilityBadge(part) {
  const labels = {
    in_stock: "In stock",
    low: "Low stock",
    out: "Out of stock",
  };
  return `<span class="badge stock-${esc(part.availability)}">${esc(labels[part.availability] || "Unknown")}</span>${part.is_active ? "" : '<span class="badge">Archived</span>'}`;
}
export function partsTable(rows, currency) {
  return `<div class="table-scroll"><table><thead><tr><th>Part</th><th>Category</th><th>Available</th><th>Purchase / sale</th><th>Supplier</th><th></th></tr></thead><tbody>${rows.map((part) => `<tr><td><strong>${esc(part.name)}</strong><small class="mono">${esc(part.sku)}</small><small>${esc(part.compatible_models.slice(0, 2).join(", "))}</small></td><td>${esc(categories[part.category])}</td><td>${availabilityBadge(part)}<small>${part.available} available · ${part.on_hand} on hand · ${part.reserved} reserved</small></td><td>${esc(money(part.purchase_price_cents, currency))}<small>${esc(money(part.sale_price_cents, currency))}</small></td><td>${part.supplier ? `<a class="inline-link" href="/staff/suppliers/${part.supplier.id}">${esc(part.supplier.name)}</a>` : "—"}</td><td><a class="table-link" href="/staff/parts/${part.id}">Open</a></td></tr>`).join("") || '<tr><td class="empty" colspan="6">No parts match this view.</td></tr>'}</tbody></table></div>`;
}
const signed = (value) => (value > 0 ? `+${value}` : String(value));
export function movementsTable(rows, currency) {
  return `<div class="table-scroll"><table><thead><tr><th>Date / employee</th><th>Part</th><th>Operation</th><th>Stock / reserve</th><th>Balance after</th><th>Reference / reason</th></tr></thead><tbody>${rows.map((row) => `<tr><td>${esc(dateTime(row.created_at))}<small>${esc(row.actor)}</small></td><td><a class="inline-link" href="/staff/parts/${row.part_id}">${esc(row.name)}</a><small class="mono">${esc(row.sku)}</small></td><td>${esc(movementLabels[row.kind])}<small>${row.quantity} units · ${esc(money(row.purchase_price_cents, currency))} unit cost</small></td><td>${signed(row.delta_on_hand)} stock<small>${signed(row.delta_reserved)} reserved</small></td><td>${row.on_hand_after} on hand<small>${row.reserved_after} reserved</small></td><td>${row.repair_id ? `<a class="inline-link" href="/staff/repairs/${row.repair_id}">${esc(row.repair_reference)}</a>` : row.supplier ? `<a class="inline-link" href="/staff/suppliers/${row.supplier.id}">${esc(row.supplier.name)}</a>` : "—"}<small class="movement-reason">${esc(row.reason)}</small></td></tr>`).join("") || '<tr><td class="empty" colspan="6">No stock movements match this view.</td></tr>'}</tbody></table></div>`;
}
export function optionsHtml(values, selected, empty = null) {
  return (
    (empty === null ? "" : `<option value="">${esc(empty)}</option>`) +
    Object.entries(values)
      .map(
        ([value, label]) =>
          `<option value="${esc(value)}" ${String(selected) === value ? "selected" : ""}>${esc(label)}</option>`,
      )
      .join("")
  );
}
export function editablePart(part) {
  return Object.fromEntries(
    [
      "sku",
      "name",
      "description",
      "category",
      "compatible_models",
      "purchase_price_cents",
      "sale_price_cents",
      "minimum_stock",
      "supplier_id",
      "is_active",
      "version",
    ].map((key) => [key, part[key]]),
  );
}
