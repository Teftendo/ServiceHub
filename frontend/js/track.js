import { trackingProgress } from "./tracking-ui.js";
import {
  api,
  esc,
  money,
  badge,
  timeline,
  date,
  publicSettings,
  globalError,
  submit,
} from "./common.js";
publicSettings().catch(globalError);
const form = document.querySelector("#track-form");
const input = document.querySelector("#tracking-token");
const target = document.querySelector("#track-message");
const result = document.querySelector("#tracking-result");
function tokenFrom(value) {
  const text = value.trim();
  return text.includes("#") ? text.split("#").at(-1) : text;
}
async function lookup() {
  result.hidden = true;
  const token = tokenFrom(input.value);
  if (!/^[A-Za-z0-9_-]{32,64}$/.test(token))
    throw new Error("Paste a valid private tracking link or token.");
  const repair = await api("/public/track", {
    headers: { "X-Tracking-Token": token },
  });
  result.innerHTML = `<div class="section-heading"><div><p class="eyebrow">${esc(repair.reference)}</p><h2>${esc(repair.device)}</h2></div>${badge(repair.status)}</div><div class="tracking-meta"><span>Received ${esc(date(repair.created_at))}</span><span>Estimate ${esc(money(repair.total_cents, repair.currency))}</span></div>${trackingProgress(repair.status, repair.history)}<section class="public-updates"><h3>Workshop updates</h3>${repair.comments.length ? repair.comments.map((entry) => `<article class="comment"><p class="preserve-lines">${esc(entry.body)}</p><time class="tiny muted">${esc(date(entry.created_at))}</time></article>`).join("") : '<p class="small muted">No public updates yet.</p>'}</section><details class="tracking-history"><summary>Status history</summary>${timeline(repair.history)}</details><p class="tiny muted">Last updated ${esc(date(repair.updated_at))}. Estimates may change after diagnosis.</p>`;
  result.hidden = false;
  history.replaceState(null, "", `/track#${encodeURIComponent(token)}`);
}
form.addEventListener("submit", (event) => {
  event.preventDefault();
  submit(form, target, lookup);
});
if (location.hash.length > 1) {
  input.value = location.hash.slice(1);
  submit(form, target, lookup);
}
