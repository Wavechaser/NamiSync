import { formatByteCount } from "./format.js";
import { createIcon } from "./icons.js";
import { button, element } from "./page_parts.js";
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
  const depth = items.length;
  const focus = view.chart_root && view.chart.find(item => item.node_id === branch.at(-1).node_id);
  items.push({kind:"root", ...branch.at(focus ? -2 - focus.depth : -1), depth,
    size:root.size, logical:root.logical, offset:0n, total, unread:root.unread});
  for (const item of view.chart) {
    items.push({...item, kind:item.node_id ? "folder" : "other", depth:item.depth + depth + 1, total});
  }
  return items;
}

function compactLink(folder, navigate) {
  const link = button("", "nami-button nami-icicle__sibling");
  const name = element("span");
  renderFilesystemText(name, folder.name);
  const size = formatByteCount(folder.size) + (folder.unread ? " · Partial" : "");
  link.title = name.textContent + " · " + size;
  link.append(name, element("span", "", size));
  link.addEventListener("click", () => navigate(folder.node_id));
  return link;
}

function driveBlocks(plot, root, browse) {
  const {scanned, other, free} = driveBreakdown(root);
  if (other === null) return [];
  const blocks = [];
  function paint() {
    const folded = browse.driveFolded;
    plot.style.flexGrow = folded ? 1 : Number(scanned);
    for (const {block, name, size} of blocks) {
      block.style.flexGrow = folded ? 0 : Number(size);
      block.ariaExpanded = String(!folded);
      block.title = (folded ? "Expand" : "Collapse") + " drive space";
      block.ariaLabel = name + " · " + formatByteCount(size) + " · " + block.title;
      block.replaceChildren(element("span", "", name), element("span", "", formatByteCount(size)),
        createIcon(document, folded ? "arrow-expand-all" : "arrow-collapse-all", "sm"));
    }
  }
  for (const [name, size] of [["Other used space", other], ["Free space", free]]) {
    if (!size) continue;
    const block = button("", "nami-button nami-icicle__space");
    block.addEventListener("click", () => {
      browse.driveFolded = !browse.driveFolded;
      paint();
    });
    blocks.push({block, name, size});
  }
  if (blocks.length) paint();
  return blocks.map(entry => entry.block);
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
  const size = item.kind === "ancestor" ? "Parent folder"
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
  const bytes = item.size == null ? ""
    : " · " + item.size + (BigInt(item.size) === 1n ? " byte" : " bytes");
  const logical = item.logical === undefined ? "" : " · " + logicalSize(item.logical);
  renderFilesystemText(title, (item.name ?? "Files and other folders") + " · " + info + bytes + logical);
  group.append(title, rect, label);
  return {group, item};
}

export function createStorageChart(rows, navigate, preview) {
  const card = element("div", "nami-card nami-icicle");
  const folders = new Map();
  let blocks = [];
  let active = null;
  let hovered = null;
  let highlighted = null;
  let rowParent = null;
  let openPath = [];
  let previousRoot;

  function pathTo(current) {
    const path = [];
    for (let node = current; node; node = folders.get(node.item.parent_id)) path.unshift(node);
    return path;
  }

  function highlight(showPath = false) {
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
    // Only chart hover can grow the path without moving the row under the pointer.
    const tail = [];
    if (showPath && current.item.kind === "folder" && !openPath.includes(current)) {
      for (const node of openPath) if (!path.includes(node)) tail.push("..");
      for (const node of path) if (!openPath.includes(node)) tail.push(visibleFilesystemText(node.item.name));
    }
    renderText(preview, tail.join(" › "));
    if (tail.length) preview.parentElement.scrollTop = preview.parentElement.scrollHeight;
  }

  function render(view, selection, path, browse) {
    folders.clear();
    const plot = svg("svg");
    plot.ariaHidden = "true";
    active = selection?.nodeId;
    hovered = highlighted = null;
    blocks = [];
    const open = view.crumbs.at(-1)?.node_id ?? null;
    rowParent = view.chart_root ? open : null;
    const items = layout(view, path);
    const root = items.find(item => item.kind === "root");
    if (previousRoot !== undefined && previousRoot !== root.node_id) plot.classList.add("nami-icicle__zoom");
    previousRoot = root.node_id;
    const scale = view.chart_root ?? view;
    const footer = scale.volume ? driveBlocks(plot, scale, browse) : view.siblings.map(folder => compactLink(folder, navigate));
    card.replaceChildren(plot, ...footer);
    const levels = Math.max(...items.map(item => item.depth)) + 1;
    blocks = items.map(item => block(item, levels));
    for (const node of blocks) {
      if (node.item.kind === "folder") folders.set(node.item.node_id, node);
    }
    const current = folders.get(open);
    openPath = pathTo(current);
    const depth = current?.item.depth ?? root.depth;
    for (const node of blocks) {
      const {group, item} = node;
      if (item.kind === "root" || item.kind === "ancestor" || item.kind === "folder") {
        if (item.node_id === open) group.classList.add("is-current");
        else {
          const outside = current && item.kind === "folder" && !openPath.includes(node) && !pathTo(node).includes(current);
          group.dataset.distance = outside ? "outside" : String(Math.abs(item.depth - depth));
          group.dataset.nodeId = item.node_id ?? "";
          group.addEventListener("click", () => navigate(item.node_id));
        }
      }
      group.addEventListener("pointerenter", () => { hovered = node; highlight(true); });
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
