import { esc } from "./common.js";

export function activityChart(points) {
  if (!points.length) return '<p class="empty">No activity in this period.</p>';
  const width = 920,
    height = 220,
    left = 38,
    right = 12,
    top = 12,
    bottom = height - 32,
    plotHeight = bottom - top,
    groupWidth = (width - left - right) / points.length,
    barWidth = Math.max(3, Math.min(14, groupWidth * 0.3));
  const maximum = Math.max(
    1,
    ...points.flatMap((point) => [point.created, point.completed]),
  );
  const barHeight = (value) =>
    value ? Math.max(2, (value / maximum) * plotHeight) : 0;
  const totalCreated = points.reduce((sum, p) => sum + p.created, 0);
  const totalCompleted = points.reduce((sum, p) => sum + p.completed, 0);
  return `<div class="chart-legend"><span class="legend-created">Created</span><span class="legend-completed">Completed</span></div><div class="activity-chart"><svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Created and completed repairs by day"><title>Repair activity, ${points.length} days</title>${[0, 0.5, 1].map((ratio) => `<line class="chart-grid" x1="${left}" y1="${top + plotHeight * ratio}" x2="${width - right}" y2="${top + plotHeight * ratio}"></line><text class="chart-axis" x="4" y="${top + plotHeight * ratio + 4}">${Math.round(maximum * (1 - ratio))}</text>`).join("")}${points
    .map((point, index) => {
      const center = left + groupWidth * index + groupWidth / 2;
      const created = barHeight(point.created);
      const completed = barHeight(point.completed);
      const showLabel =
        points.length <= 14 || index === 0 || index === points.length - 1;
      return `<g tabindex="0" data-chart-day="${index}" aria-label="${esc(point.date)}: created ${point.created}, completed ${point.completed}"><title>${esc(point.date)} · Created ${point.created} · Completed ${point.completed}</title><rect class="chart-bar chart-created" x="${center - barWidth - 1}" y="${bottom - created}" width="${barWidth}" height="${created}" rx="2"></rect><rect class="chart-bar chart-completed" x="${center + 1}" y="${bottom - completed}" width="${barWidth}" height="${completed}" rx="2"></rect>${showLabel ? `<text class="chart-axis chart-day" x="${center}" y="${height - 8}" text-anchor="middle">${esc(point.date.slice(5))}</text>` : ""}</g>`;
    })
    .join(
      "",
    )}</svg></div><p id="chart-readout" class="tiny muted" aria-live="polite">Created ${totalCreated} · Completed ${totalCompleted}</p>`;
}

export function bindActivityChart(root, points) {
  const readout = root.querySelector("#chart-readout");
  if (!readout) return;
  function show(event) {
    const target = event.target.closest("[data-chart-day]");
    if (!target) return;
    const point = points[Number(target.dataset.chartDay)];
    readout.textContent = `${point.date} · Created ${point.created} · Completed ${point.completed}`;
  }
  root.querySelector(".activity-chart")?.addEventListener("pointerover", show);
  root.querySelector(".activity-chart")?.addEventListener("focusin", show);
}
