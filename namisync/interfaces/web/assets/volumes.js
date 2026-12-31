import { createTree } from "./data_table.js";
import { formatByteCount } from "./format.js";
import { createIcon } from "./icons.js";
import { element, button, iconButton } from "./page_parts.js";
import { paintProgress, renderFilesystemText, renderText } from "./render.js";
import { slot } from "./read_token.js";
import { reconcilePathMenu } from "./row_menu.js";
import { installCombobox } from "./theme.js";

const SORTS = [
  ["letter", "Drive letter · A to Z"], ["letter-desc", "Drive letter · Z to A"],
  ["label", "Volume name · A to Z"], ["label-desc", "Volume name · Z to A"],
  ["free-desc", "Free space · Most first"], ["free", "Free space · Least first"],
  ["percent-desc", "Free % · Highest first"], ["percent", "Free % · Lowest first"],
];
const STATUS = { reading: "Reading…", late: "Not responding", "no-disc": "No disc", "not-ready": "Not ready" };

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
  renderFilesystemText(name, drive.letter + ":" + (drive.label ? "  " + drive.label : ""));
  name.title = name.ariaLabel = "Scan " + name.textContent;
  const icon = element("div", "nami-volumes__icon");
  const glyph = drive.medium === "network" ? "map-drive"
    : drive.medium === "removable" || drive.connection === "USB" ? "usb-stick" : "hard-drive";
  icon.append(createIcon(document, glyph, "lg"));
  const details = element("div", "nami-volumes__details");
  const description = element("span");
  const facts = [drive.medium, drive.connection, drive.filesystem].filter(Boolean);
  renderFilesystemText(description, facts.join(" · ") || (drive.state === "ready" ? "Unknown" : ""));
  description.title = description.textContent;
  const space = element("span", "nami-volumes__space");
  const reading = drive.state === "reading";
  const known = drive.free != null;
  const text = known ? `${formatByteCount(drive.free)} free of ${formatByteCount(drive.total)}` : STATUS[drive.state] ?? "Unknown";
  renderText(space, text);
  details.append(description, space);
  const track = element("div", "nami-volumes__track");
  row.append(icon, details, track);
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
      space.title = bar.ariaValueText;
      if (BigInt(drive.free) * 10n <= BigInt(drive.total)) bar.classList.add("nami-volumes__full");
    } else bar.ariaHidden = "true";
    paintProgress(bar, { value, indeterminate: reading });
    track.append(bar);
  }
}

function compare(left, right, sort) {
  const [key, descending] = sort.split("-");
  const space = key === "free" || key === "percent";
  const a = space ? left.free : left[key], b = space ? right.free : right[key];
  if (a == null || b == null) return Number(a == null) - Number(b == null);
  // Cross-multiply the ratios so rounded labels never decide the order.
  const order = !space ? a.localeCompare(b) : key === "free" ? Number(BigInt(a) - BigInt(b))
    : Number(BigInt(a) * BigInt(right.total) - BigInt(b) * BigInt(left.total));
  return descending ? -order : order;
}

export function createVolumeCards(readVolumes, scan) {
  const viewport = element("div", "nami-volumes");
  viewport.setAttribute("role", "table");
  viewport.ariaLabel = "Volumes";
  const body = element("div");
  viewport.append(body);
  const control = element("div", "nami-combobox");
  const trigger = button("", "nami-combobox__trigger");
  const popup = element("div", "nami-combobox__popup");
  popup.id = "volume-sort-options";
  popup.setAttribute("role", "listbox");
  trigger.ariaLabel = popup.ariaLabel = "Sort drives";
  trigger.setAttribute("role", "combobox");
  trigger.setAttribute("aria-controls", popup.id);
  trigger.ariaHasPopup = "listbox";
  trigger.append(element("span"));
  for (const [value, label] of SORTS) {
    const option = element("div", "nami-combobox__option");
    option.id = `volume-sort-${value}`;
    option.setAttribute("role", "option");
    option.dataset.value = value;
    option.append(element("span", "nami-combobox__selection"), element("span", "", label));
    popup.append(option);
  }
  control.append(trigger, popup);
  const sort = installCombobox(control, popup, Object.fromEntries(SORTS));
  sort.addEventListener("change", paint);
  const refresh = iconButton("arrow-clockwise", "Refresh volumes");
  const status = element("span", "nami-field__hint");
  status.setAttribute("role", "status");
  const hints = element("div", "nami-setup__primary-options");
  hints.append(element("span", "nami-field__hint", "Select a drive to scan it."), status);
  const tools = element("div", "nami-volumes__tools");
  tools.append(control, hints, refresh);
  let editable = false;
  const rows = createTree(body, { mode: "row-action", rowKey: drive => drive.letter,
    decorateRow: (row, drive, kept) => decorateRow(row, drive, kept, scan, editable) }, 76);
  let volumes = [];
  function paint() {
    rows.setRows([...volumes].sort((a, b) => compare(a, b, sort.value)));
    // The same letter can acquire a new shell identity during a poll.
    reconcilePathMenu();
  }

  const query = slot("volume-read");
  let timer = null;
  let owner = null;
  function suspend() {
    owner = null;
    sort.disabled = true;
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
      sort.disabled = false;
      volumes = [];
      paint();
      reload();
    },
  };
}
