import { esc } from "./common.js";

const steps = [
  "Received",
  "Diagnosis",
  "Repair",
  "Testing",
  "Ready",
  "Completed",
];
const index = {
  received: 0,
  diagnosing: 1,
  awaiting_approval: 1,
  in_progress: 2,
  testing: 3,
  ready: 4,
  completed: 5,
};
export function trackingProgress(status, history = []) {
  const effectiveStatus =
    status === "cancelled"
      ? history.filter((entry) => entry.status !== "cancelled").at(-1)?.status
      : status;
  let current = index[effectiveStatus];
  if (effectiveStatus === "awaiting_parts")
    current = history.some((entry) => entry.status === "in_progress") ? 2 : 1;
  current ??= 0;
  return `<ol class="tracking-steps" aria-label="Repair stages">${steps.map((label, position) => `<li class="${position < current ? "is-done" : position === current && status !== "cancelled" ? "is-current" : "is-upcoming"}" ${position === current && status !== "cancelled" ? 'aria-current="step"' : ""}><span aria-hidden="true">${position < current ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5" /></svg>' : position + 1}</span><strong>${esc(label)}</strong></li>`).join("")}</ol>${status === "cancelled" ? '<p class="small muted">This repair was cancelled.</p>' : ""}`;
}
