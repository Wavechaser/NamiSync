import { formatByteCount } from "./format.js";
import { element } from "./page_parts.js";
import { renderFilesystemText, renderText, visibleFilesystemText } from "./render.js";

const svg = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);

// Only the final conversion to screen coordinates is approximate. All levels
// use the same scanned total, including when the root is a volume.
function block(item, levels, total) {
  const group = svg("g");
  group.dataset.depth = String(item.depth + 1);
  if (item.node_id) group.dataset.nodeId = item.node_id;
  const rect = svg("rect");
  const label = svg("foreignObject");
  const share = 100 * Number(item.size) / Number(total);
  for (const part of [rect, label]) {
    part.style.x = 100 * item.depth / levels + "%";
    part.style.y = 100 * Number(item.offset) / Number(total) + "%";
    part.style.width = 100 / levels + "%";
    part.style.height = share + "%";
  }
  const body = element("div", "nami-icicle__label");
  const name = element("span");
  renderFilesystemText(name, item.name ?? "Other");
  const size = formatByteCount(item.size);
  body.append(name, element("span", "", size));
  label.append(body);
  const percent = share < 0.1 ? "<0.1" : share >= 99.95 && item.size !== total ? ">99.9" : Number(share.toFixed(1));
  const info = size + " · " + percent + "%" + (item.unread ? " · Incomplete" : "");
  const title = svg("title");
  const bytes = item.size + (item.size === "1" ? " byte" : " bytes");
  renderFilesystemText(title, (item.name ?? "Files and other folders") + " · " + info + " · " + bytes);
  group.append(title, rect, label);
  return {group, item, info};
}

export function createStorageChart(rows, navigate) {
  const card = element("div", "nami-card nami-icicle");
  card.ariaHidden = "true";
  const heading = element("div", "nami-icicle__heading");
  const ancestors = element("span");
  const name = element("span");
  const other = element("span", "nami-icicle__key", "Other");
  other.title = "Files and folders not shown individually";
  heading.append(ancestors, name, other);
  const detail = element("div", "nami-field__hint");
  const plot = svg("svg");
  card.append(heading, detail, plot);
  const folders = new Map();
  let blocks = [];
  let active = null;
  let hovered = null;
  let highlighted = null;

  function highlight() {
    const current = hovered ?? folders.get(active);
    const path = [];
    for (let node = current; node; node = folders.get(node.item.parent_id)) path.unshift(node);
    for (const node of blocks) node.group.classList.toggle("on-path", path.includes(node));
    const id = path[0]?.item.node_id;
    if (highlighted !== id) {
      highlighted = id;
      for (const row of rows.querySelectorAll(".nami-tree-row")) {
        row.classList.toggle("nami-storage__match", row.dataset.nodeId === id);
      }
    }
    renderText(ancestors, path.length > 1
      ? path.slice(0, -1).map(node => visibleFilesystemText(node.item.name)).join(" › ") + " › " : "");
    renderFilesystemText(name, current ? current.item.name ?? "Other" : "Folders by size");
    other.hidden = Boolean(current) || blocks.length === folders.size;
    renderText(detail, current
      ? current.info + (current.item.node_id ? "" : " · Files and other folders")
      : "Select a folder to open it.");
  }

  function render(view, selection) {
    folders.clear();
    plot.replaceChildren();
    active = selection?.nodeId;
    hovered = highlighted = null;
    const levels = Math.max(0, ...view.chart.map(item => item.depth)) + 1;
    blocks = view.chart.map(item => block(item, levels, view.size));
    for (const node of blocks) {
      const {group, item} = node;
      if (item.node_id) {
        folders.set(item.node_id, node);
        group.addEventListener("click", () => navigate(item.node_id));
      }
      group.addEventListener("pointerenter", () => { hovered = node; highlight(); });
      group.addEventListener("pointerleave", () => { hovered = null; highlight(); });
      plot.append(group);
    }
    highlight();
  }

  function decorate(row, item) {
    if (item.node_id === highlighted) row.classList.add("nami-storage__match");
    const node = folders.get(item.node_id);
    if (!node) return;
    row.addEventListener("pointerenter", () => { hovered = node; highlight(); });
    row.addEventListener("pointerleave", () => { hovered = null; highlight(); });
  }

  function focus(id) {
    hovered = null;
    active = id;
    highlight();
  }
  return {card, render, decorate, focus};
}
