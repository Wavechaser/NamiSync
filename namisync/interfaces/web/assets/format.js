export function historyTime(run) {
  const time = formatLocalDateTime(run.started_at ?? run.created_at);
  const label = run.started_at === null ? "Created" : "Started";
  return { time, description: `${label} ${time}` };
}

export function formatLocalDateTime(value, seconds = false) {
  if (typeof value !== "string" && typeof value !== "number") return null;
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return null;
  const pad = (part) => String(part).padStart(2, "0");
  return `${String(date.getFullYear()).padStart(4, "0")}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}${seconds ? `:${pad(date.getSeconds())}` : ""}`;
}

const BYTE_UNITS = Object.freeze(["B", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB"]);

function byteCountInteger(value) {
  if (typeof value === "bigint") {
    if (value < 0n) throw new RangeError("byte count must be non-negative");
    return value;
  }
  if (typeof value === "number") {
    if (!Number.isSafeInteger(value) || value < 0) {
      throw new RangeError("byte count must be a non-negative safe integer");
    }
    return BigInt(value);
  }
  if (typeof value !== "string" || !/^\d+$/.test(value)) {
    throw new TypeError("byte count must be a decimal integer");
  }
  return BigInt(value);
}

export function formatByteCount(value) {
  const bytes = byteCountInteger(value);
  let unitIndex = 0;
  let unit = 1n;
  while (unitIndex < BYTE_UNITS.length - 1 && bytes >= unit * 1024n) {
    unit *= 1024n;
    unitIndex += 1;
  }
  if (unitIndex === 0) return `${bytes} B`;

  while (true) {
    const scale = 100n;
    const rounded = (bytes * scale + unit / 2n) / unit;
    const integer = rounded / scale;

    if (rounded >= 1024n * scale && unitIndex < BYTE_UNITS.length - 1) {
      unit *= 1024n;
      unitIndex += 1;
      continue;
    }

    const fraction = `.${(rounded % scale).toString().padStart(2, "0")}`;
    return `${integer}${fraction} ${BYTE_UNITS[unitIndex]}`;
  }
}
