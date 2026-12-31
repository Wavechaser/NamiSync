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
  const branch = [{name, node_id:null}, ...view.crumbs].slice(-3);
  const root = view.chart_root ?? view;
  const total = BigInt(root.size ?? 0);
  // A branch outside the chart's density limits still gets parent links.
  const items = view.chart_root ? [] : branch.slice(0, -1).map((folder, depth) => ({...folder, kind:"ancestor", depth}));
  const depth = root.volume ? 1 : items.length;
  items.push({kind:"root", ...(view.chart_root ? branch[0] : branch.at(-1)), depth,
    size:root.size, logical:root.logical, offset:0n, total, unread:root.unread});
  for (const item of view.chart) {
    items.push({...item, kind:item.node_id ? "folder" : "other", depth:item.depth + depth + 1, total});
  }
  if (root.volume) {
    const {capacity, used, scanned, other, free} = driveBreakdown(root);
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
  const size = unscaled ? "Unscaled" : item.kind === "ancestor" ? "Parent folder"
    : item.size === null ? "Unknown" : formatByteCount(item.size);
  body.append(name);
  if (item.kind !== "ancestor") body.append(element("span", "", size.replaceAll(".00 ", " ")));
  label.append(body);
  let info = size;
  if (item.kind !== "root" && item.total) {
    const percent = share < 0.1 ? "<0.1" : share >= 99.95 && BigInt(item.size) !== item.total ? ">99.9" : Number(share.toFixed(1));
    info += " · " + percent + "%";
  }
  if (item.unread) info += " · Partial";
  const title = svg("title");
  const bytes = unscaled ? " · Capacity unknown" : item.size == null ? ""
    : " · " + item.size + (BigInt(item.size) === 1n ? " byte" : " bytes");
  const logical = item.logical === undefined ? "" : " · " + logicalSize(item.logical);
  renderFilesystemText(title, (item.name ?? "Files and other folders") + " · " + info + bytes + logical);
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
  let rowParent = null;
  let hint;

  function pathTo(current) {
    const path = [];
    for (let node = current; node; node = folders.get(node.item.parent_id)) path.unshift(node);
    return path;
  }

  function highlight() {
    const current = hovered ?? folders.get(active);
    const path = pathTo(current);
    for (const node of blocks) node.group.classList.toggle("on-path", path.includes(node));
    const id = path.find(node => node.item.parent_id === rowParent)?.item.node_id;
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
    const open = view.crumbs.at(-1)?.node_id ?? null;
    rowParent = view.chart_root ? open : null;
    const items = layout(view, path);
    const levels = Math.max(...items.map(item => item.depth)) + 1;
    blocks = items.map(item => block(item, levels));
    for (const node of blocks) {
      if (node.item.kind === "folder") folders.set(node.item.node_id, node);
    }
    const current = folders.get(open);
    const lineage = pathTo(current);
    const depth = current?.item.depth ?? items.find(item => item.kind === "root").depth;
    hint = (view.chart_root ?? view).volume ? "Drive and folder sizes use separate scales."
      : items.some(item => item.node_id) ? "Select a folder to open it." : "Folder size";
    for (const node of blocks) {
      const {group, item} = node;
      if (item.kind === "root" || item.kind === "ancestor" || item.kind === "folder") {
        if (item.node_id === open) group.classList.add("is-current");
        else {
          const outside = current && item.kind === "folder" && !lineage.includes(node) && !pathTo(node).includes(current);
          group.dataset.distance = outside ? "outside" : String(Math.abs(item.depth - depth));
          group.dataset.nodeId = item.node_id ?? "";
          group.addEventListener("click", () => navigate(item.node_id));
        }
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
