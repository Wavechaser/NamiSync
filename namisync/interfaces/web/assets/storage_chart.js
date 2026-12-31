import { formatByteCount } from "./format.js";
import { element } from "./page_parts.js";
import { renderFilesystemText, renderText, visibleFilesystemText } from "./render.js";

const svg = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);

export function driveBreakdown(view) {
  const bytes = value => value === null ? null : BigInt(value);
  const capacity = bytes(view.capacity);
  const used = bytes(view.used);
  const scanned = bytes(view.scanned);
  const other = used !== null && scanned !== null && used >= scanned ? used - scanned : null;
  const free = capacity !== null && used !== null && capacity >= used ? capacity - used : null;
  return {capacity, used, scanned, other, free};
}

export function logicalSize(value) {
  return value === null ? "Logical size unknown" : "Logical size: " + formatByteCount(value) + " (" + value + " bytes)";
}

function layout(view, path) {
  const name = path.replace(/[\\/]+$/, "").split(/[\\/]/).at(-1);
  const total = BigInt(view.size ?? 0);
  const depth = view.volume ? 1 : 0;
  const items = [{kind:"root", name, depth, size:total, logical:view.logical, offset:0n, total, unread:view.unread}];
  for (const item of view.chart) {
    items.push({...item, kind:item.node_id ? "folder" : "other", depth:item.depth + depth + 1, total});
  }
  if (view.volume) {
    const {capacity, used, scanned, other, free} = driveBreakdown(view);
    function segment(kind, name, offset, size) {
      if (size) items.push({kind, name, depth:0, offset, size, total:capacity});
    }
    if (free === null) {
      items.push({kind:"unknown", name:"Drive", depth:0, size:scanned, offset:0n, total:null});
    } else {
      if (other === null) segment("used", "Used", 0n, used);
      else {
        segment("scanned", "Scanned", 0n, scanned);
        segment("gap", "Other used space", scanned, other);
      }
      segment("free", "Free space", used, free);
    }
  }
  return items;
}

function block(item, levels) {
  const group = svg("g");
  group.dataset.depth = String(item.depth);
  group.dataset.kind = item.kind;
  if (item.node_id) group.dataset.nodeId = item.node_id;
  const rect = svg("rect");
  const label = svg("foreignObject");
  const share = item.total ? 100 * Number(item.size) / Number(item.total) : 100;
  for (const part of [rect, label]) {
    part.style.x = 100 * item.depth / levels + "%";
    part.style.y = item.total ? 100 * Number(item.offset) / Number(item.total) + "%" : "0%";
    part.style.width = 100 / levels + "%";
    part.style.height = share + "%";
  }
  const body = element("div", "nami-icicle__label");
  const name = element("span");
  renderFilesystemText(name, item.name ?? "Other");
  const unscaled = item.kind === "unknown";
  const size = unscaled ? "Unscaled" : formatByteCount(item.size);
  body.append(name, element("span", "", size.replaceAll(".00 ", " ")));
  label.append(body);
  let info = size;
  if (item.kind !== "root" && !unscaled) {
    const percent = share < 0.1 ? "<0.1" : share >= 99.95 && BigInt(item.size) !== item.total ? ">99.9" : Number(share.toFixed(1));
    info += " · " + percent + "%";
  }
  if (item.unread) info += " · Partial";
  const title = svg("title");
  const bytes = unscaled ? "Capacity unknown" : item.size + (BigInt(item.size) === 1n ? " byte" : " bytes");
  const logical = item.logical === undefined ? "" : " · " + logicalSize(item.logical);
  renderFilesystemText(title, (item.name ?? "Files and other folders") + " · " + info + " · " + bytes + logical);
  group.append(title);
  if (!unscaled) group.append(rect);
  group.append(label);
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
  let hint;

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
    other.hidden = Boolean(current) || !blocks.some(node => node.item.kind === "other");
    renderText(detail, current
      ? current.info + (current.item.kind === "other" ? " · Files and other folders" : "")
      : hint);
  }

  function render(view, selection, path) {
    folders.clear();
    plot.replaceChildren();
    active = selection?.nodeId;
    hovered = highlighted = null;
    blocks = [];
    if (view.size === null && !view.volume) return;
    const items = layout(view, path);
    const levels = Math.max(...items.map(item => item.depth)) + 1;
    blocks = items.map(item => block(item, levels));
    hint = view.volume ? "Drive and folder sizes use separate scales."
      : items.some(item => item.node_id) ? "Select a folder to open it." : "Folder size";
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
