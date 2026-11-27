import {
  api,
  categories,
  esc,
  money,
  publicSettings,
  globalError,
} from "./common.js";
const list = document.querySelector("#service-list");
const filters = document.querySelector("#category-filters");
try {
  const [settings, services] = await Promise.all([
    publicSettings(),
    api("/public/services"),
  ]);
  const keys = ["all", ...Object.keys(categories)];
  filters.innerHTML = keys
    .map(
      (key) =>
        `<button type="button" class="filter-button" data-category="${key}" aria-pressed="${key === "all"}">${key === "all" ? "All devices" : categories[key]}</button>`,
    )
    .join("");
  function render(category = "all") {
    const shown = services.filter(
      (service) => category === "all" || service.category === category,
    );
    list.innerHTML = shown.length
      ? shown
          .map(
            (service, index) =>
              `<article class="service-card"><span class="service-number">${String(index + 1).padStart(2, "0")}</span><div class="service-copy"><p class="eyebrow">${esc(categories[service.category])}</p><h3>${esc(service.name)}</h3><p class="service-description">${esc(service.description)}</p></div><p class="service-time">${service.duration_minutes} min</p><strong class="service-price"><small>From</small>${esc(money(service.price_cents, settings.currency))}</strong><a class="service-action" href="/request?service=${service.id}" aria-label="Request ${esc(service.name)}"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 7h10v10M7 17 17 7" /></svg></a></article>`,
          )
          .join("")
      : '<p class="empty service-empty">No services are published in this category. <a href="/request">Request diagnostics instead.</a></p>';
    filters
      .querySelectorAll("button")
      .forEach((button) =>
        button.setAttribute(
          "aria-pressed",
          String(button.dataset.category === category),
        ),
      );
  }
  filters.addEventListener("click", (event) => {
    const button = event.target.closest("[data-category]");
    if (button) render(button.dataset.category);
  });
  render();
  const contact = document.querySelector("#contact-details");
  contact.innerHTML = `${settings.email ? `<a href="mailto:${esc(settings.email)}">${esc(settings.email)}</a>` : ""}${settings.phone ? `<p>${esc(settings.phone)}</p>` : ""}${settings.address ? `<p>${esc(settings.address)}</p>` : ""}${settings.opening_hours ? `<p class="muted small">${esc(settings.opening_hours)}</p>` : ""}`;
  if (!contact.textContent.trim())
    contact.innerHTML =
      '<p class="muted">Use the repair request form to get in touch.</p>';
} catch (error) {
  list.textContent = "Services could not be loaded.";
  globalError(error);
}

if (
  window.IntersectionObserver &&
  !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
) {
  const sections = document.querySelectorAll("[data-reveal]");
  const observer = new window.IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add("is-visible");
        observer.unobserve(entry.target);
      }
    },
    { rootMargin: "0px 0px 60px 0px", threshold: 0.08 },
  );
  sections.forEach((section) => {
    section.classList.add("reveal-ready");
    observer.observe(section);
  });
}
