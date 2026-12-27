import { createTableHeader, createTree } from "./data_table.js";
import { element, pageTable, button } from "./page_parts.js";
import { paintProgress, renderFilesystemText, renderText } from "./render.js";
import { slot } from "./read_token.js";
import { reconcilePathMenu } from "./row_menu.js";

const COLUMNS = [
  ["path", "Volume", 5], ["free", "Space", 11], ["medium", "Type", 5],
  ["connection", "Connection", 6], ["filesystem", "Filesystem", 6],
];
const STATUS = { reading: "Reading…", late: "Not responding", "no-disc": "No disc", "not-ready": "Not ready" };

// Drive capacities use decimal units.
function capacity(bytes) {
  const units = ["B", "KB", "MB", "GB", "TB", "PB", "EB"];
  let index = 0;
  let value = Number(bytes);
  while (value >= 1000) { value /= 1000; index += 1; }
  return `${Number(value.toPrecision(3))} ${units[index]}`;
}

function decorateRow(row, drive, kept, scan, editable) {
  const name = kept ? row.children[0].children[0] : button("", "nami-button nami-button--clear");
  name.disabled = !editable || drive.state === "no-disc" || drive.state === "not-ready";
  if (!kept) {
    name.dataset.rowAction = "";
    const cell = element("div");
    cell.append(name);
    row.append(cell);
    name.addEventListener("click", () => scan(drive.letter + ":\\"));
  }
  // Each drive read publishes one result. Other drives can keep polling.
  if (kept && row.dataset.shellId === drive.shell_id && row.dataset.state === drive.state) return;
  row.dataset.shellId = drive.shell_id;
  row.dataset.state = drive.state;
  // Keep the first cell attached during polling so its button keeps keyboard focus.
  while (row.children.length > 1) row.children[1].remove();
  renderFilesystemText(name, `${drive.letter}:  ${drive.label ?? "Unknown"}`);
  name.title = name.ariaLabel = "Scan " + name.textContent;
  const space = element("div", "nami-volumes__space");
  const reading = drive.state === "reading";
  const known = drive.free != null;
  const text = known ? `${capacity(drive.free)} free of ${capacity(drive.total)}` : STATUS[drive.state] ?? "Unknown";
  space.append(element("span", "", text));
  space.title = text;
  if (reading || known) {
    const value = known ? 100 * (1 - Number(drive.free) / Number(drive.total)) : 0;
    const bar = element("span", "nami-progress nami-progress--inline");
    bar.append(element("span", "nami-progress__bar"));
    if (known) {
      bar.setAttribute("role", "meter");
      bar.ariaLabel = `Used space on ${drive.letter}:`;
      bar.ariaValueMin = "0";
      bar.ariaValueMax = "100";
      bar.ariaValueNow = String(Math.round(value));
      bar.ariaValueText = `${Math.round(value)}% used, ${text}`;
      if (value >= 90) bar.classList.add("nami-volumes__full");
    } else bar.ariaHidden = "true";
    paintProgress(bar, { value, indeterminate: reading });
    space.append(bar);
  }
  row.append(space);
  for (const field of ["medium", "connection", "filesystem"]) {
    const cell = element("div");
    renderFilesystemText(cell, drive[field] ?? "Unknown");
    cell.title = cell.textContent;
    row.append(cell);
  }
}

function compare(left, right, { sortColumn, sortDirection }) {
  const value = row => sortColumn === "path" ? row.letter
    : sortColumn === "free" && row.free != null ? BigInt(row.free) : row[sortColumn];
  const a = value(left), b = value(right);
  if (a == null || b == null) return Number(a == null) - Number(b == null);
  const order = typeof a === "string" ? a.localeCompare(b) : a < b ? -1 : a > b ? 1 : 0;
  return sortDirection === "ascending" ? order : -order;
}

export function createVolumeTable(readVolumes, scan) {
  const { table, body, headerRow, viewport } = pageTable("Volumes", [], "nami-volumes");
  const refresh = button("Refresh", "nami-button nami-button--clear", "arrow-clockwise");
  refresh.ariaLabel = "Refresh volumes";
  const status = element("span", "nami-field__hint");
  status.setAttribute("role", "status");
  const tools = element("div", "nami-setup__primary-options");
  tools.append(refresh, element("span", "nami-field__hint", "Select a drive to scan it."), status);
  let editable = false;
  const rows = createTree(body, { mode: "row-action", rowKey: drive => drive.letter,
    decorateRow: (row, drive, kept) => decorateRow(row, drive, kept, scan, editable) }, 36);
  let sort = { sortColumn: "path", sortDirection: "ascending" };
  let volumes = [];
  const header = createTableHeader(headerRow, table,
    COLUMNS.map(([name, label, minimum]) => ({ name, label, minimum, sort: name, flexible: name === "filesystem" })),
    (next) => { sort = next; paint(); });
  for (const cell of headerRow.children) cell.setAttribute("role", "columnheader");
  function paint() {
    header.render({ ...sort, disabled: false });
    rows.setRows([...volumes].sort((a, b) => compare(a, b, sort)));
    // The same letter can acquire a new shell identity during a poll.
    reconcilePathMenu();
  }

  const query = slot("volume-read");
  let timer = null;
  let owner = null;
  function suspend() {
    owner = null;
    query.renew();
    clearTimeout(timer);
  }
  async function read(token, start) {
    let result;
    try {
      result = await readVolumes(start);
    } catch {
      if (token === query.token) {
        volumes = [];
        paint();
        renderText(status, "Couldn’t read volumes. Select Refresh to try again.");
      }
      return;
    }
    if (token !== query.token) return;
    volumes = result;
    paint();
    renderText(status, volumes.length ? "" : "No volumes found.");
    const reading = volumes.some(row => row.state === "reading");
    if (reading || volumes.some(row => row.state === "late")) {
      timer = setTimeout(() => read(token, false), reading ? 150 : 1000);
    }
  }
  function reload() {
    clearTimeout(timer);
    renderText(status, "Reading volumes…");
    void read(query.renew(), true);
  }
  refresh.addEventListener("click", reload);
  return {
    tools, viewport, suspend,
    show(model, enabled) {
      if (owner === model && editable === enabled) return;
      editable = enabled;
      if (owner === model) return paint();
      owner = model;
      volumes = [];
      paint();
      header.refresh();
      reload();
    },
  };
}
