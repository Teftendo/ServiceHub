export const categories = {
  smartphone: "Smartphones",
  computer: "Computers",
  laptop: "Laptops",
  console: "Consoles",
  electronics: "Electronics",
};
export const statuses = {
  received: "Received",
  diagnosing: "Diagnosing",
  awaiting_approval: "Awaiting approval",
  awaiting_parts: "Awaiting parts",
  in_progress: "In progress",
  testing: "Testing",
  ready: "Ready for collection",
  completed: "Completed",
  cancelled: "Cancelled",
};
let csrfToken = "";
export function setCsrf(token) {
  csrfToken = token;
}
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}
export async function api(path, options = {}) {
  const method = options.method || "GET";
  const headers = { Accept: "application/json", ...options.headers };
  const init = {
    method,
    headers,
    credentials: "same-origin",
    cache: "no-store",
    signal: AbortSignal.timeout(15000),
  };
  if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-ServiceHub-Request"] = "1";
    if (csrfToken) headers["X-CSRF-Token"] = csrfToken;
    init.body = JSON.stringify(options.body ?? {});
  }
  let response;
  try {
    response = await fetch(`/api/v1${path}`, init);
  } catch {
    throw new ApiError(
      "Connection unavailable. Check the server and try again.",
      0,
    );
  }
  let data;
  try {
    data = await response.json();
  } catch {
    throw new ApiError(
      "The server returned an unexpected response. Try again.",
      response.status,
    );
  }
  if (!response.ok) {
    let message = data.detail || "The request could not be completed.";
    if (Array.isArray(message))
      message = message
        .map((e) => `${e.loc?.at(-1) || "Field"}: ${e.msg}`)
        .join(" · ");
    throw new ApiError(
      typeof message === "string"
        ? message
        : "The request could not be completed.",
      response.status,
    );
  }
  return data;
}
export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
export const money = (cents, currency = "EUR") =>
  new Intl.NumberFormat("en", { style: "currency", currency }).format(
    cents / 100,
  );
export const date = (seconds) =>
  new Intl.DateTimeFormat("en", { dateStyle: "medium" }).format(
    new Date(seconds * 1000),
  );
export const dateTime = (seconds) =>
  new Intl.DateTimeFormat("en", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(seconds * 1000));
export function cents(value) {
  const text = String(value).trim().replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(text))
    throw new Error("Enter a price with up to two decimal places.");
  const [whole, fraction = ""] = text.split(".");
  const amount = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  if (!Number.isSafeInteger(amount) || amount > 100000000)
    throw new Error("Price is too large.");
  return amount;
}
export const priceInput = (amount) =>
  `${Math.floor(amount / 100)}.${String(amount % 100).padStart(2, "0")}`;
export function message(element, text, kind = "error") {
  element.textContent = text;
  element.dataset.kind = kind;
}
export async function submit(form, target, action) {
  const button = form.querySelector('[type="submit"]');
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "Saving…";
  message(target, "", "info");
  try {
    await action();
  } catch (error) {
    message(target, error.message);
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}
export function badge(status) {
  return `<span class="badge status-${esc(status)}">${esc(statuses[status] || status)}</span>`;
}
export function timeline(items) {
  return `<ol class="timeline">${items.map((item) => `<li><span class="timeline-dot"></span><div><strong>${esc(statuses[item.status] || item.status)}</strong><time>${esc(dateTime(item.created_at))}</time></div></li>`).join("")}</ol>`;
}
let settingsPromise;
export function publicSettings() {
  settingsPromise ||= api("/public/settings").then((settings) => {
    document
      .querySelectorAll("[data-workshop-name]")
      .forEach((node) => (node.textContent = settings.name));
    document.querySelectorAll("[data-workshop-tagline]").forEach((node) => {
      if (node.textContent.replace(/\s+/g, " ").trim() !== settings.tagline)
        node.textContent = settings.tagline;
    });
    document
      .querySelectorAll("[data-demo]")
      .forEach((node) => (node.hidden = !settings.is_demo));
    return settings;
  });
  return settingsPromise;
}
export function globalError(error) {
  const target = document.querySelector("#global-message");
  target.classList.add("notice");
  target.textContent = error.message;
  const retry = document.createElement("button");
  retry.className = "button secondary small-button";
  retry.textContent = "Reload";
  retry.addEventListener("click", () => location.reload());
  target.append(" ", retry);
}
export async function copyText(text, target) {
  try {
    await navigator.clipboard.writeText(text);
    message(target, "Link copied.", "success");
  } catch {
    message(
      target,
      "Copy the link directly from the button or address bar.",
      "info",
    );
  }
}
