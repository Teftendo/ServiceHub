import { repairPartsHtml, bindRepairParts } from "./repair-parts.js";
import {
  api,
  esc,
  money,
  cents,
  priceInput,
  dateTime,
  categories,
  statuses,
  submit,
  message,
  badge,
  copyText,
} from "./common.js";
import { customerPickerHtml, bindCustomerPicker } from "./workspace-ui.js";

const labels = {
  "repair.created": "Repair created",
  "repair.status_changed": "Status changed",
  "repair.updated": "Assignment or notes updated",
  "repair.details_updated": "Repair details updated",
  "repair.item_added": "Estimate item added",
  "repair.item_updated": "Estimate item updated",
  "repair.item_removed": "Estimate item removed",
  "repair.comment_added": "Comment added",
  "repair.tracking_link_replaced": "Tracking link replaced",
  "customer.updated": "Customer details updated",
  "repair.part_reserve": "Part reserved",
  "repair.part_use": "Part used",
  "repair.part_release": "Reservation released",
  "repair.part_return": "Part returned",
  "repair.labor_cost_updated": "Labor cost updated",
};
const fields = {
  customer_id: "Customer",
  service_id: "Service",
  assigned_to_id: "Assigned to",
  device: "Device",
  category: "Category",
  issue: "Issue",
  internal_notes: "Internal notes",
  status: "Status",
  description: "Description",
  quantity: "Quantity",
  unit_price_cents: "Unit price",
  visibility: "Visibility",
  name: "Name",
  email: "Email",
  phone: "Phone",
};

export function historyHtml(entries, currency) {
  const value = (field, text) =>
    field === "unit_price_cents" && typeof text === "number"
      ? money(text, currency)
      : field === "status"
        ? Object.hasOwn(statuses, text)
          ? statuses[text]
          : String(text ?? "—")
        : field === "category"
          ? Object.hasOwn(categories, text)
            ? categories[text]
            : String(text ?? "—")
          : String(text ?? "—");
  return (
    entries
      .slice()
      .sort((a, b) => b.id - a.id)
      .map(
        (entry) =>
          `<details class="change-entry"><summary><span>${esc(labels[entry.kind] || entry.kind)}</span><time>${esc(dateTime(entry.created_at))}</time></summary><p class="tiny muted">${esc(entry.actor)}</p>${
            Object.entries(entry.details)
              .map(
                ([key, change]) =>
                  `<p class="change-value"><strong>${esc(fields[key] || key)}</strong> ${change !== null && typeof change === "object" && "before" in change ? `${esc(value(key, change.before))} → ${esc(value(key, change.after))}` : esc(value(key, change))}</p>`,
              )
              .join("") || '<p class="tiny muted">Action recorded.</p>'
          }</details>`,
      )
      .join("") || '<p class="empty">No recorded changes yet.</p>'
  );
}

export async function repairPage(context, id) {
  const { content, user, assignees, openDialog, dialog, toast, fail, heading } =
    context;
  const readOnly = Boolean(context.readOnly);
  const drafts = {};
  let repair = await api(`/repairs/${id}`);
  function capture() {
    for (const name of ["notes", "comment", "item"]) {
      const form = content.querySelector(`#${name}-form`);
      if (form) drafts[name] = Object.fromEntries(new FormData(form));
    }
  }
  function render(next, reset = []) {
    capture();
    reset.forEach((name) => delete drafts[name]);
    repair = next;
    document.title = `${repair.reference} · Teftendo ServiceHub`;
    const editable =
      !readOnly &&
      !["completed", "cancelled"].includes(repair.status) &&
      !repair.quote_locked;
    const people = assignees.slice();
    if (
      repair.assignee &&
      !people.some((person) => person.id === repair.assignee.id)
    )
      people.push(repair.assignee);
    const notes = drafts.notes || {
      internal_notes: repair.internal_notes,
      assigned_to_id: String(repair.assignee?.id || ""),
    };
    if (user.role !== "admin")
      notes.assigned_to_id = String(repair.assignee?.id || "");
    const comment = drafts.comment || { visibility: "internal", body: "" };
    const item = drafts.item || {
      description: "",
      quantity: "1",
      price: "0.00",
    };
    const canOpenCustomer = ["admin", "viewer"].includes(user.role);
    content.innerHTML =
      heading(
        esc(repair.reference),
        `Updated ${esc(dateTime(repair.updated_at))}`,
        '<a class="button secondary" href="/staff#repairs">Back to repairs</a>',
      ) +
      `<div class="repair-title"><div><h2>${esc(repair.device)}</h2><p class="small muted">${esc(categories[repair.category])}</p></div><div class="actions">${badge(repair.status)}<button id="reload-repair" class="button secondary small-button">Reload saved data</button></div></div><div class="repair-layout"><div><section class="panel repair-panel"><div class="table-heading"><h3>Repair details</h3>${user.role === "admin" ? '<button id="edit-order" class="button secondary small-button">Edit order</button>' : ""}</div><div class="repair-summary"><p>${canOpenCustomer ? `<a class="inline-link" href="/staff/customers/${repair.customer.id}">${esc(repair.customer.name)}</a>` : esc(repair.customer.name)}<br><a class="muted small inline-link" href="mailto:${esc(repair.customer.email)}">${esc(repair.customer.email)}</a>${repair.customer.phone ? `<br><span class="muted small">${esc(repair.customer.phone)}</span>` : ""}</p><p class="preserve-lines">${esc(repair.issue)}</p></div></section>
    <section class="panel repair-panel"><h3>Work & services</h3><div class="table-scroll"><table><thead><tr><th>Work / part</th><th>Qty</th><th>Price</th><th>Total</th>${editable ? "<th></th>" : ""}</tr></thead><tbody>${repair.items.map((row) => `<tr><td>${esc(row.description)}</td><td>${row.quantity}</td><td>${esc(money(row.unit_price_cents, repair.currency))}</td><td>${esc(money(row.unit_price_cents * row.quantity, repair.currency))}</td>${editable ? `<td><button data-edit-item="${row.id}" class="table-link">Edit</button><button data-remove-item="${row.id}" class="table-link">Remove</button></td>` : ""}</tr>`).join("") || `<tr><td colspan="5" class="muted">No estimate items yet.</td></tr>`}</tbody></table></div><div class="detail-total"><span>Work / service subtotal</span><strong>${esc(money(repair.labor_total_cents ?? repair.total_cents, repair.currency))}</strong></div>${editable ? `<form id="item-form" method="post"><div class="item-form"><label>Description<input name="description" minlength="2" maxlength="150" required value="${esc(item.description)}"></label><label>Qty<input name="quantity" type="number" min="1" max="100" required value="${esc(item.quantity)}"></label><label>Unit price<input name="price" inputmode="decimal" required value="${esc(item.price)}"></label></div><p id="item-message" class="form-message" role="status"></p><button class="button secondary small-button" type="submit">Add item</button></form>` : !readOnly ? `<p class="tiny muted">${repair.quote_locked ? "The issued invoice locks quoted work and parts." : "The estimate is locked for this finalized repair."}</p>` : ""}</section>
    ${repairPartsHtml(repair, readOnly)}
    <section class="panel repair-panel"><h3>Comments</h3><div class="comments-list">${
      repair.comments
        .slice()
        .reverse()
        .map(
          (entry) =>
            `<article class="comment"><div><span class="badge">${entry.visibility === "public" ? "Public" : "Internal"}</span><span class="tiny muted">${esc(entry.author)} · ${esc(dateTime(entry.created_at))}</span></div><p class="preserve-lines">${esc(entry.body)}</p></article>`,
        )
        .join("") || '<p class="empty">No comments yet.</p>'
    }</div>${readOnly ? "" : `<form id="comment-form" method="post"><label>Visibility<select name="visibility"><option value="internal" ${comment.visibility === "internal" ? "selected" : ""}>Internal — employees only</option><option value="public" ${comment.visibility === "public" ? "selected" : ""}>Public — visible to the customer</option></select></label><label>Comment<textarea name="body" rows="3" maxlength="2000" required>${esc(comment.body)}</textarea></label><p id="comment-message" class="form-message" role="status"></p><button class="button primary small-button" type="submit">Add comment</button></form>`}</section>
    <section class="panel repair-panel"><h3>Change history</h3><div class="change-history">${historyHtml(repair.changes, repair.currency)}</div></section></div>
    <aside><section class="panel repair-panel"><h3>Status</h3>${readOnly ? `<p class="small">${esc(statuses[repair.status])}</p>` : repair.allowed_statuses.length ? `<form id="status-form" method="post"><label>Next status<select name="status">${repair.allowed_statuses.map((key) => `<option value="${key}">${statuses[key]}</option>`).join("")}</select></label><p id="status-message" class="form-message" role="status"></p><button class="button primary full-width" type="submit">Update status</button></form>` : '<p class="small muted">This repair is finalized.</p>'}</section>
    <section class="panel repair-panel"><h3>Assignment & notes</h3>${readOnly ? `<p class="small"><strong>Assigned to</strong><br>${esc(repair.assignee?.name || "Unassigned")}</p><p class="small preserve-lines">${esc(repair.internal_notes || "No internal notes.")}</p>` : `<form id="notes-form" method="post"><label>Assigned to<select name="assigned_to_id" ${user.role !== "admin" ? "disabled" : ""}><option value="">Unassigned</option>${people.map((person) => `<option value="${person.id}" ${String(person.id) === notes.assigned_to_id ? "selected" : ""}>${esc(person.name)}</option>`).join("")}</select></label><label>Internal notes<textarea name="internal_notes" rows="5" maxlength="3000">${esc(notes.internal_notes)}</textarea></label><p id="notes-message" class="form-message" role="status"></p><button class="button secondary full-width" type="submit">Save details</button></form>`}</section>
    ${["admin", "viewer"].includes(user.role) ? '<section id="repair-finances" class="panel repair-panel"><p class="muted small">Loading finances…</p></section>' : ""}
    <section class="panel repair-panel"><h3>Client tracking link</h3><label>Private link<input id="detail-link" readonly value="${esc(location.origin + repair.tracking_path)}"></label><div class="actions"><button id="copy-detail-link" class="button secondary small-button">Copy link</button><a class="button secondary small-button" href="${esc(repair.tracking_path)}">Open tracking</a></div><p id="link-message" class="tiny" role="status"></p>${readOnly ? "" : '<details class="replace-link"><summary>Replace tracking link</summary><p class="tiny muted">The current link will stop working.</p><button id="replace-link" class="button secondary small-button">Create replacement link</button></details>'}</section></aside></div>`;
    bind();
    if (["admin", "viewer"].includes(user.role) && context.finance) {
      context.finance
        .renderRepairFinance(repair, content.querySelector("#repair-finances"))
        .catch((error) => {
          const target = content.querySelector("#repair-finances");
          if (target)
            target.innerHTML = `<p class="notice">${esc(error.message)}</p>`;
        });
    }
  }
  async function mutate(path, method, body, text, reset = []) {
    const next = await api(path, { method, body });
    render(next, reset);
    toast(text);
  }
  function attach(name, action) {
    const form = content.querySelector(`#${name}-form`);
    form?.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, content.querySelector(`#${name}-message`), () =>
        action(form),
      );
    });
  }
  function bind() {
    bindRepairParts(context, repair, mutate);
    document
      .querySelector("#reload-repair")
      .addEventListener("click", async () => {
        try {
          render(await api(`/repairs/${id}`), ["notes", "comment", "item"]);
        } catch (error) {
          fail(error);
        }
      });
    document
      .querySelector("#edit-order")
      ?.addEventListener("click", () => editDetails().catch(fail));
    document
      .querySelector("#copy-detail-link")
      .addEventListener("click", () =>
        copyText(
          document.querySelector("#detail-link").value,
          document.querySelector("#link-message"),
        ),
      );
    document
      .querySelector("#replace-link")
      ?.addEventListener("click", async (event) => {
        event.target.disabled = true;
        try {
          await mutate(
            `/repairs/${id}/tracking-link`,
            "POST",
            { version: repair.version },
            "Previous link revoked. New link created.",
          );
        } catch (error) {
          message(document.querySelector("#link-message"), error.message);
          event.target.disabled = false;
        }
      });
    attach("status", (form) =>
      mutate(
        `/repairs/${id}/status`,
        "PATCH",
        { status: form.elements.status.value, version: repair.version },
        "Status updated.",
      ),
    );
    attach("notes", (form) =>
      mutate(
        `/repairs/${id}`,
        "PATCH",
        {
          internal_notes: form.elements.internal_notes.value,
          assigned_to_id:
            user.role === "admin"
              ? Number(form.elements.assigned_to_id.value) || null
              : repair.assignee?.id || null,
          version: repair.version,
        },
        "Repair saved.",
        ["notes"],
      ),
    );
    attach("comment", (form) =>
      mutate(
        `/repairs/${id}/comments`,
        "POST",
        {
          body: form.elements.body.value,
          visibility: form.elements.visibility.value,
          version: repair.version,
        },
        "Comment added.",
        ["comment"],
      ),
    );
    attach("item", (form) =>
      mutate(
        `/repairs/${id}/items`,
        "POST",
        {
          description: form.elements.description.value,
          quantity: Number(form.elements.quantity.value),
          unit_price_cents: cents(form.elements.price.value),
          version: repair.version,
        },
        "Estimate item added.",
        ["item"],
      ),
    );
    content
      .querySelectorAll("[data-edit-item]")
      .forEach((button) =>
        button.addEventListener("click", () =>
          editItem(
            repair.items.find(
              (row) => row.id === Number(button.dataset.editItem),
            ),
          ),
        ),
      );
    content.querySelectorAll("[data-remove-item]").forEach((button) =>
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          await mutate(
            `/repairs/${id}/items/${button.dataset.removeItem}?version=${repair.version}`,
            "DELETE",
            {},
            "Estimate item removed.",
          );
        } catch (error) {
          fail(error);
          button.disabled = false;
        }
      }),
    );
  }
  function editItem(item) {
    openDialog(
      "Edit estimate item",
      `<form id="edit-item-form" method="post"><label>Description<input name="description" maxlength="150" minlength="2" value="${esc(item.description)}" required></label><div class="form-grid"><label>Quantity<input name="quantity" type="number" min="1" max="100" value="${item.quantity}" required></label><label>Unit price (${esc(repair.currency)})<input name="price" inputmode="decimal" value="${priceInput(item.unit_price_cents)}" required></label></div><p id="edit-item-message" class="form-message" role="status"></p><button class="button primary" type="submit">Save item</button></form>`,
    );
    const form = document.querySelector("#edit-item-form");
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, document.querySelector("#edit-item-message"), async () => {
        await mutate(
          `/repairs/${id}/items/${item.id}`,
          "PATCH",
          {
            description: form.elements.description.value,
            quantity: Number(form.elements.quantity.value),
            unit_price_cents: cents(form.elements.price.value),
            version: repair.version,
          },
          "Estimate item updated.",
        );
        dialog.close();
      });
    });
  }
  async function editDetails() {
    const services = await api("/services");
    openDialog(
      "Edit repair details",
      `<form id="edit-order-form" method="post">${customerPickerHtml(repair.customer)}<p class="tiny muted">Changing the customer also replaces the private tracking link.</p><div class="form-grid"><label>Category<select name="category">${Object.entries(
        categories,
      )
        .map(
          ([key, label]) =>
            `<option value="${key}" ${key === repair.category ? "selected" : ""}>${label}</option>`,
        )
        .join(
          "",
        )}</select></label><label>Service<select name="service_id"></select></label></div><label>Device<input name="device" minlength="2" maxlength="150" value="${esc(repair.device)}" required></label><label>Issue<textarea name="issue" rows="4" minlength="10" maxlength="3000" required>${esc(repair.issue)}</textarea></label><p class="tiny muted">Saved estimate items are edited separately.</p><p id="edit-order-message" class="form-message" role="status"></p><button class="button primary" type="submit">Save order</button></form>`,
    );
    const form = document.querySelector("#edit-order-form");
    const picker = form.querySelector("[data-customer-select]");
    bindCustomerPicker(form, api, repair.customer);
    function options(selected = "") {
      form.elements.service_id.innerHTML =
        '<option value="">No catalogue service</option>' +
        services
          .filter(
            (service) =>
              service.category === form.elements.category.value &&
              (service.is_active || service.id === repair.service_id),
          )
          .map(
            (service) =>
              `<option value="${service.id}">${esc(service.name)}${service.is_active ? "" : " (archived)"}</option>`,
          )
          .join("");
      form.elements.service_id.value = selected;
    }
    options(String(repair.service_id || ""));
    form.elements.category.addEventListener("change", () => options());
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, document.querySelector("#edit-order-message"), async () => {
        await mutate(
          `/repairs/${id}/details`,
          "PATCH",
          {
            customer_id: Number(picker.value),
            category: form.elements.category.value,
            device: form.elements.device.value,
            issue: form.elements.issue.value,
            service_id: Number(form.elements.service_id.value) || null,
            version: repair.version,
          },
          "Repair details saved.",
        );
        dialog.close();
      });
    });
  }
  render(repair);
}
