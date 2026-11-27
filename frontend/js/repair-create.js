import { api, esc, categories, priceInput, cents, submit } from "./common.js";
import { customerPickerHtml, bindCustomerPicker } from "./workspace-ui.js";

export async function createRepairDialog(
  { openDialog, dialog, settings, assignees },
  customer = null,
) {
  const services = (await api("/services")).filter(
    (service) => service.is_active,
  );
  const key = crypto.randomUUID();
  openDialog(
    "New repair",
    `<form id="staff-repair-form" method="post"><label>Customer type<select name="customer_mode"><option value="existing">Existing customer</option><option value="new">New customer</option></select></label><div id="existing-customer">${customerPickerHtml(customer)}</div><div id="new-customer" hidden><div class="form-grid"><label>Full name<input name="customer_name" maxlength="100"></label><label>Email<input name="customer_email" type="email" maxlength="254"></label></div><label>Phone<input name="customer_phone" maxlength="40"></label></div><div class="form-grid"><label>Device category<select name="category">${Object.entries(
      categories,
    )
      .map(([key, label]) => `<option value="${key}">${label}</option>`)
      .join(
        "",
      )}</select></label><label>Service<select name="service_id"><option value="">No catalogue service</option></select></label></div><label>Device model<input name="device" minlength="2" maxlength="150" required></label><label>Issue<textarea name="issue" rows="3" minlength="10" maxlength="3000" required></textarea></label><div class="form-grid"><label>Initial estimate (${esc(settings.currency)})<input name="estimate" inputmode="decimal" placeholder="No estimate yet"></label><label>Assigned to<select name="assigned_to_id"><option value="">Unassigned</option>${assignees.map((person) => `<option value="${person.id}">${esc(person.name)}</option>`).join("")}</select></label></div><label>Internal notes<textarea name="internal_notes" rows="2" maxlength="3000"></textarea></label><div class="form-message" id="staff-repair-message" role="status"></div><button class="button primary" type="submit">Create repair</button></form>`,
  );
  const form = document.querySelector("#staff-repair-form");
  const picker = form.querySelector("[data-customer-select]");
  bindCustomerPicker(form, api, customer);
  function mode() {
    const isNew = form.elements.customer_mode.value === "new";
    form.querySelector("#new-customer").hidden = !isNew;
    form.querySelector("#existing-customer").hidden = isNew;
    picker.required = !isNew;
    form.elements.customer_name.required = isNew;
    form.elements.customer_email.required = isNew;
  }
  form.elements.customer_mode.addEventListener("change", mode);
  mode();
  function serviceOptions() {
    form.elements.service_id.innerHTML =
      '<option value="">No catalogue service</option>' +
      services
        .filter((service) => service.category === form.elements.category.value)
        .map(
          (service) =>
            `<option value="${service.id}">${esc(service.name)}</option>`,
        )
        .join("");
  }
  form.elements.category.addEventListener("change", serviceOptions);
  serviceOptions();
  form.elements.service_id.addEventListener("change", () => {
    const selected = services.find(
      (service) => service.id === Number(form.elements.service_id.value),
    );
    if (selected)
      form.elements.estimate.value = priceInput(selected.price_cents);
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit(form, document.querySelector("#staff-repair-message"), async () => {
      const values = Object.fromEntries(new FormData(form));
      const body = {
        request_key: key,
        device: values.device,
        category: values.category,
        issue: values.issue,
        service_id: Number(values.service_id) || null,
        assigned_to_id: Number(values.assigned_to_id) || null,
        internal_notes: values.internal_notes,
        estimate_cents:
          values.estimate.trim() === "" ? null : cents(values.estimate),
      };
      if (values.customer_mode === "new")
        body.customer = {
          name: values.customer_name,
          email: values.customer_email,
          phone: values.customer_phone,
        };
      else body.customer_id = Number(picker.value);
      const repair = await api("/repairs", { method: "POST", body });
      dialog.close();
      location.assign(`/staff/repairs/${repair.id}`);
    });
  });
}
