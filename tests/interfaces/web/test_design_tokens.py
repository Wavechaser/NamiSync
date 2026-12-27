"""Ordinary SH-G-11 foundation evidence for shipped design tokens."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from _frontend_test_support import ICON_FILES, ICON_MASK_FILES
from namisync.interfaces.web.appearance import SystemAppearance


ASSET_ROOT = (
    Path(__file__).parents[3]
    / "namisync"
    / "interfaces"
    / "web"
    / "assets"
)
TOKENS = ASSET_ROOT / "tokens.css"
COMPONENTS = ASSET_ROOT / "components.css"
APP_LAYOUT = ASSET_ROOT / "app.css"
SETUP = ASSET_ROOT / "setup.js"
FLUENT_FIXTURE = Path(__file__).parents[2] / "assets" / "fluent_tokens"

AUTHORED_PALETTE = {
    "--palette-red-main": "#EE6666",
    "--palette-red-dark": "#551111",
    "--palette-red-light": "#FFAACC",
    "--palette-green-main": "#33DD99",
    "--palette-green-dark": "#004422",
    "--palette-green-light": "#99EEDD",
    "--palette-blue-main": "#33AAEE",
    "--palette-blue-dark": "#002255",
    "--palette-blue-light": "#99CCFF",
    "--palette-yellow-main": "#FFAA22",
    "--palette-yellow-dark": "#553300",
    "--palette-yellow-light": "#FFDD44",
    "--palette-purple-main": "#8844CC",
    "--palette-purple-dark": "#331155",
    "--palette-purple-light": "#BB88EE",
}
AUTHORED_FILTER_INTERACTION_VALUES = {
    "light": {
        "blueHover": "#33AAEEE6",
        "bluePressed": "#33AAEECC",
        "yellowHover": "#FFAA22E6",
        "yellowPressed": "#FFAA22CC",
        "purpleHover": "#8844CCE6",
        "purplePressed": "#8844CCCC",
        "redHover": "#EE6666E6",
        "redPressed": "#EE6666CC",
        "neutralHover": "#424242E6",
        "neutralPressed": "#424242CC",
    },
    "dark": {
        "neutralHover": "#D6D6D6E6",
        "neutralPressed": "#D6D6D6CC",
    },
}
AUTHORED_MOVE_INTERACTION_VALUES = {
    "light": ("#BB88EEE6", "#BB88EECC"),
    "dark": ("#331155E6", "#331155CC"),
}
FLUENT_SOURCE = {
    "package": "@fluentui/tokens@1.0.0-alpha.24",
    "commit": "32b42a5bf79c1836047dfc7fae07b1320731bce4",
    "files": {
        "package.json": "6f2af81d6cadd474dc8e4a30cd512ccf5f0aa3e6221985ea6b28ce0e866c9991",
        "lightColor.ts": "0882854a85d8433e530bb5e40adff342e321361c64cd295255127c06fea55a48",
        "darkColor.ts": "ed15b83e605999aa196ba04ac9d03557cf943a3ba7ce3a3979650992505c2bea",
        "borderRadius.ts": "156bf14d20515100a28356daa7c07c9766a1108a0e4efef86ae171ee8c505f34",
        "curves.ts": "e1681eb819b86380e9ef6d52b9821b5fce2382d8d0070a33eef6429c4e0e2a6c",
        "durations.ts": "34ef2eb5444fa422632f5ec1c2033f947d953f96c569e23e0ad8f78a6921f6bf",
        "fonts.ts": "ba5c662e2ec0e216f98ca28433ab439ecb4036d30d2311aa3f7d9c362ddcb2e9",
        "spacings.ts": "63a64eba054236a88c80293f3128f89e988f22da90e7b4637a53ad92a89f9c2d",
        "shadows.ts": "0f76754193af8f255401fe69f0288dd96767f4e35e7663bd0f84bf8af879d61a",
    },
}
FLUENT_LIGHT_VALUES = {
    "colorNeutralBackground1": "#ffffff",
    "colorNeutralBackground1Hover": "#f5f5f5",
    "colorNeutralBackground1Pressed": "#e0e0e0",
    "colorNeutralBackground1Selected": "#ebebeb",
    "colorNeutralBackground2": "#fafafa",
    "colorSubtleBackground": "transparent",
    "colorSubtleBackgroundLightAlphaHover": "rgba(255,255,255,0.7)",
    "colorSubtleBackgroundLightAlphaPressed": "rgba(255,255,255,0.5)",
    "colorNeutralForeground1": "#242424",
    "colorNeutralForeground2": "#424242",
    "colorNeutralForegroundDisabled": "#bdbdbd",
    "colorNeutralStrokeAccessible": "#616161",
    "colorNeutralStrokeAccessibleHover": "#575757",
    "colorNeutralStrokeAccessiblePressed": "#4d4d4d",
    "colorNeutralStroke2": "#e0e0e0",
    "colorNeutralBackgroundDisabled": "#f0f0f0",
    "colorBackgroundOverlay": "rgba(0,0,0,0.4)",
    "colorNeutralShadowAmbient": "rgba(0,0,0,0.12)",
    "colorNeutralShadowKey": "rgba(0,0,0,0.14)",
    "colorStrokeFocus1": "#ffffff",
    "colorStrokeFocus2": "#000000",
}
FLUENT_DARK_VALUES = {
    "colorNeutralBackground1": "#292929",
    "colorNeutralBackground1Hover": "#3d3d3d",
    "colorNeutralBackground1Pressed": "#1f1f1f",
    "colorNeutralBackground1Selected": "#383838",
    "colorNeutralBackground2": "#1f1f1f",
    "colorSubtleBackground": "transparent",
    "colorSubtleBackgroundLightAlphaHover": "rgba(36,36,36,0.8)",
    "colorSubtleBackgroundLightAlphaPressed": "rgba(36,36,36,0.5)",
    "colorNeutralForeground1": "#ffffff",
    "colorNeutralForeground2": "#d6d6d6",
    "colorNeutralForegroundDisabled": "#5c5c5c",
    "colorNeutralStrokeAccessible": "#adadad",
    "colorNeutralStrokeAccessibleHover": "#bdbdbd",
    "colorNeutralStrokeAccessiblePressed": "#b3b3b3",
    "colorNeutralStrokeSubtle": "#0a0a0a",
    "colorNeutralBackgroundDisabled": "#141414",
    "colorBackgroundOverlay": "rgba(0,0,0,0.5)",
    "colorNeutralShadowAmbient": "rgba(0,0,0,0.24)",
    "colorNeutralShadowKey": "rgba(0,0,0,0.28)",
    "colorStrokeFocus1": "#000000",
    "colorStrokeFocus2": "#ffffff",
}
FLUENT_LIGHT_ALIASES = {
    "--color-neutral-canvas": "colorNeutralBackground1Hover",
    "--color-neutral-surface": "colorNeutralBackground1",
    "--color-neutral-surface-subtle": "colorNeutralBackground2",
    "--color-neutral-surface-hover": "colorNeutralBackground1Hover",
    "--color-neutral-surface-pressed": "colorNeutralBackground1Pressed",
    "--color-neutral-surface-selected": "colorNeutralBackground1Selected",
    "--color-neutral-subtle-background": "colorSubtleBackground",
    "--color-neutral-subtle-hover": "colorSubtleBackgroundLightAlphaHover",
    "--color-neutral-subtle-pressed": "colorSubtleBackgroundLightAlphaPressed",
    "--color-neutral-foreground": "colorNeutralForeground1",
    "--color-neutral-foreground-secondary": "colorNeutralForeground2",
    "--color-neutral-foreground-disabled": "colorNeutralForegroundDisabled",
    "--color-neutral-border": "colorNeutralStrokeAccessible",
    "--color-neutral-border-hover": "colorNeutralStrokeAccessibleHover",
    "--color-neutral-border-pressed": "colorNeutralStrokeAccessiblePressed",
    "--color-neutral-border-subtle": "colorNeutralStroke2",
    "--color-neutral-disabled-background": "colorNeutralBackgroundDisabled",
    "--color-backdrop": "colorBackgroundOverlay",
    "--color-shadow-ambient": "colorNeutralShadowAmbient",
    "--color-shadow-key": "colorNeutralShadowKey",
    "--color-focus-inner": "colorStrokeFocus1",
    "--color-focus-ring": "colorStrokeFocus2",
}
FLUENT_DARK_ALIASES = {
    **{
        local: upstream
        for local, upstream in FLUENT_LIGHT_ALIASES.items()
        if local != "--color-neutral-disabled-background"
    },
    "--color-neutral-canvas": "colorNeutralBackground2",
    "--color-neutral-border-subtle": "colorNeutralStrokeSubtle",
}
FLUENT_SCALE_VALUES = {
    "fontSizeBase200": "12px",
    "fontSizeBase300": "14px",
    "fontSizeBase400": "16px",
    "fontSizeBase500": "20px",
    "fontSizeHero700": "28px",
    "lineHeightBase200": "16px",
    "lineHeightBase300": "20px",
    "lineHeightBase400": "22px",
    "lineHeightBase500": "28px",
    "lineHeightHero700": "36px",
    "fontWeightRegular": "400",
    "fontWeightMedium": "500",
    "fontWeightSemibold": "600",
    "spacingHorizontalNone": "0",
    "spacingHorizontalXXS": "2px",
    "spacingHorizontalXS": "4px",
    "spacingHorizontalS": "8px",
    "spacingHorizontalM": "12px",
    "spacingHorizontalL": "16px",
    "spacingHorizontalXXL": "24px",
    "spacingHorizontalXXXL": "32px",
    "borderRadiusNone": "0",
    "borderRadiusMedium": "4px",
    "borderRadiusXLarge": "8px",
    "borderRadius2XLarge": "12px",
    "borderRadiusCircular": "10000px",
    "durationFaster": "100ms",
    "durationNormal": "200ms",
    "durationSlow": "300ms",
    "curveEasyEase": "cubic-bezier(0.33,0,0.67,1)",
    "curveAccelerateMax": "cubic-bezier(0.9,0.1,1,0.2)",
    "curveDecelerateMax": "cubic-bezier(0.1,0.9,0.2,1)",
}
FLUENT_SCALE_ALIASES = {
    "--font-size-caption": "fontSizeBase200",
    "--font-size-body": "fontSizeBase300",
    "--font-size-body-large": "fontSizeBase400",
    "--font-size-title": "fontSizeBase500",
    "--font-size-heading": "fontSizeHero700",
    "--line-height-caption": "lineHeightBase200",
    "--line-height-body": "lineHeightBase300",
    "--line-height-body-large": "lineHeightBase400",
    "--line-height-title": "lineHeightBase500",
    "--line-height-heading": "lineHeightHero700",
    "--font-weight-regular": "fontWeightRegular",
    "--font-weight-medium": "fontWeightMedium",
    "--font-weight-semibold": "fontWeightSemibold",
    "--space-0": "spacingHorizontalNone",
    "--space-1": "spacingHorizontalXXS",
    "--space-2": "spacingHorizontalXS",
    "--space-3": "spacingHorizontalS",
    "--space-4": "spacingHorizontalM",
    "--space-5": "spacingHorizontalL",
    "--space-6": "spacingHorizontalXXL",
    "--space-7": "spacingHorizontalXXXL",
    "--radius-none": "borderRadiusNone",
    "--radius-small": "borderRadiusMedium",
    "--radius-medium": "borderRadiusXLarge",
    "--radius-large": "borderRadius2XLarge",
    "--radius-circular": "borderRadiusCircular",
    "--motion-duration-fast": "durationFaster",
    "--motion-duration-normal": "durationNormal",
    "--motion-duration-slow": "durationSlow",
    "--motion-easing-standard": "curveEasyEase",
    "--motion-easing-accelerate": "curveAccelerateMax",
    "--motion-easing-decelerate": "curveDecelerateMax",
}
FLUENT_SHADOW_VALUES = {
    "shadow2": (
        "0 0 2px var(--color-shadow-ambient), "
        "0 1px 2px var(--color-shadow-key)"
    ),
    "shadow4": (
        "0 0 2px var(--color-shadow-ambient), "
        "0 2px 4px var(--color-shadow-key)"
    ),
    "shadow8": (
        "0 0 2px var(--color-shadow-ambient), "
        "0 4px 8px var(--color-shadow-key)"
    ),
    "shadow16": (
        "0 0 2px var(--color-shadow-ambient), "
        "0 8px 16px var(--color-shadow-key)"
    ),
}
FLUENT_SHADOW_ALIASES = {
    "--elevation-2": "shadow2",
    "--elevation-4": "shadow4",
    "--elevation-8": "shadow8",
    "--elevation-16": "shadow16",
}
WINDOWS_ACCENT_FALLBACK = {
    "light": {
        "--color-accent-fill": "#0067C0",
        "--color-accent-text-fill": "#003E92",
        "--color-accent-fill-hover": "#0067C0E6",
        "--color-accent-fill-pressed": "#0067C0CC",
        "--color-accent-fill-foreground": "#FFFFFF",
        "--storage-depth-1": "#001A68",
        "--storage-depth-1-ink": "#FFFFFF",
        "--storage-depth-2": "#0067C0",
        "--storage-depth-2-ink": "#FFFFFF",
        "--storage-depth-3": "#0091F8",
        "--storage-depth-3-ink": "#000000",
        "--storage-depth-4": "#99EBFF",
        "--storage-depth-4-ink": "#000000",
    },
    "dark": {
        "--color-accent-fill": "#4CC2FF",
        "--color-accent-text-fill": "#99EBFF",
        "--color-accent-fill-hover": "#4CC2FFE6",
        "--color-accent-fill-pressed": "#4CC2FFCC",
        "--color-accent-fill-foreground": "#000000",
        "--storage-depth-1": "#99EBFF",
        "--storage-depth-1-ink": "#000000",
        "--storage-depth-2": "#0091F8",
        "--storage-depth-2-ink": "#000000",
        "--storage-depth-3": "#0067C0",
        "--storage-depth-3-ink": "#FFFFFF",
        "--storage-depth-4": "#001A68",
        "--storage-depth-4-ink": "#FFFFFF",
    },
}
AUTHORED_CONTROL_VALUES = {
    "light": {
        "--color-button-fill": "#FFFFFFB3",
        "--color-button-fill-hover": "#F9F9F980",
        "--color-button-fill-pressed": "#F9F9F94D",
        "--color-button-fill-disabled": "#F9F9F94D",
        "--color-text-control-fill": "#FFFFFFB3",
        "--color-text-control-fill-hover": "#F9F9F980",
        "--color-text-control-fill-pressed": "#F9F9F94D",
        "--color-text-control-fill-focused": "#FFFFFF",
        "--color-text-control-fill-disabled": "#F9F9F94D",
        "--color-checkbox-fill-off": "#00000006",
        "--color-checkbox-fill-off-hover": "#0000000F",
        "--color-checkbox-fill-off-pressed": "#00000018",
        "--color-checkbox-fill-off-disabled": "transparent",
        "--color-toggle-fill-off": "#00000006",
        "--color-toggle-fill-off-hover": "#0000000F",
        "--color-toggle-fill-off-pressed": "#00000018",
        "--color-control-border": "#e5e5e5",
        "--color-button-edge-start": "#0000000F",
        "--color-button-edge-end": "#00000029",
        "--color-button-edge-flat": "#0000000F",
        "--color-accent-button-edge-start": "#FFFFFF14",
        "--color-accent-button-edge-end": "#00000066",
        "--color-accent-button-edge-flat": "var(--color-semantic-transparent)",
        "--color-control-strong-stroke": "#00000072",
        "--color-checkbox-stroke-disabled": "#00000037",
        "--color-toggle-thumb-off": "#0000009E",
        "--color-toggle-fill-disabled-off": "var(--color-semantic-transparent)",
        "--color-toggle-fill-disabled-on": "#00000037",
        "--color-toggle-thumb-disabled-off": "#0000005C",
        "--color-toggle-thumb-disabled-on": "#FFFFFF",
        "--color-textbox-border": "rgba(0,0,0,0.06)",
        "--color-textbox-disabled-border": "#0000000F",
        "--color-textbox-underline": "rgba(0,0,0,0.45)",
    },
    "dark": {
        "--color-button-fill": "#FFFFFF0F",
        "--color-button-fill-hover": "#FFFFFF15",
        "--color-button-fill-pressed": "#FFFFFF08",
        "--color-button-fill-disabled": "#FFFFFF0B",
        "--color-text-control-fill": "#FFFFFF0F",
        "--color-text-control-fill-hover": "#FFFFFF15",
        "--color-text-control-fill-pressed": "#FFFFFF08",
        "--color-text-control-fill-focused": "#1E1E1EB3",
        "--color-text-control-fill-disabled": "#FFFFFF0B",
        "--color-checkbox-fill-off": "#00000019",
        "--color-checkbox-fill-off-hover": "#FFFFFF0B",
        "--color-checkbox-fill-off-pressed": "#FFFFFF12",
        "--color-checkbox-fill-off-disabled": "transparent",
        "--color-toggle-fill-off": "#00000019",
        "--color-toggle-fill-off-hover": "#FFFFFF0B",
        "--color-toggle-fill-off-pressed": "#FFFFFF12",
        "--color-control-border": "#353535",
        "--color-button-edge-start": "#FFFFFF18",
        "--color-button-edge-end": "#FFFFFF12",
        "--color-button-edge-flat": "#FFFFFF12",
        "--color-accent-button-edge-start": "#FFFFFF14",
        "--color-accent-button-edge-end": "#00000023",
        "--color-accent-button-edge-flat": "var(--color-semantic-transparent)",
        "--color-control-strong-stroke": "#FFFFFF8B",
        "--color-checkbox-stroke-disabled": "#FFFFFF28",
        "--color-toggle-thumb-off": "#FFFFFFC5",
        "--color-toggle-fill-disabled-off": "var(--color-semantic-transparent)",
        "--color-toggle-fill-disabled-on": "#FFFFFF28",
        "--color-toggle-thumb-disabled-off": "#FFFFFF5D",
        "--color-toggle-thumb-disabled-on": "#FFFFFF87",
        "--color-textbox-border": "rgba(255,255,255,0.07)",
        "--color-textbox-disabled-border": "#FFFFFF12",
        "--color-textbox-underline": "rgba(255,255,255,0.55)",
    },
}
AUTHORED_SELECTION_VALUES = {
    "light": {
        "--color-selection-highlight": "rgba(0,0,0,0.04)",
        "--color-selection-highlight-pressed": "rgba(0,0,0,0.02)",
    },
    "dark": {
        "--color-selection-highlight": "rgba(255,255,255,0.08)",
        "--color-selection-highlight-pressed": "rgba(255,255,255,0.04)",
    },
}
AUTHORED_SCROLLBAR_VALUES = {
    "light": {"--color-scrollbar-thumb": "rgba(0,0,0,0.4)"},
    "dark": {"--color-scrollbar-thumb": "rgba(255,255,255,0.4)"},
}
AUTHORED_DISABLED_SURFACE_VALUES = {
    "dark": {"--color-neutral-disabled-background": "#2a2a2a"},
}
AUTHORED_CARD_VALUES = {
    "light": {
        "--color-card-background": "rgba(255,255,255,0.7)",
        "--color-card-background-secondary": "rgba(246,246,246,0.5)",
        "--color-card-background-tertiary": "#ffffff",
        "--color-card-border-solid": "#ebebeb",
        "--color-card-border": "rgba(0,0,0,0.06)",
    },
    "dark": {
        "--color-card-background": "rgba(255,255,255,0.05)",
        "--color-card-background-secondary": "rgba(255,255,255,0.03)",
        "--color-card-background-tertiary": "rgba(255,255,255,0.07)",
        "--color-card-border-solid": "#1c1c1c",
        "--color-card-border": "rgba(0,0,0,0.10)",
    },
}
AUTHORED_FLYOUT_VALUES = {
    "light": {
        "--color-flyout-background-solid": "#ffffff",
        "--color-flyout-border-solid": "#ebebeb",
        "--color-flyout-border": "rgba(0,0,0,0.06)",
        "--color-control-elevation-border-start": "#0000000F",
        "--color-control-elevation-border-end": "#00000029",
        "--color-control-elevation-border-flat": "#0000000F",
    },
    "dark": {
        "--color-flyout-background-solid": "#292929",
        "--color-flyout-border-solid": "#1c1c1c",
        "--color-flyout-border": "rgba(0,0,0,0.20)",
        "--color-control-elevation-border-start": "#FFFFFF18",
        "--color-control-elevation-border-end": "#FFFFFF12",
        "--color-control-elevation-border-flat": "#FFFFFF12",
    },
}
SEMANTIC_TOKENS = {
    "--color-main-fill-foreground",
    "--intent-additive-foreground",
    "--intent-relocating-foreground",
    "--intent-replacing-foreground",
    "--intent-removing-foreground",
    "--intent-neutral-foreground",
    "--intent-permanent-background",
    "--intent-permanent-foreground",
    "--intent-exception-background",
    "--intent-exception-foreground",
    "--lifecycle-neutral-foreground",
    "--lifecycle-active-foreground",
    "--lifecycle-completed-foreground",
    "--lifecycle-attention-foreground",
    "--lifecycle-canceled-background",
    "--lifecycle-canceled-foreground",
    "--lifecycle-attention-background",
    "--lifecycle-attention-fill-foreground",
    "--lifecycle-failure-background",
    "--lifecycle-failure-foreground",
    "--integrity-positive-foreground",
    "--integrity-neutral-foreground",
    "--integrity-attention-foreground",
    "--integrity-attention-background",
    "--integrity-attention-fill-foreground",
    "--integrity-failure-background",
    "--integrity-failure-foreground",
    "--progress-active-fill",
    "--progress-paused-fill",
    "--progress-canceled-fill",
    "--progress-track-background",
}
HEX_LITERAL = re.compile(r"#[0-9A-Fa-f]{3,8}\b")
RAW_COLOR = re.compile(
    r"#[0-9A-Fa-f]{3,8}\b|"
    r"\b(?:rgb|rgba|hsl|hsla|hwb|lab|lch|oklab|oklch|color|device-cmyk|"
    r"light-dark|color-mix)\s*\(",
    re.IGNORECASE,
)
SYSTEM_COLOR = (
    r"(?:transparent|Canvas|CanvasText|ButtonFace|ButtonText|ButtonBorder|"
    r"GrayText|Highlight|HighlightText|AccentColor|AccentColorText)"
)
SYSTEM_COLOR_LITERAL = re.compile(
    rf'(["\'`]){SYSTEM_COLOR}\1', re.IGNORECASE
)
CALLBACK_PROPERTY_NAME = re.compile(
    r'''\boptionalCallback\(\s*callbacks,\s*(?P<name>(["'`])\w+\2)\s*\)'''
)
SYSTEM_COLOR_TOKEN = re.compile(rf"(?<![-\w]){SYSTEM_COLOR}(?![-\w])", re.IGNORECASE)
BACKGROUND_IMAGE = re.compile(
    r"(?is)(?:^|[;{])\s*background-image\s*:\s*([^;}]+)"
)
COLOR_DECLARATION = re.compile(
    r"(?is)(?:^|[;{])\s*(?:color|background(?:-color)?|"
    r"border(?:-(?:block|inline)(?:-(?:start|end))?)?(?:-color)?|"
    r"border-(?:top|right|bottom|left)(?:-color)?|outline(?:-color)?|fill|"
    r"stroke|box-shadow|text-shadow|caret-color|accent-color)\s*:\s*([^;}]+)"
)
CUSTOM_PROPERTY = re.compile(
    r"(?is)(?:^|[;{])\s*(--[a-zA-Z0-9_-]+)\s*:\s*([^;}]+)"
)
ALLOWED_SURFACE_CUSTOM_VALUE = re.compile(
    r'(?is)^(?:var\(--[a-zA-Z0-9_-]+\)|url\("\./icons/[a-z0-9_]+\.svg"\))$'
)
ALLOWED_COLOR_VALUE = re.compile(
    r"(?is)^(?:"
    r"(?:(?:-?[0-9.]+(?:px|rem|em|%)?|solid|dashed|dotted|double|inset|"
    r"outset|groove|ridge)\s+)*(?:var\(--[a-zA-Z0-9_-]+\)|currentColor)"
    r"|0"
    r"|none|inherit|initial|unset|revert"
    r")$"
)
NUMERIC_VAR_FALLBACK = re.compile(
    r"var\(--[a-zA-Z0-9_-]+,\s*(-?[0-9.]+(?:px|rem|em|%)?)\)"
)
VARIABLE = re.compile(r"(--[a-zA-Z0-9_-]+)\s*:\s*([^;]+);")


def _block(source: str, selector: str) -> str:
    start = source.index(selector) + len(selector)
    opening = source.index("{", start)
    depth = 1
    for index in range(opening + 1, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[opening + 1 : index]
    raise AssertionError(f"unterminated CSS block for {selector}")


def _variables(source: str) -> dict[str, str]:
    return dict(VARIABLE.findall(source))


def _resolve(name: str, values: dict[str, str], seen: frozenset[str] = frozenset()) -> str:
    assert name not in seen, f"cyclic token alias: {name}"
    value = values[name].strip()
    match = re.fullmatch(r"var\((--[a-zA-Z0-9_-]+)\)", value)
    if match is None:
        return value
    return _resolve(match.group(1), values, seen | {name})


def _theme_variables(
    source: str,
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    light = _variables(_block(source, ":root "))
    dark = light | _variables(_block(source, ':root[data-theme="dark"]'))
    automatic_dark = light | _variables(
        _block(
            _block(source, "@media (prefers-color-scheme: dark)"),
            ':root:not([data-theme="light"])',
        )
    )
    return light, dark, automatic_dark

def _luminance(value: str) -> float:
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", value), value
    channels = [int(value[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        channel / 12.92
        if channel <= 0.04045
        else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first: str, second: str) -> float:
    lighter, darker = sorted(
        (_luminance(first), _luminance(second)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


def _composite_over(foreground: str, background: str) -> str:
    match = re.fullmatch(r"#([0-9A-Fa-f]{6})([0-9A-Fa-f]{2})", foreground)
    assert match is not None, foreground
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", background), background
    alpha = int(match.group(2), 16) / 255
    source = tuple(
        int(match.group(1)[index : index + 2], 16) for index in (0, 2, 4)
    )
    base = tuple(int(background[index : index + 2], 16) for index in (1, 3, 5))
    channels = tuple(
        round(front * alpha + back * (1 - alpha))
        for front, back in zip(source, base, strict=True)
    )
    return "#" + "".join(f"{channel:02X}" for channel in channels)


def _has_raw_color(source: str) -> bool:
    def allowed_color_value(value: str) -> bool:
        value = NUMERIC_VAR_FALLBACK.sub(r"\1", value)
        return all(
            ALLOWED_COLOR_VALUE.fullmatch(layer.strip()) is not None
            for layer in value.split(",")
        )

    callback_names = {match.span("name") for match in CALLBACK_PROPERTY_NAME.finditer(source)}
    if RAW_COLOR.search(source) is not None or any(
        match.span() not in callback_names for match in SYSTEM_COLOR_LITERAL.finditer(source)
    ):
        return True
    if any(
        not allowed_color_value(match.group(1))
        for match in COLOR_DECLARATION.finditer(source)
    ):
        return True
    if any(
        "gradient(" in value.lower() and SYSTEM_COLOR_TOKEN.search(value) is not None
        for value in BACKGROUND_IMAGE.findall(source)
    ):
        return True
    return any(
        ALLOWED_SURFACE_CUSTOM_VALUE.fullmatch(value.strip()) is None
        for _name, value in CUSTOM_PROPERTY.findall(source)
    )


def test_sh_g_11_tokens_route_authored_lights_only_to_new_semantic_roles() -> None:
    source = TOKENS.read_text(encoding="utf-8")
    palette = {
        name: value.strip()
        for name, value in VARIABLE.findall(source)
        if name.startswith("--palette-")
    }

    assert palette == AUTHORED_PALETTE
    assert not re.search(r"\bcolor-mix\s*\(", source, re.IGNORECASE)
    assert not re.search(r"\b(?:hsl|hsla|hwb|lab|lch|oklab|oklch)\(", source)

    actual_literals = {
        value.replace(" ", "").casefold()
        for value in (
            *HEX_LITERAL.findall(source),
            *re.findall(r"rgba\([^)]*\)", source, re.IGNORECASE),
        )
    }
    expected_literals = {
        value.replace(" ", "").casefold()
        for value in (
            *AUTHORED_PALETTE.values(),
            *FLUENT_LIGHT_VALUES.values(),
            *(
                value
                for name, value in FLUENT_DARK_VALUES.items()
                if name != "colorNeutralBackgroundDisabled"
            ),
            *WINDOWS_ACCENT_FALLBACK["light"].values(),
            *WINDOWS_ACCENT_FALLBACK["dark"].values(),
            *AUTHORED_CONTROL_VALUES["light"].values(),
            *AUTHORED_CONTROL_VALUES["dark"].values(),
            *AUTHORED_SELECTION_VALUES["light"].values(),
            *AUTHORED_SELECTION_VALUES["dark"].values(),
            *AUTHORED_SCROLLBAR_VALUES["light"].values(),
            *AUTHORED_SCROLLBAR_VALUES["dark"].values(),
            *AUTHORED_DISABLED_SURFACE_VALUES["dark"].values(),
            *AUTHORED_CARD_VALUES["light"].values(),
            *AUTHORED_CARD_VALUES["dark"].values(),
            *AUTHORED_FLYOUT_VALUES["light"].values(),
            *AUTHORED_FLYOUT_VALUES["dark"].values(),
            *AUTHORED_FILTER_INTERACTION_VALUES["light"].values(),
            *AUTHORED_FILTER_INTERACTION_VALUES["dark"].values(),
            *AUTHORED_MOVE_INTERACTION_VALUES["light"],
            *AUTHORED_MOVE_INTERACTION_VALUES["dark"],
        )
        if value != "transparent" and not value.startswith("var(")
    }
    assert actual_literals == expected_literals


def test_sh_g_11_fluent_table_matches_pinned_source_transcription() -> None:
    source = TOKENS.read_text(encoding="utf-8")
    light = _variables(_block(source, ":root "))
    dark = light | _variables(_block(source, ':root[data-theme="dark"]'))
    automatic_dark = light | _variables(
        _block(source, ':root:not([data-theme="light"])')
    )

    expected_light = {
        local: FLUENT_LIGHT_VALUES[upstream]
        for local, upstream in FLUENT_LIGHT_ALIASES.items()
    }
    expected_dark = {
        local: FLUENT_DARK_VALUES[upstream]
        for local, upstream in FLUENT_DARK_ALIASES.items()
    }
    expected_scales = {
        local: FLUENT_SCALE_VALUES[upstream]
        for local, upstream in FLUENT_SCALE_ALIASES.items()
    }
    expected_shadows = {
        local: FLUENT_SHADOW_VALUES[upstream]
        for local, upstream in FLUENT_SHADOW_ALIASES.items()
    }

    assert expected_light.items() <= light.items()
    assert expected_dark.items() <= dark.items()
    assert expected_dark.items() <= automatic_dark.items()
    assert expected_scales.items() <= light.items()
    assert expected_shadows.items() <= light.items()
    assert WINDOWS_ACCENT_FALLBACK["light"].items() <= light.items()
    assert WINDOWS_ACCENT_FALLBACK["dark"].items() <= dark.items()
    assert WINDOWS_ACCENT_FALLBACK["dark"].items() <= automatic_dark.items()
    assert AUTHORED_CONTROL_VALUES["light"].items() <= light.items()
    assert AUTHORED_CONTROL_VALUES["dark"].items() <= dark.items()
    assert AUTHORED_CONTROL_VALUES["dark"].items() <= automatic_dark.items()
    assert AUTHORED_SELECTION_VALUES["light"].items() <= light.items()
    assert AUTHORED_SELECTION_VALUES["dark"].items() <= dark.items()
    assert AUTHORED_SELECTION_VALUES["dark"].items() <= automatic_dark.items()
    assert AUTHORED_SCROLLBAR_VALUES["light"].items() <= light.items()
    assert AUTHORED_SCROLLBAR_VALUES["dark"].items() <= dark.items()
    assert AUTHORED_SCROLLBAR_VALUES["dark"].items() <= automatic_dark.items()
    assert AUTHORED_DISABLED_SURFACE_VALUES["dark"].items() <= dark.items()
    assert AUTHORED_DISABLED_SURFACE_VALUES["dark"].items() <= automatic_dark.items()
    assert AUTHORED_CARD_VALUES["light"].items() <= light.items()
    assert AUTHORED_CARD_VALUES["dark"].items() <= dark.items()
    assert AUTHORED_CARD_VALUES["dark"].items() <= automatic_dark.items()
    assert AUTHORED_FLYOUT_VALUES["light"].items() <= light.items()
    assert AUTHORED_FLYOUT_VALUES["dark"].items() <= dark.items()
    assert AUTHORED_FLYOUT_VALUES["dark"].items() <= automatic_dark.items()
    assert str(FLUENT_SOURCE["package"]).removeprefix(
        "@fluentui/tokens@"
    ) in source
    for name, sha256 in FLUENT_SOURCE["files"].items():
        assert f"{name} SHA-256: {sha256}" in source
    assert (
        "https://github.com/microsoft/fluentui/tree/"
        f"{FLUENT_SOURCE['commit']}/packages/tokens"
    ) in source

    assert {
        path.name for path in FLUENT_FIXTURE.iterdir() if path.is_file()
    } == {*FLUENT_SOURCE["files"], "LICENSE"}
    for name, sha256 in FLUENT_SOURCE["files"].items():
        assert hashlib.sha256((FLUENT_FIXTURE / name).read_bytes()).hexdigest() == sha256
    package = json.loads(
        (FLUENT_FIXTURE / "package.json").read_text(encoding="utf-8")
    )
    assert f"{package['name']}@{package['version']}" == FLUENT_SOURCE["package"]
    license_text = (FLUENT_FIXTURE / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Copyright (c) Microsoft Corporation" in license_text

    for theme in (light, dark):
        assert len(
            {
                _resolve("--color-neutral-surface", theme),
                _resolve("--color-neutral-surface-hover", theme),
                _resolve("--color-neutral-surface-pressed", theme),
                _resolve("--color-neutral-surface-selected", theme),
            }
        ) == 4
        assert len(
            {
                _resolve("--color-neutral-subtle-background", theme),
                _resolve("--color-neutral-subtle-hover", theme),
                _resolve("--color-neutral-subtle-pressed", theme),
            }
        ) == 3

    for theme, expected in (
        (light, WINDOWS_ACCENT_FALLBACK["light"]),
        (dark, WINDOWS_ACCENT_FALLBACK["dark"]),
        (automatic_dark, WINDOWS_ACCENT_FALLBACK["dark"]),
    ):
        assert expected.items() <= theme.items()
        assert _contrast(
            _resolve("--color-accent-fill", theme),
            _resolve("--color-accent-fill-foreground", theme),
        ) >= 4.5
        assert _resolve("--color-accent-fill-hover", theme) == (
            f'{_resolve("--color-accent-fill", theme)}E6'
        )
        assert _resolve("--color-accent-fill-pressed", theme) == (
            f'{_resolve("--color-accent-fill", theme)}CC'
        )


def test_storage_fallback_matches_the_default_windows_ramp() -> None:
    light, dark, automatic_dark = _theme_variables(TOKENS.read_text(encoding="utf-8"))
    for theme in (light, dark, automatic_dark):
        expected = SystemAppearance(theme is not light, False, "#0078D4", 26100)
        for depth, (fill, ink) in enumerate(expected.storage_depth, 1):
            assert _resolve(f"--storage-depth-{depth}", theme) == fill
            assert _resolve(f"--storage-depth-{depth}-ink", theme) == ink
            assert _contrast(fill, ink) >= 4.5


def test_storage_selects_separated_native_shades_and_readable_labels() -> None:
    for d3, d2, d1, accent, l1, l2, l3 in (
        ("#58001A", "#830326", "#B61131", "#D13438", "#E97174", "#F6A2A4", "#FFCCCC"),
        ("#003830", "#005D54", "#007D70", "#009688", "#30B9A7", "#73DACA", "#ADEEDF"),
        ("#6F3600", "#A45200", "#CE7500", "#FFB900", "#FFD13D", "#FFE984", "#FFF4BC"),
        ("#242424", "#434343", "#646464", "#858585", "#A4A4A4", "#CDCDCD", "#EAEAEA"),
        ("#242424", "#434343", "#434343", "#858585", "#858585", "#EAEAEA", "#EAEAEA"),
        ("#242424", "#242424", "#242424", "#858585", "#858585", "#EAEAEA", "#EAEAEA"),
    ):
        light, dark = (
            SystemAppearance(
                mode, False, accent, 26100,
                accent_dark_3=d3, accent_dark_2=d2, accent_dark_1=d1,
                accent_light_1=l1, accent_light_2=l2, accent_light_3=l3,
            ).storage_depth
            for mode in (False, True)
        )
        assert dark == light[::-1]
        fills = [fill for fill, _ in light]
        shades = {d3, d2, d1, accent, l1, l2, l3}
        assert len(fills) == 4 and len(set(fills)) == min(4, len(shades))
        assert set(fills) <= shades
        assert fills == sorted(fills, key=_luminance)
        assert all(_contrast(a, b) >= 1.5 for a, b in zip(fills, fills[1:]) if a != b)
        assert all(_contrast(fill, ink) >= 4.5 for fill, ink in light)


def test_sh_g_11_channel_semantic_aliases_are_complete_and_disjoint() -> None:
    values = _variables(TOKENS.read_text(encoding="utf-8"))

    assert SEMANTIC_TOKENS <= values.keys()
    assert {
        name
        for name in values
        if name.startswith(("--intent-", "--lifecycle-", "--integrity-"))
    } == SEMANTIC_TOKENS - {
        "--color-main-fill-foreground",
        "--progress-active-fill",
        "--progress-paused-fill",
        "--progress-canceled-fill",
        "--progress-track-background",
    }
    assert not {
        name
        for name in values
        if name.startswith(("--status-", "--operation-", "--file-status-"))
    }


def test_sh_g_11_channel_mappings_use_theme_secondary_badges() -> None:
    source = TOKENS.read_text(encoding="utf-8")
    light, dark, automatic_dark = _theme_variables(source)
    assert light["--color-neutral-foreground-tertiary"] == "#616161"
    assert dark["--color-neutral-foreground-tertiary"] == "#adadad"
    assert automatic_dark["--color-neutral-foreground-tertiary"] == "#adadad"

    shared_aliases = {
        "--intent-additive-foreground": "var(--palette-blue-main)",
        "--intent-replacing-foreground": "var(--palette-yellow-main)",
        "--intent-removing-foreground": "var(--palette-red-main)",
        "--intent-neutral-foreground": "var(--color-neutral-foreground-secondary)",
        "--lifecycle-neutral-foreground": "var(--color-neutral-foreground-secondary)",
        "--lifecycle-active-foreground": "var(--color-accent-fill)",
        "--lifecycle-completed-foreground": "var(--palette-green-main)",
        "--lifecycle-attention-foreground": "var(--palette-yellow-main)",
        "--lifecycle-canceled-background": "var(--color-neutral-surface-selected)",
        "--lifecycle-canceled-foreground": "var(--color-neutral-foreground-secondary)",
        "--integrity-positive-foreground": "var(--palette-green-main)",
        "--integrity-neutral-foreground": "var(--color-neutral-foreground-secondary)",
        "--integrity-attention-foreground": "var(--palette-yellow-main)",
        "--progress-active-fill": "var(--color-accent-fill)",
        "--progress-paused-fill": "var(--palette-yellow-main)",
        "--progress-canceled-fill": "var(--color-neutral-foreground-secondary)",
        "--progress-track-background": "var(--color-button-fill)",
    }
    for theme in (light, dark, automatic_dark):
        assert shared_aliases.items() <= theme.items()

    light_badges = {
        "--intent-relocating-foreground": "var(--palette-purple-main)",
        "--intent-permanent-background": "var(--palette-red-light)",
        "--intent-permanent-foreground": "var(--palette-red-dark)",
        "--intent-exception-background": "var(--palette-yellow-light)",
        "--intent-exception-foreground": "var(--palette-yellow-dark)",
        "--lifecycle-attention-background": "var(--palette-yellow-light)",
        "--lifecycle-attention-fill-foreground": "var(--palette-yellow-dark)",
        "--lifecycle-failure-background": "var(--palette-red-light)",
        "--lifecycle-failure-foreground": "var(--palette-red-dark)",
        "--integrity-attention-background": "var(--palette-yellow-light)",
        "--integrity-attention-fill-foreground": "var(--palette-yellow-dark)",
        "--integrity-failure-background": "var(--palette-red-light)",
        "--integrity-failure-foreground": "var(--palette-red-dark)",
    }
    dark_badges = {
        "--intent-relocating-foreground": "var(--palette-purple-light)",
        "--intent-permanent-background": "var(--palette-red-dark)",
        "--intent-permanent-foreground": "var(--palette-red-main)",
        "--intent-exception-background": "var(--palette-yellow-dark)",
        "--intent-exception-foreground": "var(--palette-yellow-main)",
        "--lifecycle-attention-background": "var(--palette-yellow-dark)",
        "--lifecycle-attention-fill-foreground": "var(--palette-yellow-main)",
        "--lifecycle-failure-background": "var(--palette-red-dark)",
        "--lifecycle-failure-foreground": "var(--palette-red-main)",
        "--integrity-attention-background": "var(--palette-yellow-dark)",
        "--integrity-attention-fill-foreground": "var(--palette-yellow-main)",
        "--integrity-failure-background": "var(--palette-red-dark)",
        "--integrity-failure-foreground": "var(--palette-red-main)",
    }
    assert light_badges.items() <= light.items()
    assert dark_badges.items() <= dark.items()
    assert dark_badges.items() <= automatic_dark.items()

    assert light["--color-main-fill-foreground"] == (
        "var(--color-neutral-foreground)"
    )
    assert dark["--color-main-fill-foreground"] == (
        "var(--color-neutral-surface)"
    )
    assert automatic_dark["--color-main-fill-foreground"] == (
        "var(--color-neutral-surface)"
    )
    fill_pairs = (
        ("--intent-permanent-foreground", "--intent-permanent-background"),
        ("--intent-exception-foreground", "--intent-exception-background"),
        (
            "--lifecycle-attention-fill-foreground",
            "--lifecycle-attention-background",
        ),
        ("--lifecycle-failure-foreground", "--lifecycle-failure-background"),
        (
            "--integrity-attention-fill-foreground",
            "--integrity-attention-background",
        ),
        ("--integrity-failure-foreground", "--integrity-failure-background"),
    )
    for theme in (light, dark, automatic_dark):
        ratios = [
            _contrast(_resolve(foreground, theme), _resolve(background, theme))
            for foreground, background in fill_pairs
        ]
        assert all(ratio >= 4.5 for ratio in ratios)
        assert _contrast(
            _resolve("--lifecycle-canceled-foreground", theme),
            _resolve("--lifecycle-canceled-background", theme),
        ) >= 4.5

        focus = _resolve("--color-focus-ring", theme)
        assert _contrast(focus, _resolve("--color-neutral-canvas", theme)) >= 3.0


def test_sh_g_11_forced_colors_replaces_semantics_with_system_colors() -> None:
    source = TOKENS.read_text(encoding="utf-8")
    forced = _block(source, "@media (forced-colors: active)")

    assert "--palette-" not in forced
    assert ':root[data-theme="dark"]' in forced
    assert ':root:not([data-theme="light"])' in forced
    assert {
        "Canvas",
        "CanvasText",
        "ButtonBorder",
        "ButtonFace",
        "GrayText",
        "Highlight",
        "HighlightText",
    } <= set(re.findall(r"\b[A-Z][A-Za-z]+\b", forced))
    assert "--color-neutral-surface-selected: Highlight;" in forced
    assert "--color-accent-fill: Highlight !important;" in forced
    assert "--color-accent-fill-hover: Highlight !important;" in forced
    assert "--color-accent-fill-pressed: Highlight !important;" in forced
    assert "--color-accent-fill-foreground: HighlightText !important;" in forced
    for depth in range(1, 5):
        assert f"--storage-depth-{depth}: Canvas !important;" in forced
        assert f"--storage-depth-{depth}-ink: CanvasText !important;" in forced
    assert "--color-selection-highlight: Highlight;" in forced
    assert "--color-selection-highlight-pressed: Highlight;" in forced
    assert "--color-neutral-border: ButtonBorder;" in forced
    assert "--color-control-strong-stroke: ButtonBorder;" in forced
    assert "--color-textbox-disabled-border: ButtonBorder;" in forced
    for name in (
        "filter-active-foreground",
        "filter-copy-background",
        "filter-update-background",
        "filter-move-background",
        "filter-purple-active-foreground",
        "filter-move-update-background",
        "filter-recase-background",
        "filter-mkdir-background",
        "filter-trash-background",
        "filter-delete-background",
        "filter-delete-active-foreground",
        "filter-blue-background-hover",
        "filter-blue-background-pressed",
        "filter-yellow-background-hover",
        "filter-yellow-background-pressed",
        "filter-purple-background-hover",
        "filter-purple-background-pressed",
        "filter-red-background-hover",
        "filter-red-background-pressed",
        "filter-noop-background",
        "filter-noop-background-hover",
        "filter-noop-background-pressed",
        "filter-noop-foreground",
        "color-main-fill-foreground",
        "progress-active-fill",
        "progress-paused-fill",
        "progress-canceled-fill",
        "progress-track-background",
    ):
        assert f"--{name}:" in forced
    forced_values = _variables(forced)
    expected = {
        "--color-main-fill-foreground": "HighlightText",
        "--intent-additive-foreground": "CanvasText",
        "--intent-relocating-foreground": "CanvasText",
        "--intent-replacing-foreground": "CanvasText",
        "--intent-removing-foreground": "CanvasText",
        "--intent-neutral-foreground": "CanvasText",
        "--intent-permanent-background": "Highlight",
        "--intent-permanent-foreground": "HighlightText",
        "--intent-exception-background": "Highlight",
        "--intent-exception-foreground": "HighlightText",
        "--lifecycle-neutral-foreground": "CanvasText",
        "--lifecycle-active-foreground": "CanvasText",
        "--lifecycle-completed-foreground": "CanvasText",
        "--lifecycle-attention-foreground": "CanvasText",
        "--lifecycle-canceled-background": "Highlight",
        "--lifecycle-canceled-foreground": "HighlightText",
        "--lifecycle-attention-background": "Highlight",
        "--lifecycle-attention-fill-foreground": "HighlightText",
        "--lifecycle-failure-background": "Highlight",
        "--lifecycle-failure-foreground": "HighlightText",
        "--integrity-positive-foreground": "CanvasText",
        "--integrity-neutral-foreground": "CanvasText",
        "--integrity-attention-foreground": "CanvasText",
        "--integrity-attention-background": "Highlight",
        "--integrity-attention-fill-foreground": "HighlightText",
        "--integrity-failure-background": "Highlight",
        "--integrity-failure-foreground": "HighlightText",
        "--progress-active-fill": "Highlight",
        "--progress-paused-fill": "Highlight",
        "--progress-canceled-fill": "Highlight",
        "--progress-track-background": "Canvas",
    }
    assert {name: forced_values[name] for name in SEMANTIC_TOKENS} == expected


def test_sh_g_11_only_tokens_owns_raw_colors_and_palette_consumption() -> None:
    shipped = [
        path
        for path in ASSET_ROOT.rglob("*")
        if path.is_file() and path.suffix in {".css", ".html", ".js", ".svg"}
    ]
    literal_owners = set()
    for path in shipped:
        source = path.read_text(encoding="utf-8")
        if _has_raw_color(source):
            literal_owners.add(path.relative_to(ASSET_ROOT).as_posix())
    palette_consumers = {
        path.relative_to(ASSET_ROOT).as_posix()
        for path in shipped
        if "--palette-" in path.read_text(encoding="utf-8")
    }

    # Pinned native SVG fills only contribute alpha, never application color.
    assert literal_owners - {"tokens.css"} <= {
        f"icons/{filename}" for filename in ICON_FILES
    }
    assert "mask-mode: alpha;" in COMPONENTS.read_text(encoding="utf-8")
    assert palette_consumers == {"tokens.css"}


def test_sh_g_11_raw_color_scanner_catches_literal_and_mixed_css_escapes() -> None:
    for mutation in (
        ".x { color: red; }",
        ".x { border: 1px solid red; }",
        ".x { border-inline-start: 1px solid white; }",
        ".x { background: linear-gradient(var(--safe), red); }",
        ".x { color: color(display-p3 1 0 0); }",
        ".x { color: light-dark(red, blue); }",
        ".x { fill: device-cmyk(0 1 1 0); }",
        ".x { --surface-color: red; color: var(--surface-color); }",
        '.x { color: Highlight; }',
        'const color = "Highlight";',
        'const color = `Highlight`;',
        'node.style.color = "Highlight";',
        'const callback = optionalCallback(callbacks, "highlight"); node.style.color = "Highlight";',
        '.x { background-image: linear-gradient(var(--safe), Highlight); }',
    ):
        assert _has_raw_color(mutation), mutation
    for allowed in (
        ".x { color: var(--color-neutral-foreground); }",
        ".x { border: 1px solid var(--color-neutral-border); }",
        ".x { border: var(--stroke-width, 1.2px) solid var(--color-neutral-border); }",
        ".x { background-color: currentColor; }",
        ".x { box-shadow: 0 0 0 2px var(--color-focus-ring); }",
        ".x { box-shadow: 0 0 0 1px var(--color-focus-inner), "
        "0 0 0 3px var(--color-focus-ring); }",
        'const message = "Highlight an item to see details";',
        'const callback = optionalCallback(callbacks, "highlight");',
        '.x { background-image: url("./Highlight.png"); }',
    ):
        assert not _has_raw_color(allowed), allowed
    assert _has_raw_color(
        ".x { border: var(--stroke-width, red) solid var(--color-neutral-border); }"
    )


def test_sh_g_11_channel_selectors_keep_hue_and_form_semantics_scoped() -> None:
    source = COMPONENTS.read_text(encoding="utf-8")

    additive = _block(
        source,
        '[data-intent]:is([data-intent="copy"], [data-intent="mkdir"]) ',
    )
    relocating = _block(
        source,
        '[data-intent]:is([data-intent="move"], [data-intent="recase"], [data-intent="rename"]) ',
    )
    replacing = _block(
        source,
        '[data-intent]:is([data-intent="update"], '
        '[data-intent="move_update"]) ',
    )
    assert _variables(additive) == {
        "--nami-state-foreground": "var(--intent-additive-foreground)"
    }
    assert _variables(relocating) == {
        "--nami-state-foreground": "var(--intent-relocating-foreground)"
    }
    assert _variables(replacing) == {
        "--nami-state-foreground": "var(--intent-replacing-foreground)"
    }
    assert _variables(_block(source, '[data-intent="trash"] ')) == {
        "--nami-state-foreground": "var(--intent-removing-foreground)"
    }
    assert _variables(_block(source, '[data-intent="delete"] ')) == {
        "--nami-state-background": "var(--intent-permanent-background)",
        "--nami-state-foreground": "var(--intent-permanent-foreground)",
    }
    intent_exception = _variables(_block(source, "[data-intent]:is(\n"))
    assert intent_exception == {
        "--nami-state-background": "var(--intent-exception-background)",
        "--nami-state-foreground": "var(--intent-exception-foreground)",
    }

    lifecycle_active = _variables(_block(source, "[data-lifecycle]:is(\n"))
    assert lifecycle_active == {
        "--nami-state-foreground": "var(--lifecycle-active-foreground)"
    }
    assert _variables(_block(source, '[data-lifecycle="completed"] ')) == {
        "--nami-state-foreground": "var(--lifecycle-completed-foreground)"
    }
    lifecycle_attention_at = source.index(
        '[data-lifecycle="partial"]',
        source.index('[data-lifecycle="completed"]'),
    )
    lifecycle_attention = _variables(
        _block(source[lifecycle_attention_at:], '[data-lifecycle="partial"]')
    )
    assert lifecycle_attention == {
        "--nami-state-foreground": "var(--lifecycle-attention-foreground)"
    }
    assert _variables(_block(source, '[data-lifecycle="canceled"] ')) == {
        "--nami-state-background": "var(--lifecycle-canceled-background)",
        "--nami-state-foreground": "var(--lifecycle-canceled-foreground)",
    }
    attention_fill_at = source.index('[data-lifecycle="canceled_after_publish"]')
    attention_fill = _variables(
        _block(
            source[attention_fill_at:],
            '[data-lifecycle="canceled_after_publish"]',
        )
    )
    assert attention_fill == {
        "--nami-state-background": "var(--lifecycle-attention-background)",
        "--nami-state-foreground": (
            "var(--lifecycle-attention-fill-foreground)"
        ),
    }
    failure_at = source.index('[data-lifecycle="errored"]')
    failure = _variables(
        _block(source[failure_at:], '[data-lifecycle="errored"]')
    )
    assert failure == {
        "--nami-state-background": "var(--lifecycle-failure-background)",
        "--nami-state-foreground": "var(--lifecycle-failure-foreground)",
    }

    integrity_positive = _variables(_block(source, "[data-integrity]:is(\n"))
    assert integrity_positive == {
        "--nami-state-foreground": "var(--integrity-positive-foreground)"
    }
    assert _variables(_block(source, '[data-integrity="modified"] ')) == {
        "--nami-state-foreground": "var(--integrity-attention-foreground)"
    }
    integrity_attention_at = source.index('[data-integrity="reappeared"]')
    integrity_attention = _variables(
        _block(source[integrity_attention_at:], '[data-integrity="reappeared"]')
    )
    assert integrity_attention == {
        "--nami-state-background": "var(--integrity-attention-background)",
        "--nami-state-foreground": (
            "var(--integrity-attention-fill-foreground)"
        ),
    }
    integrity_failure_at = source.index('[data-integrity="missing"]')
    integrity_failure = _variables(
        _block(source[integrity_failure_at:], '[data-integrity="missing"]')
    )
    assert integrity_failure == {
        "--nami-state-background": "var(--integrity-failure-background)",
        "--nami-state-foreground": "var(--integrity-failure-foreground)",
    }


def _style_declarations(source: str):
    """Expand flat authored selectors. The gallery observes the cascade."""
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    for group, body in re.findall(r"([^{}]+)\{([^{}]*)\}", source):
        declarations = [(key, " ".join(value.split()))
                        for key, value in re.findall(r"([\w-]+)\s*:\s*([^;]+)", body)]
        for selector in re.split(r",(?![^()]*\))", group):
            selector = " ".join(selector.split())
            selector = re.sub(r"""\[([\w-]+)=['"]?([\w-]+)['"]?\]""", r'[\1="\2"]', selector)
            # Expand the flat :is lists used for states and operation families.
            choices = [selector]
            for match in re.finditer(r":is\(([^()]+)\)", selector):
                choices = [choice.replace(match[0], option.strip(), 1)
                           for choice in choices for option in match[1].split(",")]
            for choice in choices:
                yield choice, declarations


def _context_declarations(source: str):
    # Read only this context. Nested media and animation rules have their own state.
    source = re.sub(r"@(?:media|keyframes)[^{]*\{(?:[^{}]|\{[^{}]*\})*\}", "", source)
    return _style_declarations(source)


def _style_rules(source: str) -> dict[str, dict[str, str]]:
    rules = {}
    for selector, declarations in _context_declarations(source):
        rules.setdefault(selector, {}).update(declarations)
    return rules


def _expect_style(rules, selector: str, **properties: str) -> None:
    for name, expected in properties.items():
        key = name.replace("_", "-")
        assert rules[selector].get(key) == expected, (selector, key)


def test_sh_g_11_components_cover_controls_states_and_non_color_cues() -> None:
    source = COMPONENTS.read_text(encoding="utf-8")
    selectors = {selector for selector, _ in _style_declarations(source)}
    normal = _style_rules(source)
    forced = _style_rules(_block(source, "@media (forced-colors: active)"))
    hdr = _style_rules(_block(source, "@media (dynamic-range: high)"))
    layout = _style_rules(APP_LAYOUT.read_text(encoding="utf-8"))
    assert HEX_LITERAL.search(source) is None and "--palette-" not in source
    assert "[data-status" not in source and "@supports (backdrop-filter:" not in source
    for control in ("button", "combobox", "select", "checkbox", "progress", "input", "toggle", "chip",
                    "list-row", "tree-row", "card", "task-card", "dialog", "menu", "segmented",
                    "selector-bar", "badge", "banner", "status-pill"):
        assert any(key.startswith(f".nami-{control}") for key in normal), control

    setup = SETUP.read_text(encoding="utf-8")
    clear = [set(value.split()) for value in re.findall(r'"([^"]*nami-button--clear[^"]*)"', setup)]
    assert any({"nami-button", "nami-button--icon", "nami-setup__clear"} <= names for names in clear)
    for part in ("recent-trigger", "picker", "more-summary", "refresh-recents", "clear-batch"):
        assert any(f"nami-setup__{part}" in names for names in clear)
    assert 'remove.classList.add("nami-button--clear", "nami-setup__batch-remove")' in setup
    rail = (ASSET_ROOT / "rail.js").read_text(encoding="utf-8")
    for part in ("create", "close"):
        assert f'"nami-button--clear", "nami-task-rail__{part}"' in rail
    presets = (ASSET_ROOT / "presets.js").read_text(encoding="utf-8")
    assert "nami-button--clear nami-icon-button nami-presets__action" in presets
    for selector, props in layout.items():
        if re.search(r"\.nami-setup__clear(?![\w-])", selector):
            assert not {"background", "background-color", "border", "border-color", "color"} & props.keys()

    accent = "var(--color-accent-fill)"
    ink = "var(--color-accent-fill-foreground)"
    enabled = ':not([aria-disabled="true"])'
    selected = "var(--color-selection-highlight)"
    pressed = "var(--color-selection-highlight-pressed)"
    focus = "0 0 0 1px var(--color-focus-inner), 0 0 0 3px var(--color-focus-ring)"
    ring = "2px solid var(--color-focus-ring)"
    for control in ("button", "chip", "icon-button", "menu__item", "segmented__item", "checkbox", "toggle__control"):
        for state in (":hover", ":active"):
            if state == ":active" and control in ("checkbox", "toggle__control"):
                continue
            _expect_style(forced, f".nami-{control}:not(:disabled){state}", color=ink)
    _expect_style(forced, ".nami-toggle__control:not(:disabled):hover::after", background=ink)
    _expect_style(forced, ".nami-dialog" + enabled + ":active", color=ink)
    for selector in (".nami-input:not(:disabled)", ".nami-select:not(:disabled)", ".nami-dialog" + enabled):
        _expect_style(forced, selector + ":hover", border_color="var(--color-focus-ring)")
        assert forced[selector + ":hover"].get("color") != ink, selector
    _expect_style(forced, ".nami-icon", forced_color_adjust="none")
    tree = '.nami-tree-row[data-active="true"]'
    _expect_style(forced, tree, color=ink)
    _expect_style(forced, tree + " .nami-tree-row__disclosure", border_color=ink)
    for row in (".nami-row", ".nami-list-row", ".nami-tree-row"):
        _expect_style(normal, row + ":focus-visible", box_shadow=focus, outline="none")
        for state, fill in ((":hover", "hover"), (":active", "pressed")):
            assert row + state not in selectors
            _expect_style(normal, row + enabled + state, background=f"var(--color-neutral-surface-{fill})")
            _expect_style(forced, row + enabled + state, color=ink)

    _expect_style(layout, ".nami-task-rail", background="var(--color-neutral-subtle-background)")
    _expect_style(normal, ".nami-card", background="var(--color-card-background)", background_clip="padding-box",
                  border="1.2px solid var(--color-card-border-solid)", border_color="var(--color-card-border)",
                  box_shadow="none")
    card_fills = [value for selector, declarations in _context_declarations(source) if selector == ".nami-card"
                  for name, value in declarations if name == "background"]
    assert "var(--color-card-background-solid)" in card_fills
    assert ".nami-card:hover" not in selectors and ".nami-card:active" not in selectors
    task = ".nami-task-card"
    _expect_style(normal, task, background="var(--color-neutral-subtle-background)", border="0", box_shadow="none")
    _expect_style(normal, task + '[aria-disabled="true"]', color="var(--color-neutral-foreground-disabled)", cursor="default")
    for attribute in ("", '[aria-selected="true"]', '[aria-current="true"]', '[aria-current="page"]'):
        card = task + attribute
        for state, fill in ((":hover", selected), (":active", pressed)):
            target = card + enabled + state
            _expect_style(normal, target, background=fill)
            _expect_style(forced, target, background=accent, color=ink)
            assert "outline" not in forced[target]
        if attribute:
            _expect_style(normal, card, background=selected)
            assert not {"border", "box-shadow", "color"} & normal[card].keys()
            _expect_style(normal, card + "::before", background=accent, inline_size="3px", content='""')
            _expect_style(normal, card + ":focus-visible", box_shadow=focus, outline="none")
            _expect_style(forced, card + enabled, background="var(--color-neutral-surface-selected)",
                          color=ink, box_shadow="none", forced_color_adjust="none")
            _expect_style(forced, card + "::before", background=ink)
            _expect_style(forced, card + ":focus-visible", box_shadow="none", outline=ring, outline_offset="2px")

    for surface in (".nami-menu", ".nami-dialog", ".nami-combobox__popup"):
        _expect_style(normal, surface, border="1px solid var(--color-flyout-border-solid)",
                      border_color="var(--color-flyout-border)")
        suffix = ":not(:focus-visible)" if surface == ".nami-dialog" else ""
        _expect_style(hdr, ':root[data-theme="dark"] ' + surface + suffix, box_shadow="none")
    _expect_style(normal, ".nami-combobox__popup", background="var(--color-flyout-background-solid)",
                  box_shadow="var(--elevation-16)", border_radius="var(--radius-medium)")
    trigger = ".nami-combobox__trigger"
    _expect_style(normal, trigger, background_image="none")
    assert not {"background-clip", "background-origin"} & normal[trigger].keys()
    _expect_style(normal, trigger + ":focus-visible", box_shadow=focus)
    assert trigger + ":focus" not in selectors and trigger + ":focus:not(:focus-visible)" not in selectors
    for state in ("", ":not(:disabled):active", '[aria-expanded="true"]'):
        values = normal[trigger + state]
        fill = "-pressed" if state else ""
        assert values["--nami-combobox-trigger-background"] == f"var(--color-text-control-fill{fill})"
        for edge in ("start", "end"):
            expected = "flat" if state else edge
            assert values[f"--nami-combobox-trigger-border-{edge}"] == f"var(--color-control-elevation-border-{expected})"
    option = ".nami-combobox__option"
    _expect_style(normal, option, background="var(--color-neutral-subtle-background)")
    _expect_style(normal, option + '[aria-selected="true"] .nami-combobox__selection', background=accent)
    for state in ("", '[aria-selected="true"]'):
        for gesture in (":hover", "[data-active]", ":active"):
            _expect_style(normal, option + state + gesture, background=pressed if gesture == ":active" else selected)
    _expect_style(normal, option + '[aria-selected="true"]', background=selected)

    for label in (".nami-badge", ".nami-status-pill"):
        _expect_style(normal, label, background="var(--color-semantic-transparent)", border="0", padding="0")
        _expect_style(normal, label + '[data-form="fill"]', background="var(--nami-state-background)",
                      block_size="18px", line_height="var(--font-size-caption)", padding_block_end="1px",
                      padding_inline="var(--space-3)")
    file_label = ".nami-file-state-label"
    _expect_style(layout, file_label, background="var(--color-semantic-transparent)", border_radius="var(--radius-small)")
    assert "var(--nami-state-foreground" in layout[file_label]["color"]
    for row, channel, keys in (
        (".nami-plan-row__intent", "intent", "delete error unsupported blocked"),
        (".nami-integrity-row__presence", "integrity", "reappeared unsupported missing mismatched error"),
    ):
        for key in keys.split():
            _expect_style(layout, f'{row}[data-{channel}="{key}"] {file_label}', background="var(--nami-state-background)",
                          block_size="18px", line_height="var(--font-size-caption)", padding_block_end="1px",
                          margin_inline_start="-4px", padding_inline="var(--space-2)")

    cues = {
        "intent": {"C": "copy", "U": "update", "M": "move", "M+": "move_update", "Aa": "recase",
                   "+": "mkdir", "T": "trash", "D": "delete", r"\2013": "noop", "!": "error unsupported blocked"},
        "lifecycle": {r"\2013": "new planned queued", r"\25b6": "executing verifying pausing canceling",
                      r"\2161": "paused", r"\2713": "completed", r"\00d7": "canceled errored failed",
                      "!": "partial degraded incomplete interrupted canceled_after_publish canceled_after_mutation refused"},
        "integrity": {r"\2013": "unverified canceled", "!": "modified reappeared unsupported",
                      r"\2713": "verified baselined", r"\00d7": "missing error", r"\2260": "mismatched"},
    }
    for channel, groups in cues.items():
        base = f"[data-{channel}]"
        assert {k: v for k, v in normal[base].items() if k.startswith("--")} == {
            "--nami-state-foreground": f"var(--{channel}-neutral-foreground)",
            "--nami-state-background": "var(--color-semantic-transparent)",
            "--nami-state-indicator": "var(--nami-state-foreground)",
        }
        for glyph, keys in groups.items():
            for key in keys.split():
                cue = f'[data-{channel}="{key}"] .nami-state-cue::before'
                values = normal.get(base + cue, normal.get(cue, {}))
                assert values.get("content") == f'"{glyph}"', (channel, key)
    for state in (":checked", ":indeterminate", '[aria-checked="mixed"]'):
        glyph = normal[".nami-checkbox" + state + "::after"]
        icon = "checkmark" if state == ":checked" else "subtract"
        assert f'url("./icons/{icon}_16_regular.svg")' in glyph["mask"]
        if state == ":checked":
            assert "drop-shadow" in glyph["filter"]
    assert r'content: "\2212";' not in source


def test_sh_g_11_solid_controls_and_operation_filters_follow_tuned_states() -> None:
    tokens = TOKENS.read_text(encoding="utf-8")
    source = COMPONENTS.read_text(encoding="utf-8")
    light, dark, automatic_dark = _theme_variables(tokens)

    filter_backgrounds = {
        "copy": "blue",
        "update": "yellow",
        "move": "purple",
        "move-update": "yellow",
        "recase": "purple",
        "mkdir": "blue",
        "trash": "red",
        "delete": "red",
    }
    assert light["--filter-purple-active-foreground"] == (
        "var(--color-neutral-surface)"
    )
    assert dark["--filter-purple-active-foreground"] == (
        "var(--color-neutral-foreground)"
    )
    assert automatic_dark["--filter-purple-active-foreground"] == (
        "var(--color-neutral-foreground)"
    )
    for theme in (light, dark, automatic_dark):
        inverse_background = _resolve(
            "--color-neutral-foreground-secondary",
            theme,
        )
        inverse_foreground = _resolve("--color-neutral-surface", theme)
        delete_foreground = _resolve("--filter-delete-foreground", theme)
        assert _contrast(inverse_foreground, inverse_background) >= 4.5
        assert delete_foreground == _resolve("--palette-red-main", theme)
        active_foreground = _resolve("--filter-active-foreground", theme)
        for operation, family in filter_backgrounds.items():
            background = _resolve(f"--filter-{operation}-background", theme)
            assert background == _resolve(f"--palette-{family}-main", theme)
            main = _resolve(f"--palette-{family}-main", theme)
            assert theme[f"--filter-{family}-background-hover"] == f"{main}E6"
            assert theme[f"--filter-{family}-background-pressed"] == f"{main}CC"
            foreground = (
                _resolve("--filter-delete-active-foreground", theme)
                if operation == "delete"
                else (
                    _resolve("--filter-purple-active-foreground", theme)
                    if family == "purple"
                    else active_foreground
                )
            )
            assert _contrast(foreground, background) >= 4.5, operation
        assert _contrast(
            _resolve("--filter-noop-foreground", theme),
            _resolve("--filter-noop-background", theme),
        ) >= 4.5
        noop = _resolve("--filter-noop-background", theme)
        assert theme["--filter-noop-background-hover"].casefold() == (
            f"{noop}E6".casefold()
        )
        assert theme["--filter-noop-background-pressed"].casefold() == (
            f"{noop}CC".casefold()
        )
        assert _resolve("--progress-active-fill", theme) == _resolve(
            "--color-accent-fill", theme
        )
        assert _resolve("--progress-paused-fill", theme) == _resolve(
            "--palette-yellow-main", theme
        )
        assert _resolve("--progress-canceled-fill", theme) == _resolve(
            "--color-neutral-foreground-secondary", theme
        )
        assert _resolve("--progress-track-background", theme) == _resolve(
            "--color-button-fill", theme
        )
        assert _contrast(
            _resolve("--color-neutral-foreground", theme),
            _composite_over(
                _resolve("--color-button-fill", theme),
                _resolve("--color-neutral-canvas", theme),
            ),
        ) >= 4.5

    selectors = {selector for selector, _ in _style_declarations(source)}
    normal = _style_rules(source)
    forced = _style_rules(_block(source, "@media (forced-colors: active)"))
    transparent = "var(--color-semantic-transparent)"
    ink = "var(--color-accent-fill-foreground)"
    stroke = "var(--color-control-strong-stroke)"
    primary = ".nami-button--primary"
    segment = '.nami-segmented__item[aria-checked="true"]'
    checkbox = ".nami-checkbox"
    toggle = ".nami-toggle__control"
    # The gallery measures device snapping. Check authored strokes and each state independently.
    for button in (".nami-button", ".nami-icon-button"):
        _expect_style(normal, button, background="var(--color-button-fill)", background_clip="padding-box",
                      border="1.2px solid var(--color-button-edge-start)",
                      border_block_end_color="var(--color-button-edge-end)", color="var(--color-neutral-foreground)")
        _expect_style(normal, button + ":hover", background="var(--color-button-fill-hover)")
        for state in (":active", ":disabled", ":disabled:hover", ":disabled:active"):
            fill = "pressed" if state == ":active" else "disabled"
            _expect_style(normal, button + state, background=f"var(--color-button-fill-{fill})",
                          border_color="var(--color-button-edge-flat)")
    clear_button = ".nami-button--clear"
    _expect_style(normal, clear_button, background=transparent, border_color=transparent)
    for state, fill in ((":hover", "var(--color-selection-highlight)"),
                        (":active", "var(--color-selection-highlight-pressed)")):
        _expect_style(normal, clear_button + state, background=fill, border_color="var(--color-button-edge-flat)")
    for disabled in (":disabled", '[aria-disabled="true"]'):
        for state in ("", ":hover", ":active"):
            _expect_style(normal, clear_button + disabled + state, background=transparent,
                          border_color=transparent, color="var(--color-neutral-foreground-disabled)")
    _expect_style(normal, primary, border="1.2px solid var(--color-accent-button-edge-start)",
                  border_block_end_color="var(--color-accent-button-edge-end)", background_clip="border-box")
    for state in (":not(:disabled):active", ":disabled"):
        _expect_style(normal, primary + state, border_color="var(--color-accent-button-edge-flat)")
    _expect_style(forced, primary + ":not(:disabled):active", filter="none")
    assert ".nami-button--danger" not in source
    _expect_style(normal, ".nami-segmented", border="0", background="var(--color-neutral-surface-selected)")
    _expect_style(normal, ".nami-segmented__item", border="0", background="var(--color-neutral-subtle-background)")
    for gesture, suffix in (("", ""), (":hover", "-hover"), (":active", "-pressed")):
        accent = f"var(--color-accent-fill{suffix})"
        for button in (primary, segment):
            target = button + (":not(:disabled)" if gesture or button == primary else "") + gesture
            _expect_style(normal, target, background=accent, color=ink)
            assert "filter" not in normal[target]
        for control, family in ((checkbox, "checkbox"), (toggle, "toggle")):
            _expect_style(normal, control + gesture, background=f"var(--color-{family}-fill-off{suffix})")
            _expect_style(normal, control + ":checked" + gesture, background=accent)
        for mixed in (":indeterminate", '[aria-checked="mixed"]'):
            _expect_style(normal, checkbox + mixed + gesture, background=accent)

    for control in (".nami-input", ".nami-select"):
        _expect_style(normal, control, border="1.2px solid var(--color-textbox-border)",
                      border_block_end_color=transparent, background_clip="border-box, padding-box",
                      background_origin="border-box, padding-box", background_position="bottom, center",
                      background_size="100% 2px, 100% 100%", background_color="var(--color-text-control-fill)")
        assert transparent in normal[control]["background-image"]
        assert normal[control].get("box-shadow") != "inset 0 -2px 0 var(--color-textbox-underline)"
        _expect_style(normal, control + ":focus", background_color="var(--color-text-control-fill-focused)")
        assert normal[control + ":focus"]["--nami-textbox-underline"] == "var(--color-accent-fill)"
        assert control + ':focus-visible:not([data-nami-focus-origin="pointer"])' in normal
        _expect_style(forced, control + ":focus-visible:not(:disabled)", outline="2px solid var(--color-focus-ring)")
        assert "border-color" not in normal[control + ":active"]
        _expect_style(normal, control + ":disabled", background_image="none", border_color="var(--color-textbox-disabled-border)")
        assert "border-block-end-color" not in normal[control + ":disabled"]
    assert not any("data-nami-focus-origin" in selector for selector in forced)
    for control in (".nami-input:disabled", ".nami-select:disabled", ".nami-combobox__trigger:disabled",
                    '.nami-combobox[aria-disabled="true"] .nami-combobox__trigger'):
        _expect_style(normal, control, background="var(--color-text-control-fill-disabled)")

    _expect_style(normal, checkbox, border=f"1.2px solid {stroke}", color=ink)
    _expect_style(normal, checkbox + ":active", border_color=stroke)
    _expect_style(normal, checkbox + ":checked", border_color="var(--color-accent-fill)")
    _expect_style(normal, toggle, border=f"1.2px solid {stroke}")
    _expect_style(normal, toggle + ":checked", border_color=transparent)
    _expect_style(normal, toggle + ":checked::after", background=ink)
    _expect_style(normal, toggle + ":disabled", background="var(--color-toggle-fill-disabled-off)", border_color=stroke)
    _expect_style(normal, toggle + ":disabled:checked", background="var(--color-toggle-fill-disabled-on)", border_color=transparent)
    # The installed gallery measures thumb size, centering and travel in each state.
    assert "inset-inline-start var(--motion-duration-fast)" in normal[toggle + "::after"]["transition"]

    chip = ".nami-chip"
    _expect_style(normal, chip, background="var(--color-neutral-foreground-secondary)", border="0")
    assert normal[chip]["--nami-chip-active-background"] == "var(--color-accent-fill)"
    assert normal[chip + "[data-operation]"]["--nami-chip-active-foreground"] == "var(--filter-active-foreground)"
    for gesture, suffix in ((":hover", "hover"), (":active", "pressed")):
        _expect_style(normal, chip + '[aria-pressed="true"]' + gesture, color="var(--nami-chip-active-foreground)")
        active = chip + '[data-operation][aria-pressed="true"]:not(:disabled)' + gesture
        _expect_style(normal, active, background=f"var(--nami-chip-active-background-{suffix})")
        assert not {"opacity", "transform"} & normal[active].keys()
    for operation, family in (filter_backgrounds | {"noop": "noop"}).items():
        selector = f'.nami-chip[data-operation="{operation.replace("-", "_")}"]'
        props = normal[selector]
        assert props["--nami-chip-active-background"] == f"var(--filter-{operation}-background)"
        for state in ("hover", "pressed"):
            assert props[f"--nami-chip-active-background-{state}"] == f"var(--filter-{family}-background-{state})"
        if family == "purple":
            assert props["--nami-chip-active-foreground"] == "var(--filter-purple-active-foreground)"
    delete = chip + '[data-operation="delete"]'
    _expect_style(normal, delete, color="var(--filter-delete-foreground)")
    assert normal[delete]["--nami-chip-active-foreground"] == "var(--filter-delete-active-foreground)"
    assert delete + ':not([aria-pressed="true"]):not(:disabled):hover' not in selectors

    _expect_style(normal, ".nami-progress", background="var(--progress-track-background)", border="0")
    _expect_style(normal, ".nami-progress--inline", block_size="var(--space-2)", inline_size="100%")
    _expect_style(normal, ".nami-progress__bar", display="block", background="var(--nami-progress-fill)")
    for state in ("", "executing", "verifying", "pausing", "canceling", "paused", "canceled"):
        selector = f'[data-lifecycle="{state}"]' if state else ""
        fill = state if state in ("paused", "canceled") else "active"
        assert normal[".nami-progress" + selector]["--nami-progress-fill"] == f"var(--progress-{fill}-fill)"
        if fill != "active":
            _expect_style(normal, ".nami-progress--indeterminate" + selector + " .nami-progress__bar",
                          animation_play_state="paused")
    for state in (":hover", ":active"):
        assert ".nami-progress" + state not in selectors
        assert '.nami-progress:not([aria-disabled="true"])' + state not in forced


def test_title_selector_marks_its_current_option_in_every_color_mode() -> None:
    # M2-B4: the title strip's SelectorBar-style selector (view_selector.js).
    source = COMPONENTS.read_text(encoding="utf-8")
    item = _block(source, ".nami-selector-bar__item ")
    assert "background: var(--color-neutral-subtle-background);" in item
    assert "color: var(--color-neutral-foreground-secondary);" in item
    underline = _block(source, '.nami-selector-bar__item[aria-checked="true"]::after ')
    assert "background: var(--color-accent-fill);" in underline
    assert "position: absolute;" in underline
    unavailable = _block(
        source,
        '.nami-selector-bar__item[aria-disabled="true"]:active ',
    )
    assert "background: var(--color-neutral-subtle-background);" in unavailable
    assert "color: var(--color-neutral-foreground-disabled);" in unavailable
    assert "cursor: default;" in unavailable
    focus = _block(source, ".nami-selector-bar__item:focus-visible ")
    assert "var(--color-focus-ring)" in focus
    tip = _block(source, ".nami-selector-bar__tip ")
    assert "pointer-events: none;" in tip
    assert "position: absolute;" in tip
    assert "display: none;" in _block(source, ".nami-selector-bar__tip[hidden] ")

    forced = _block(source, "@media (forced-colors: active)")
    kept = _block(
        forced,
        '.nami-selector-bar__item[aria-checked="true"]::after,\n'
        '  .nami-selector-bar__item[aria-disabled="true"] ',
    )
    assert "forced-color-adjust: none;" in kept
    forced_focus = _block(forced, ".nami-selector-bar__item:focus-visible ")
    assert "outline: 2px solid var(--color-focus-ring);" in forced_focus
    reduced = _block(source, "@media (prefers-reduced-motion: reduce)")
    assert ".nami-selector-bar__item," in reduced


def test_sh_g_11_shipped_page_loads_tokens_components_then_layout() -> None:
    source = (ASSET_ROOT / "index.html").read_text(encoding="utf-8")
    links = re.findall(r'<link rel="stylesheet" href="([^"]+)">', source)

    assert links == ["/tokens.css", "/components.css", "/app.css"]
    layout = (ASSET_ROOT / "app.css").read_text(encoding="utf-8")
    assert HEX_LITERAL.search(layout) is None
    assert "--palette-" not in layout


def test_sh_g_11_icon_foundation_uses_shared_sizes_and_fixed_local_masks() -> None:
    tokens = _variables(TOKENS.read_text(encoding="utf-8"))
    components = COMPONENTS.read_text(encoding="utf-8")

    assert {
        "--icon-size-sm": "16px",
        "--icon-size-md": "20px",
        "--icon-size-lg": "24px",
    }.items() <= tokens.items()
    assert "background-color: currentColor;" in components
    assert "mask-image: var(--nami-icon-mask);" in components
    assert "-webkit-mask-image: var(--nami-icon-mask);" in components
    assert len(re.findall(r"--nami-icon-mask-(?:sm|md|lg): url\(", components)) == len(ICON_MASK_FILES)
    assert "http:" not in components
    assert "https:" not in components
