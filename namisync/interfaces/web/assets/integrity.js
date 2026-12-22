import { renderFileProgress } from "./file_row.js";
import { createIcon } from "./icons.js";
import { renderText } from "./render.js";

function createCell(ownerDocument, className) {
  const cell = ownerDocument.createElement("div");
  cell.className = `nami-file-row__cell ${className}`;
  cell.setAttribute("role", "cell");
  return cell;
}

export function createIntegrityCell(
  ownerDocument,
  className,
  column,
  integrity,
  lifecycle,
  text,
  progressPercent,
  cell = createCell(ownerDocument, className),
  progressKey,
) {
  cell.dataset.fileColumn = column;
  delete cell.dataset.integrity;
  delete cell.dataset.lifecycle;
  if (lifecycle === "verifying") {
    renderFileProgress(cell, text, progressPercent, lifecycle, progressKey);
    return cell;
  }
  if (lifecycle !== undefined) {
    cell.dataset.lifecycle = lifecycle;
  } else {
    cell.dataset.integrity = integrity;
  }
  const label = ownerDocument.createElement("span");
  label.className = "nami-file-state-label";
  renderText(label, text);
  cell.replaceChildren(label);
  return cell;
}

// Marks an item whose content may be fetched from a cloud provider on access.
export function createAvailabilityGlyph(ownerDocument) {
  const glyph = ownerDocument.createElement("span");
  glyph.className = "nami-file-row__availability";
  glyph.setAttribute("role", "img");
  glyph.ariaLabel = "Not fully available locally. Access may retrieve content through your provider.";
  glyph.title = glyph.ariaLabel;
  glyph.append(createIcon(ownerDocument, "cloud", "sm"));
  return glyph;
}
