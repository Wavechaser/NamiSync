import { formatByteCount } from "./format.js";
import { element } from "./page_parts.js";
import { renderFilesystemText, renderText, visibleFilesystemText } from "./render.js";

const svg = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);

// Physical usage and logical bytes can disagree, particularly with hard links.
// If logical bytes exceed usage, give the drive split its own scale.
function layout(view, path) {
  const name = path.replace(/[\\/]+$/, "").split(/[\\/]/).at(-1);
  const scanned = BigInt(view.size ?? 0);
  const drive = view.capacity !== null;
  const used = BigInt(view.used ?? 0);
  const total = drive ? BigInt(view.capacity) : scanned;
  const separate = drive && scanned > used;
  const items = [{kind:"root", name, depth:0, size:total, offset:0n, total,
    unread:view.unread, used:drive ? used : null}];
  for (const item of view.chart) {
    items.push({...item, kind:item.node_id ? "folder" : "other",
      depth:item.depth + (separate ? 2 : 1), total:separate ? scanned : total});
  }
  if (separate && used) items.push({kind:"used", name:"Used", depth:1, offset:0n, size:used, total});
  if (drive && used > scanned) items.push({kind:"gap", name:"Not scanned", depth:1,
    offset:scanned, size:used - scanned, total});
  if (drive && total > used) items.push({kind:"free", name:"Free space", depth:1,
    offset:used, size:total - used, total});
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
  const size = formatByteCount(item.size);
  const usage = item.used == null ? "" : formatByteCount(item.used) + " / ";
  body.append(name, element("span", "", (usage + size).replaceAll(".00 ", " ")));
  label.append(body);
  const percent = share < 0.1 ? "<0.1" : share >= 99.95 && BigInt(item.size) !== item.total ? ">99.9" : Number(share.toFixed(1));
  const info = usage + size + (item.depth ? " · " + percent + "%" : "") + (item.unread ? " · Partial" : "");
  const title = svg("title");
  const bytes = item.size + (BigInt(item.size) === 1n ? " byte" : " bytes");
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
  const gap = element("div", "nami-icicle__gap", "Not scanned · Size unknown");
  card.append(heading, detail, plot, gap);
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
    if (view.size === null) return;
    const items = layout(view, path);
    const levels = Math.max(...items.map(item => item.depth)) + 1;
    blocks = items.map(item => block(item, levels));
    gap.hidden = !view.unread || items.some(item => item.kind === "gap");
    hint = view.used !== null && BigInt(view.size) > BigInt(view.used)
      ? "Drive usage and file sizes use separate scales."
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
