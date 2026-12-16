"""Plan page: docs/M2_PLAN.md as a standalone HTML dashboard.

A checkpoint overview of the register's rows by segment, then the whole plan
rendered from its Markdown with a table of contents. Relative links point back
at the files in ``docs/``.
"""

from __future__ import annotations

import html
import os
from pathlib import Path
import re

PLAN = Path("docs") / "M2_PLAN.md"


def _inline(t: str, docs_href: str) -> str:
    t = html.escape(t, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*([^*]+)\*(?!\w)", r"<em>\1</em>", t)

    def link(m: re.Match) -> str:
        href = m.group(2)
        if not href.startswith("#") and not re.match(r"[a-z]+:", href):
            href = docs_href + href
        return f'<a href="{html.escape(href)}">{m.group(1)}</a>'

    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, t)


def _slug(t: str) -> str:
    t = re.sub(r"`|\*\*|\[|\]\([^)]*\)", "", t).strip().lower()
    return re.sub(r"[^\w\- ]", "", t).replace(" ", "-")


def build(root: Path, out: Path) -> tuple[Path, int]:
    """Write the plan page to ``out``; return it and the checkpoint count."""

    src = (root / PLAN).read_text(encoding="utf-8").splitlines()
    try:
        docs_href = Path(os.path.relpath(root / "docs", out.parent)).as_posix() + "/"
    except ValueError:  # the output is on another drive
        docs_href = (root / "docs").resolve().as_uri() + "/"

    def inline(t: str) -> str:
        return _inline(t, docs_href)

    body, toc, i = [], [], 0
    while i < len(src):
        line = src[i]
        if not line.strip():
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            n, text = len(m.group(1)), m.group(2)
            s = _slug(text)
            if n in (2, 3):
                toc.append((n, s, text))
            body.append(f'<h{n} id="{s}">{inline(text)}</h{n}>')
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(src) and src[i].startswith("|"):
                rows.append([c.strip() for c in src[i].strip().strip("|").split("|")])
                i += 1
            h = "".join(f"<th>{inline(c)}</th>" for c in rows[0])
            b = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows[2:])
            body.append(f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>")
            continue
        if line.startswith("```"):
            i += 1
            code = []
            while i < len(src) and not src[i].startswith("```"):
                code.append(src[i])
                i += 1
            i += 1
            body.append("<pre>" + html.escape("\n".join(code)) + "</pre>")
            continue
        if re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)", line):
            # A list block: items with continuation lines, nested by indent.
            items = []
            while i < len(src):
                current = src[i]
                m2 = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)", current)
                if m2:
                    items.append([len(m2.group(1)), m2.group(2)[0].isdigit(), m2.group(3)])
                    i += 1
                elif current.strip() and current.startswith(" ") and items:
                    items[-1][2] += " " + current.strip()
                    i += 1
                elif not current.strip() and i + 1 < len(src) and re.match(r"^\s+\S", src[i + 1]) and items:
                    i += 1
                else:
                    break
            stack, parts = [], []
            for ind, ordered, text in items:
                while stack and stack[-1][0] > ind:
                    parts.append("</li></%s>" % stack.pop()[1])
                if stack and stack[-1][0] == ind:
                    parts.append("</li>")
                else:
                    tag = "ol" if ordered else "ul"
                    stack.append((ind, tag))
                    parts.append(f"<{tag}>")
                parts.append("<li>" + inline(text))
            while stack:
                parts.append("</li></%s>" % stack.pop()[1])
            body.append("".join(parts))
            continue
        para = []
        while i < len(src) and src[i].strip() and not re.match(r"^(#|\||\s*[-*]\s|\s*\d+\.\s|```)", src[i]):
            para.append(src[i].strip())
            i += 1
        body.append("<p>" + inline(" ".join(para)) + "</p>")

    # Checkpoint overview: ids, titles and status from the register.
    cps = re.findall(r"\*\*M2-([A-Z]\d+) ([^*]+)\*\* \(([^)]*)\)", "\n".join(src))
    segs = {"A": "Safe to change the databases", "B": "See and act on what happened",
            "C": "Work survives the app", "D": "Look before syncing", "R": "Release"}
    cards = []
    for seg, name in segs.items():
        items = "".join(
            f'<div class="cp{" ride" if "rides" in st else ""}"><b>{seg}{cid[1:]}</b> {html.escape(t)}'
            f'<span>{inline(" ".join(st.split()))}</span></div>'
            for cid, t, st in cps if cid[0] == seg)
        cards.append(f'<section class="seg seg-{seg}"><h3>{seg} — {name}</h3>{items}</section>')
    overview = '<div class="lanes">' + "".join(cards) + "</div>"

    tochtml = "".join(f'<a class="l{n}" href="#{s}">{inline(t)}</a>' for n, s, t in toc)
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>NamiSync M2 Plan</title><style>{_CSS}</style></head>
<body><nav><b>M2 Plan</b><a href="#overview">Checkpoint overview</a>{tochtml}</nav><main>
<h2 id="overview" style="margin-top:0">Checkpoint overview</h2>
<p class="note">Generated from docs/M2_PLAN.md. Segments run left to right; within a segment, rows are in dependency order.
Dashed cards ride along. D may overlap C. Each card shows its row's status.</p>
{overview}
{''.join(body)}
</main></body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8", newline="\n")
    return out, len(cps)


_CSS = """
:root{--bg:#fafaf8;--fg:#1d1d1f;--mut:#666;--line:#e2e2de;--acc:#2f6fd6;--card:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#18181a;--fg:#e8e8e6;--mut:#9a9a9a;--line:#333;--acc:#7aa7ff;--card:#222225}}
*{box-sizing:border-box}body{margin:0;font:15px/1.6 "Segoe UI",system-ui,sans-serif;background:var(--bg);color:var(--fg)}
nav{position:fixed;top:0;left:0;bottom:0;width:260px;overflow:auto;padding:20px 14px;border-right:1px solid var(--line);font-size:13px}
nav a{display:block;color:var(--mut);text-decoration:none;padding:2px 0}nav a:hover{color:var(--acc)}nav a.l3{padding-left:14px}
main{margin-left:260px;max-width:980px;padding:32px 48px}
h1{font-size:28px;margin-top:0}h2{margin-top:44px;padding-bottom:6px;border-bottom:1px solid var(--line)}h3{margin-top:28px}
code{font:13px Consolas,monospace;background:var(--line);padding:1px 4px;border-radius:3px}
a{color:var(--acc)}li{margin:4px 0}
table{border-collapse:collapse;width:100%;font-size:13px}td,th{border:1px solid var(--line);padding:6px;vertical-align:top;text-align:left}
.lanes{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin:16px 0 8px}
.seg{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px}
.seg h3{margin:0 0 8px;font-size:13px}
.cp{border-left:3px solid var(--acc);padding:4px 8px;margin:6px 0;font-size:12.5px;background:var(--bg);border-radius:3px}
.cp span{display:block;color:var(--mut);font-size:11px}.cp code{font-size:10.5px;padding:0 3px;white-space:nowrap}.cp.ride{border-left-style:dashed;opacity:.8}
.note{color:var(--mut);font-size:13px}
@media (max-width:1000px){nav{display:none}main{margin-left:0;padding:20px}.lanes{grid-template-columns:1fr 1fr}}
"""
