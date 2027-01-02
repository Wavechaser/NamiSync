// BEGIN GENERATED ICON REGISTRY
const GLYPH_CLASSES = Object.freeze({
  "add": "nami-icon--add",
  "add-circle": "nami-icon--add-circle",
  "add-square-multiple": "nami-icon--add-square-multiple",
  "apps": "nami-icon--apps",
  "approvals-app": "nami-icon--approvals-app",
  "archive-arrow-back": "nami-icon--archive-arrow-back",
  "archive-arrow-back-filled": "nami-icon--archive-arrow-back-filled",
  "archive-clock": "nami-icon--archive-clock",
  "arrow-clockwise": "nami-icon--arrow-clockwise",
  "arrow-collapse-all": "nami-icon--arrow-collapse-all",
  "arrow-expand-all": "nami-icon--arrow-expand-all",
  "arrow-left": "nami-icon--arrow-left",
  "arrow-next": "nami-icon--arrow-next",
  "arrow-previous": "nami-icon--arrow-previous",
  "arrow-reset": "nami-icon--arrow-reset",
  "arrow-right": "nami-icon--arrow-right",
  "arrow-sync": "nami-icon--arrow-sync",
  "arrow-sync-checkmark": "nami-icon--arrow-sync-checkmark",
  "arrow-sync-checkmark-filled": "nami-icon--arrow-sync-checkmark-filled",
  "calendar": "nami-icon--calendar",
  "checkmark": "nami-icon--checkmark",
  "checkmark-circle": "nami-icon--checkmark-circle",
  "chevron-down": "nami-icon--chevron-down",
  "chevron-down-filled": "nami-icon--chevron-down-filled",
  "chevron-left": "nami-icon--chevron-left",
  "chevron-right": "nami-icon--chevron-right",
  "chevron-up": "nami-icon--chevron-up",
  "clipboard-paste": "nami-icon--clipboard-paste",
  "cloud": "nami-icon--cloud",
  "copy": "nami-icon--copy",
  "data-histogram": "nami-icon--data-histogram",
  "database-arrow-up": "nami-icon--database-arrow-up",
  "database-checkmark": "nami-icon--database-checkmark",
  "database-settings": "nami-icon--database-settings",
  "document-add": "nami-icon--document-add",
  "document-add-filled": "nami-icon--document-add-filled",
  "delete": "nami-icon--delete",
  "delete-filled": "nami-icon--delete-filled",
  "dismiss": "nami-icon--dismiss",
  "dismiss-circle": "nami-icon--dismiss-circle",
  "edit": "nami-icon--edit",
  "edit-filled": "nami-icon--edit-filled",
  "error-circle": "nami-icon--error-circle",
  "eye": "nami-icon--eye",
  "filter": "nami-icon--filter",
  "filter-filled": "nami-icon--filter-filled",
  "folder": "nami-icon--folder",
  "folder-holder": "nami-icon--folder-holder",
  "folder-open": "nami-icon--folder-open",
  "hard-drive": "nami-icon--hard-drive",
  "history": "nami-icon--history",
  "info": "nami-icon--info",
  "location": "nami-icon--location",
  "location-arrow": "nami-icon--location-arrow",
  "location-arrow-filled": "nami-icon--location-arrow-filled",
  "location-ripple": "nami-icon--location-ripple",
  "map-drive": "nami-icon--map-drive",
  "more-horizontal": "nami-icon--more-horizontal",
  "more-vertical": "nami-icon--more-vertical",
  "navigation": "nami-icon--navigation",
  "navigation-location-target": "nami-icon--navigation-location-target",
  "pause": "nami-icon--pause",
  "pause-circle": "nami-icon--pause-circle",
  "pin": "nami-icon--pin",
  "pin-off": "nami-icon--pin-off",
  "play": "nami-icon--play",
  "play-circle": "nami-icon--play-circle",
  "play-filled": "nami-icon--play-filled",
  "prohibited": "nami-icon--prohibited",
  "question-circle": "nami-icon--question-circle",
  "re-order-dots-vertical": "nami-icon--re-order-dots-vertical",
  "record-stop": "nami-icon--record-stop",
  "rename": "nami-icon--rename",
  "replay": "nami-icon--replay",
  "save": "nami-icon--save",
  "scan-dash": "nami-icon--scan-dash",
  "search": "nami-icon--search",
  "settings": "nami-icon--settings",
  "shifts-activity": "nami-icon--shifts-activity",
  "stop": "nami-icon--stop",
  "stop-filled": "nami-icon--stop-filled",
  "subtract": "nami-icon--subtract",
  "subtract-circle": "nami-icon--subtract-circle",
  "timeline": "nami-icon--timeline",
  "usb-stick": "nami-icon--usb-stick",
  "warning": "nami-icon--warning",
});
// END GENERATED ICON REGISTRY

const SIZE_CLASSES = Object.freeze({
  sm: "nami-icon--sm",
  md: "nami-icon--md",
  lg: "nami-icon--lg",
});

export const ICON_NAMES = Object.freeze(Object.keys(GLYPH_CLASSES));
export const ICON_SIZES = Object.freeze(Object.keys(SIZE_CLASSES));

export function createIcon(document, glyph, size = "md") {
  if (
    typeof glyph !== "string" ||
    !Object.prototype.hasOwnProperty.call(GLYPH_CLASSES, glyph) ||
    typeof size !== "string" ||
    !Object.prototype.hasOwnProperty.call(SIZE_CLASSES, size)
  ) {
    throw new TypeError("icon glyph and size must be registered");
  }
  if (document === null || typeof document?.createElement !== "function") {
    throw new TypeError("icon document must create elements");
  }

  const icon = document.createElement("span");
  icon.classList.add("nami-icon", GLYPH_CLASSES[glyph], SIZE_CLASSES[size]);
  icon.ariaHidden = "true";
  return icon;
}
