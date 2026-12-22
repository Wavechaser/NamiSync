import { paintProgress } from "./render.js";

// Keep the track attached for the same row so its width transition can run.
export function renderFileProgress(cell, label, percent, lifecycle, key = lifecycle) {
  cell.dataset.lifecycle = lifecycle;
  let progress = cell.children[0];
  if (!progress?.classList.contains("nami-progress")) {
    progress = cell.ownerDocument.createElement("div");
    progress.className = "nami-progress nami-progress--inline";
    progress.setAttribute("role", "progressbar");
    progress.ariaValueMin = "0";
    progress.ariaValueMax = "100";
    const bar = cell.ownerDocument.createElement("div");
    bar.className = "nami-progress__bar";
    progress.append(bar);
    cell.replaceChildren(progress);
  }
  progress.ariaLabel = label;
  progress.ariaValueNow = String(percent);
  paintProgress(progress, { value: percent, lifecycle }, key);
}
