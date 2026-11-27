import { api, esc, money, submit, message } from "./common.js";
import { availabilityBadge } from "./inventory-ui.js";

const stateNames = {
  reserved: "Reserved",
  used: "Used",
  released: "Released",
  returned: "Returned",
};
export function repairPartsHtml(repair, readOnly = false) {
  const editable =
    !readOnly &&
    !["completed", "cancelled"].includes(repair.status) &&
    !repair.quote_locked;
  return `<section class="panel repair-panel"><div class="table-heading"><h3>Parts</h3>${editable ? '<button class="button secondary small-button" id="reserve-part">Reserve part</button>' : ""}</div><div class="table-scroll"><table><thead><tr><th>Part</th><th>Qty</th><th>Price</th><th>State</th>${editable ? "<th></th>" : ""}</tr></thead><tbody>${(repair.parts || []).map((row) => `<tr><td>${esc(row.name)}<small class="mono">${esc(row.sku)}</small></td><td>${row.quantity}</td><td>${esc(money(row.sale_price_cents, repair.currency))}</td><td><span class="badge stock-${row.state === "reserved" ? "low" : row.state === "used" ? "in_stock" : "neutral"}">${esc(stateNames[row.state])}</span></td>${editable ? `<td>${row.state === "reserved" ? `<button class="table-link" data-part-action="use" data-allocation="${row.id}">Use</button><button class="table-link" data-part-action="release" data-allocation="${row.id}">Release</button>` : row.state === "used" ? `<button class="table-link" data-part-action="return" data-allocation="${row.id}">Return</button>` : ""}</td>` : ""}</tr>`).join("") || '<tr><td colspan="5" class="empty">No parts added to this repair.</td></tr>'}</tbody></table></div><div class="cost-breakdown"><p><span>Work & services</span><strong>${esc(money(repair.labor_total_cents ?? repair.total_cents, repair.currency))}</strong></p><p><span>Parts</span><strong>${esc(money(repair.parts_total_cents || 0, repair.currency))}</strong></p><p class="grand-total"><span>Repair total</span><strong>${esc(money(repair.total_cents, repair.currency))}</strong></p></div><p class="tiny muted">Reserved parts are included in the estimate. Stock is deducted when used.</p></section>`;
}

export function bindRepairParts(context, repair, mutate) {
  if (context.readOnly) return;
  const { content, openDialog, dialog, fail } = context;
  content
    .querySelector("#reserve-part")
    ?.addEventListener("click", () => reserveEditor().catch(fail));
  content.querySelectorAll("[data-part-action]").forEach((button) =>
    button.addEventListener("click", () => {
      const allocation = repair.parts.find(
        (row) => row.id === Number(button.dataset.allocation),
      );
      actionEditor(allocation, button.dataset.partAction);
    }),
  );
  async function reserveEditor() {
    openDialog(
      "Reserve a part",
      `<form id="reserve-form" method="post"><div class="customer-search"><label>Search parts<input name="q" maxlength="100" placeholder="SKU, part or model"></label><button class="button secondary small-button" id="find-repair-part" type="button">Find</button></div><label>Part<select name="part_id" required><option value="">Loading parts…</option></select></label><p id="part-availability" class="small muted" role="status"></p><label>Quantity<input type="number" name="quantity" min="1" max="10000" value="1" required></label><p class="form-message" id="reserve-message" role="status"></p><button class="button primary" type="submit">Reserve part</button></form>`,
    );
    const form = document.querySelector("#reserve-form"),
      target = document.querySelector("#reserve-message"),
      key = crypto.randomUUID();
    let parts = [],
      sequence = 0;
    function selection() {
      const part = parts.find(
        (row) => row.id === Number(form.elements.part_id.value),
      );
      document.querySelector("#part-availability").innerHTML = part
        ? `${availabilityBadge(part)} ${part.available} available · ${esc(money(part.sale_price_cents, repair.currency))} each`
        : "Choose a part to check availability.";
      form.elements.quantity.max = part
        ? String(Math.min(10000, part.available))
        : "10000";
      form.querySelector('[type="submit"]').disabled =
        !part || part.available < 1;
    }
    async function search() {
      const run = ++sequence,
        find = document.querySelector("#find-repair-part");
      find.disabled = true;
      message(target, "");
      try {
        const data = await api(
          `/repairs/${repair.id}/available-parts?q=${encodeURIComponent(form.elements.q.value)}&page_size=50`,
        );
        if (run !== sequence || !form.isConnected) return;
        parts = data.items;
        form.elements.part_id.innerHTML =
          '<option value="">Choose a part</option>' +
          parts
            .map(
              (part) =>
                `<option value="${part.id}" ${part.available < 1 ? "disabled" : ""}>${esc(part.sku)} · ${esc(part.name)} · ${part.available} available</option>`,
            )
            .join("");
        if (!data.total)
          message(target, "No matching parts. Try another search.");
        else if (data.total > parts.length)
          message(
            target,
            "Showing the first 50 matches. Refine your search to find another part.",
          );
        selection();
      } catch (error) {
        message(target, error.message);
      } finally {
        if (run === sequence) find.disabled = false;
      }
    }
    document
      .querySelector("#find-repair-part")
      .addEventListener("click", search);
    form.elements.q.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        search();
      }
    });
    form.elements.part_id.addEventListener("change", selection);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, target, async () => {
        const part = parts.find(
          (row) => row.id === Number(form.elements.part_id.value),
        );
        if (!part) throw new Error("Choose an available part.");
        await mutate(
          `/repairs/${repair.id}/parts`,
          "POST",
          {
            request_key: key,
            version: repair.version,
            part_id: part.id,
            part_version: part.version,
            quantity: Number(form.elements.quantity.value),
          },
          "Part reserved.",
        );
        dialog.close();
      });
    });
    selection();
    await search();
  }
  function actionEditor(allocation, action) {
    const labels = {
      use: ["Use reserved part", "Installed during repair", "Use part"],
      release: [
        "Release reservation",
        "Part no longer required",
        "Release reservation",
      ],
      return: [
        "Return installed part",
        "Unused component removed and returned",
        "Return to stock",
      ],
    };
    const [title, reason, button] = labels[action];
    openDialog(
      title,
      `<form id="part-action-form" method="post"><p>${esc(allocation.name)} · ${allocation.quantity} units</p><p class="small muted">${action === "use" ? "This deducts stock and marks the reserved detail as used." : action === "release" ? "This makes the reserved stock available again." : "Return only parts physically available for reuse. This removes their cost from the repair."}</p><label>Reason<textarea name="reason" rows="3" minlength="3" maxlength="500" required>${esc(reason)}</textarea></label><p id="part-action-message" class="form-message" role="status"></p><button class="button primary" type="submit">${button}</button></form>`,
    );
    const form = document.querySelector("#part-action-form"),
      key = crypto.randomUUID();
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form, document.querySelector("#part-action-message"), async () => {
        await mutate(
          `/repairs/${repair.id}/parts/${allocation.id}/actions`,
          "POST",
          {
            request_key: key,
            version: repair.version,
            action,
            reason: form.elements.reason.value,
          },
          "Part movement recorded.",
        );
        dialog.close();
      });
    });
  }
}
