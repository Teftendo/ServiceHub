import {
  api,
  categories,
  esc,
  publicSettings,
  globalError,
  submit,
  copyText,
} from "./common.js";
const form = document.querySelector("#request-form");
const category = document.querySelector("#request-category");
const serviceSelect = document.querySelector("#request-service");
const target = document.querySelector("#request-message");
const requestKey = crypto.randomUUID();
let services = [];
let ready = false;
try {
  [, services] = await Promise.all([publicSettings(), api("/public/services")]);
  category.innerHTML = Object.entries(categories)
    .map(([key, label]) => `<option value="${key}">${label}</option>`)
    .join("");
  function updateServices(selected = "") {
    serviceSelect.innerHTML =
      '<option value="">Not sure — request diagnostics</option>' +
      services
        .filter((service) => service.category === category.value)
        .map(
          (service) =>
            `<option value="${service.id}">${esc(service.name)}</option>`,
        )
        .join("");
    serviceSelect.value = selected;
  }
  const selected = services.find(
    (service) =>
      service.id ===
      Number(new URLSearchParams(location.search).get("service")),
  );
  if (selected) category.value = selected.category;
  updateServices(selected ? String(selected.id) : "");
  category.addEventListener("change", () => updateServices());
  ready = true;
} catch (error) {
  globalError(error);
}
form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!ready)
    return globalError(
      new Error("Load the service catalogue before submitting."),
    );
  submit(form, target, async () => {
    const values = Object.fromEntries(new FormData(form));
    values.request_key = requestKey;
    values.consent = form.elements.consent.checked;
    values.service_id = values.service_id ? Number(values.service_id) : null;
    const result = await api("/public/requests", {
      method: "POST",
      body: values,
    });
    form.hidden = true;
    document.querySelector("#request-reference").textContent = result.reference;
    const link = document.querySelector("#tracking-link");
    link.href = result.tracking_path;
    document
      .querySelector("#copy-tracking")
      .addEventListener("click", () =>
        copyText(link.href, document.querySelector("#copy-message")),
      );
    document.querySelector("#request-success").hidden = false;
    document
      .querySelector("#request-success")
      .scrollIntoView({ block: "center" });
  });
});
