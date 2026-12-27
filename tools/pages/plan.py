"""Plan page: docs/M2_PLAN.md as a standalone HTML dashboard.

The register's rows are read from their existing structure, never rewritten:
each row's id, title and status parenthetical (state, dates, commits, ``after``
dependencies, "rides along"), and the bold labels of its sub-bullets
(Delivered, Decisions, Accepted residuals, Deferred, Inherited from ...).
From those the page draws what is in progress, what is next, what is paused
and what finished recently, then a board of every segment. Selecting a row
opens its full text; the whole plan follows, rendered from its Markdown.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import html
import json
import os
from pathlib import Path
import re


PLAN = Path("docs") / "M2_PLAN.md"
ROW = re.compile(r"^(\s*)- \*\*M2-([A-Z])(\d+)([a-z]?) (.+?)\*\* \((.*)")
# Opens like a row; one that ROW does not match would be missing from the board.
ROW_LIKE = re.compile(r"^\s*(?:- )?\*\*(M2-[A-Z]\d+[a-z]?)\b")
LABEL = re.compile(r"^\s*- \*\*([^*]+?)\*\*")
ISO = re.compile(r"\d{4}-\d\d-\d\d")
SEGMENT = re.compile(r"^### (?:Segment ([A-Z]) — (.+)|(Release))$")
# A sub-bullet with one of these labels records that the work landed.
DONE_LABELS = ("Delivered", "Closed")
# The register's three states; any other opening word shows as unclear and warns.
STATES = {"complete": "Complete", "active": "Active", "proposed": "Proposed"}
NAMES = STATES | {"unclear": "Unclear"}
# Rows "Next" lists from each open segment.
NEXT_ROWS = 3


@dataclass
class Row:
    id: str
    segment: str
    title: str
    status: str
    line: int
    indent: int
    group: str = ""
    body: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    children: list[Row] = field(default_factory=list)
    parent: Row | None = None

    @property
    def word(self) -> str:
        return re.split(r"[\s,;]", self.status.strip(), maxsplit=1)[0].lower()

    @property
    def state(self) -> str:
        return self.word if self.word in STATES else "unclear"

    @property
    def problem(self) -> str | None:
        """How the status breaks the register's Status rule, if it does."""

        if self.state == "unclear":
            return f"its status opens with '{self.word}', not proposed, active or complete"
        if self.state == "complete":
            return None if re.match(rf"complete, {ISO.pattern}", self.status) else "it is complete without 'complete, YYYY-MM-DD'"
        if self.children and all(c.state == "complete" for c in self.children):
            return f"it is {self.state}, but every row it was split into is complete"
        if any(label in DONE_LABELS for label in self.labels):
            return f"it is {self.state}, but records a delivery or closure"
        if self.state == "active" and not re.match(rf"active, accepted {ISO.pattern}", self.status):
            return "it is active without 'active, accepted YYYY-MM-DD'"
        return None

    @property
    def date(self) -> str | None:
        """The date that best describes the row's current state."""

        span = re.search(rf"{ISO.pattern} to ({ISO.pattern})", self.status)
        if self.state == "complete" and span:
            return span.group(1)
        m = ISO.search(self.status)
        return m.group(0) if m else None

    @property
    def after(self) -> list[str]:
        one = r"[A-Z]\d+[a-z]?(?:\s*[–-]\s*[A-Z]?\d+)?"
        m = re.search(rf"after ({one}(?:(?:,? and |, ){one})*)", self.status)
        rows = []
        for seg, first, suffix, last in re.findall(
                r"([A-Z])(\d+)([a-z]?)(?:\s*[–-]\s*[A-Z]?(\d+))?", m.group(1) if m else ""):
            rows += [f"{seg}{n}" for n in range(int(first), int(last) + 1)] if last else [f"{seg}{first}{suffix}"]
        return rows

    @property
    def rides(self) -> bool:
        return "rides along" in self.status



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


def _markdown(src: list[str], inline, toc: list | None = None) -> str:
    """The plan's Markdown subset as HTML; rows' list items get ``m2-<id>`` anchors."""

    body, i = [], 0
    while i < len(src):
        line = src[i]
        if not line.strip():
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            n, text = len(m.group(1)), m.group(2)
            s = _slug(text)
            if toc is not None and n in (2, 3):
                toc.append((n, s, text))
            body.append(f'<h{n} id="{s}">{inline(text)}</h{n}>')
            i += 1
            continue
        if line.lstrip().startswith("|"):
            rows = []
            while i < len(src) and src[i].lstrip().startswith("|"):
                rows.append([c.strip() for c in src[i].strip().strip("|").split("|")])
                i += 1
            h = "".join(f"<th>{inline(c)}</th>" for c in rows[0])
            b = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows[2:])
            body.append(f'<div class="tw"><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>')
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
            items = []
            while i < len(src):
                current = src[i]
                m2 = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)", current)
                if m2:
                    items.append([len(m2.group(1)), m2.group(2)[0].isdigit(), m2.group(3)])
                    i += 1
                elif current.strip() and current.startswith(" ") and not current.lstrip().startswith("|") and items:
                    items[-1][2] += " " + current.strip()
                    i += 1
                elif not current.strip() and i + 1 < len(src) and re.match(r"^\s+[-*\d]", src[i + 1]) and items:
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
                row = re.match(r"\*\*M2-([A-Z]\d+[a-z]?) ", text)
                parts.append((f'<li id="m2-{row.group(1).lower()}">' if row else "<li>") + inline(text))
            while stack:
                parts.append("</li></%s>" % stack.pop()[1])
            body.append("".join(parts))
            continue
        para = []
        while i < len(src) and src[i].strip() and not re.match(r"^(#|\s*\||\s*[-*]\s|\s*\d+\.\s|```)", src[i]):
            para.append(src[i].strip())
            i += 1
        body.append("<p>" + inline(" ".join(para)) + "</p>")
    return "".join(body)


def parse(src: list[str]) -> tuple[list[dict], list[Row], str]:
    """Segments, rows (with split rows nested under their parent) and the work order."""

    segments, rows, seg, group = [], [], None, ""
    for n, line in enumerate(src):
        if line.startswith("## ") and segments:
            seg = None
        h = SEGMENT.match(line)
        if h:
            key, name = (h.group(1), h.group(2)) if h.group(1) else ("R", "Release")
            segments.append({"key": key, "name": name, "aim": "", "line": n})
            seg, group = key, ""
            continue
        if line.startswith("### "):
            seg = None
            continue
        if seg and line.startswith("#### "):
            group = line[5:].strip()
            continue
        if seg and not segments[-1]["aim"]:
            aim = re.match(r"^- \*\*Aim\.?\*\*(?: \([^)]*\))?\.?\s*(.*)", line)
            if aim:
                segments[-1]["aim"] = re.split(r"(?<=\.)\s", aim.group(1).strip(), maxsplit=1)[0]
        m = ROW.match(line)
        if seg and m:
            status, j = m.group(6), n
            while ")" not in status and j + 1 < len(src) and src[j + 1].strip():
                j += 1
                status += " " + src[j].strip()
            rows.append(Row(id=m.group(2) + m.group(3) + m.group(4), segment=seg, title=m.group(5),
                            status=" ".join(status.split(")", 1)[0].split()), line=n, indent=len(m.group(1)),
                            group=group))
    # Bodies run to the next row or heading; labels are the bold sub-bullet leads.
    starts = [r.line for r in rows]
    for k, r in enumerate(rows):
        end = starts[k + 1] if k + 1 < len(rows) else len(src)
        stop = next((j for j in range(r.line + 1, end) if src[j].startswith("#")), end)
        r.body = [x[r.indent:] if x[:r.indent].strip() == "" else x for x in src[r.line:stop]]
        r.labels = [LABEL.match(x).group(1).rstrip(".:") for x in r.body[1:] if LABEL.match(x)]
    by_id = {r.id: r for r in rows}
    top = []
    for r in rows:
        parent = by_id.get(re.sub(r"[a-z]$", "", r.id)) if r.id[-1].islower() else None
        if parent:
            parent.children.append(r)
            r.parent = parent
        else:
            top.append(r)
    reg = "\n".join(src)
    order = re.search(r"\*\*Work order[^*]*\*\*(.*?)(?:\n\n)", reg, re.S)
    return segments, top, " ".join(order.group(0).split()) if order else ""


def _all(rows: list[Row]):
    for r in rows:
        yield r
        yield from _all(r.children)


def build(root: Path, out: Path) -> tuple[Path, int, list[str]]:
    """Write the plan page to ``out``; return it, the checkpoint count and rows that break the Status rule."""

    src = (root / PLAN).read_text(encoding="utf-8").splitlines()
    try:
        docs_href = Path(os.path.relpath(root / "docs", out.parent)).as_posix() + "/"
    except ValueError:  # the output is on another drive
        docs_href = (root / "docs").resolve().as_uri() + "/"

    def inline(t: str) -> str:
        return _inline(t, docs_href)

    segments, top, order = parse(src)
    every = list(_all(top))
    by_id = {r.id: r for r in every}
    paused = set(re.findall(r"Pause Segment ([A-Z])", order))
    done = ("complete",)

    def esc(t: str) -> str:
        return html.escape(t, quote=True)

    def meta(r: Row) -> str:
        bits = []
        if r.date:
            verb = {"complete": "completed", "active": "accepted"}.get(r.state, "")
            bits.append(f"{verb} {_day(r.date)}".strip())
        if r.after and r.state not in done:
            waiting = [a for a in r.after if a in by_id and by_id[a].state not in done]
            bits.append(("waits for " if waiting else "after ") + ", ".join(waiting or r.after))
        return " · ".join(bits)

    def tags(r: Row) -> str:
        names = []
        for label in r.labels:
            short = re.sub(r"\s*\(.*", "", label)
            short = re.sub(r"^(Inherited from|From|Moved forward to|Moved out|Kept from).*", lambda m: m.group(1), short)
            if short.startswith("M2-") or short in names:
                continue
            names.append(short)
        return "".join(f'<i class="tag">{esc(n)}</i>' for n in names[:6])

    def chip(r: Row, small: bool = False) -> str:
        cls = f"chip s-{r.state}{' ride' if r.rides else ''}{' small' if small else ''}"
        kids = ""
        if r.children:
            kids = '<div class="kids">' + "".join(chip(c, True) for c in r.children) + "</div>"
        return (f'<div class="{cls}"><button class="hit" data-row="{r.id}" aria-label="{esc(r.id + " " + r.title)}, {NAMES[r.state]}">'
                f'<span class="top"><b>{r.id}</b><span class="badge">{NAMES[r.state]}{" · rides along" if r.rides else ""}</span></span>'
                f'<span class="ttl">{esc(r.title)}</span><span class="meta">{esc(meta(r))}</span>'
                f'<span class="tags">{tags(r)}</span></button>{kids}</div>')

    def count_bar(rows: list[Row]) -> str:
        flat = [r for r in rows if not r.children] + [c for r in rows for c in _all(r.children) if not c.children]
        counts = {s: sum(1 for r in flat if r.state == s) for s in NAMES}
        total = max(1, len(flat))
        bar = "".join(f'<i class="s-{s}" style="flex:{c}" title="{c} {NAMES[s].lower()}"></i>' for s, c in counts.items() if c)
        text = " · ".join(f"{c} {NAMES[s].lower()}" for s, c in counts.items() if c)
        return f'<div class="bar">{bar}</div><div class="cnt">{text}</div>', counts, total

    def group_html(name: str, members: list[Row]) -> str:
        """A segment's sub-heading group; a finished group folds to one line."""

        chips = "".join(chip(r) for r in members)
        if not name:
            return chips
        if all(r.state in done for r in members):
            ids = f"{members[0].id}–{members[-1].id}" if len(members) > 1 else members[0].id
            return (f'<details class="fold grp"><summary>{esc(name)} <span>{ids} · {len(members)} done</span>'
                    f'</summary>{chips}</details>')
        return f'<div class="grp"><h4>{esc(name)}</h4>{chips}</div>'

    # Board: one column per segment, in the plan's order.
    columns, seg_state = [], {}
    for s in segments:
        rows = [r for r in top if r.segment == s["key"]]
        bar, counts, total = count_bar(rows)
        finished = counts["complete"] == total
        state = "done" if finished else "paused" if s["key"] in paused else "open"
        seg_state[s["key"]] = state
        flag = {"done": "Done", "paused": "Paused", "open": ""}[state]
        if state == "done":
            listing = f'<details class="fold"><summary>Show all {total}</summary>{"".join(chip(r) for r in rows)}</details>'
        else:
            listing = "".join(group_html(name, members) for name, members in _groups(rows))
        columns.append(
            f'<section class="seg g-{state}"><header><h3><span>{s["key"]}</span> {esc(s["name"])}</h3>'
            f'{f"<em>{flag}</em>" if flag else ""}</header>'
            f'{f"<p class=aim>{inline(s["aim"])}</p>" if s["aim"] else ""}{bar}{listing}</section>')

    # Now: what is running, what comes next, what is paused, what finished recently.
    # Several segments can be open at once; the release waits for all of them.
    open_segs = [s["key"] for s in segments if seg_state[s["key"]] == "open"]
    open_segs = [k for k in open_segs if k != "R"] or open_segs
    running = [r for r in every if r.state in ("active", "unclear") and not r.children]
    ready = [r for k in open_segs for r in [
        r for r in every if r.state == "proposed" and r.segment == k and not r.children
        and all(a in by_id and by_id[a].state != "proposed" for a in r.after)][:NEXT_ROWS]]
    recent = sorted((r for r in every if r.state in done and r.date and not r.children),
                    key=lambda r: (r.date, r.line), reverse=True)[:6]
    held = [s for s in segments if seg_state[s["key"]] == "paused"]

    def mini(r: Row) -> str:
        return (f'<button class="mini s-{r.state}" data-row="{r.id}"><b>{r.id}</b> {esc(r.title)}'
                f'<span>{esc(meta(r))}</span></button>')

    def held_text(s: dict) -> str:
        left = [r for r in every if r.segment == s["key"] and r.state == "proposed" and not r.children]
        return f'<div class="note"><b>{s["key"]}</b> {esc(s["name"])}: {len(left)} proposed rows wait</div>'

    now = (
        '<div class="now">'
        f'<div><h4>In progress</h4>{"".join(mini(r) for r in running) or "<p class=none>No row is active.</p>"}</div>'
        f'<div><h4>Next{f" in {open_segs[0]}" if len(open_segs) == 1 else ""}</h4>{"".join(mini(r) for r in ready) or "<p class=none>No proposed row is ready.</p>"}</div>'
        f'<div><h4>Paused</h4>{"".join(held_text(s) for s in held) or "<p class=none>No segment is paused.</p>"}</div>'
        f'<div><h4>Recently finished</h4>{"".join(mini(r) for r in recent)}</div>'
        "</div>")

    legend = "".join(f'<span class="lg s-{s}"><i></i>{name}</span>' for s, name in STATES.items())
    details = {r.id: {"html": _markdown(_panel_lines(r), inline), "state": NAMES[r.state], "meta": meta(r),
                      "status": inline(r.status), "title": r.title, "seg": r.segment} for r in every}
    toc: list = []
    full = _markdown(src, inline, toc)
    tochtml = "".join(f'<a class="l{n}" href="#{s}">{inline(t)}</a>' for n, s, t in toc)
    data = json.dumps(details, ensure_ascii=False).replace("</", "<\\/")
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>NamiSync M2 Plan</title><style>{_CSS}</style></head>
<body><header class="hd"><h1>NamiSync M2 Plan</h1>
<p class="order">{inline(order)}</p><div class="legend">{legend}<span class="lg ride"><i></i>Rides along</span></div></header>
<main>{now}
<h2 class="bh">Checkpoints by segment</h2>
<p class="hint">Select a checkpoint for its full row.</p>
<div class="board">{''.join(columns)}</div>
<details class="full"><summary>Full plan text</summary><div class="doc"><nav>{tochtml}</nav><article>{full}</article></div></details>
</main>
<aside id="panel" hidden><div class="ph"><span id="pstate" class="badge"></span><button id="pclose" aria-label="Close">×</button></div>
<h2 id="ptitle"></h2><p id="pmeta" class="meta"></p><p id="pstatus" class="pst"></p><div id="pbody"></div>
<p><a id="pjump" href="#">Show in the full plan</a></p></aside>
<script>{{const D={data};
const P=document.getElementById('panel');
function open(id){{const d=D[id];if(!d)return;P.hidden=false;P.className='s-'+d.state.toLowerCase();
document.getElementById('pstate').textContent=d.state;document.getElementById('ptitle').textContent='M2-'+id+' '+d.title;
document.getElementById('pmeta').textContent=d.meta;document.getElementById('pstatus').innerHTML='Status: '+d.status;
document.getElementById('pbody').innerHTML=d.html;for(const li of document.querySelectorAll('#pbody > ul > li')){{const s=li.firstChild;if(!s||s.tagName!=='STRONG')continue;const dt=document.createElement('details'),sm=document.createElement('summary');sm.append(s);dt.append(sm);while(li.firstChild)dt.append(li.firstChild);li.append(dt);li.className='sec';}}document.getElementById('pjump').href='#m2-'+id.toLowerCase();
document.querySelectorAll('[data-row].on').forEach(e=>e.classList.remove('on'));
document.querySelectorAll('[data-row="'+id+'"]').forEach(e=>e.classList.add('on'));}}
document.addEventListener('click',e=>{{const b=e.target.closest('[data-row]');if(b){{open(b.dataset.row);return;}}
if(e.target.id==='pclose')P.hidden=true;if(e.target.id==='pjump'){{document.querySelector('details.full').open=true;}}}});
document.addEventListener('keydown',e=>{{if(e.key==='Escape')P.hidden=true;}});}}</script>
</body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8", newline="\n")
    missed = [f"{m.group(1)} (docs/M2_PLAN.md:{n}): it is not written '- **{m.group(1)} Title** (status)', so the board leaves it out"
              for n, line in enumerate(src, 1) if (m := ROW_LIKE.match(line)) and not ROW.match(line)]
    return out, len(every), missed + [f"M2-{r.id} (docs/M2_PLAN.md:{r.line + 1}): {r.problem}" for r in every if r.problem]


def _groups(rows: list[Row]) -> list[tuple[str, list[Row]]]:
    """Consecutive rows under one ``####`` sub-heading, in plan order."""

    out: list[tuple[str, list[Row]]] = []
    for r in rows:
        if out and out[-1][0] == r.group:
            out[-1][1].append(r)
        else:
            out.append((r.group, [r]))
    return out


def _panel_lines(r: Row) -> list[str]:
    """The row's text without its bold title and status, which the panel shows apart."""

    lead, k = [], 0
    while k < len(r.body) and r.body[k].strip() and not (k and LABEL.match(r.body[k])):
        lead.append(r.body[k].strip())
        k += 1
    text = re.sub(r"^- \*\*M2-[^*]+\*\* \([^)]*\)\.?\s*", "", " ".join(lead))
    return ([text] if text else []) + [""] + r.body[k:]


def _day(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{int(d)} {('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[int(m) - 1]}"


_CSS = """
:root{--bg:#f6f6f4;--fg:#1d1d1f;--mut:#666;--line:#deded9;--acc:#2f6fd6;--card:#fff;
--complete:#2e8b57;--active:#d98a00;--unclear:#c8372d;--proposed:#9a9aa0}
@media (prefers-color-scheme:dark){:root{--bg:#18181a;--fg:#e8e8e6;--mut:#9a9a9a;--line:#333;--acc:#7aa7ff;--card:#222225;
--complete:#4fbf80;--active:#f0a830;--unclear:#ff6f61;--proposed:#76767c}}
*{box-sizing:border-box}body{margin:0;font:15px/1.55 "Segoe UI",system-ui,sans-serif;background:var(--bg);color:var(--fg)}
a{color:var(--acc)}code{font:12.5px Consolas,monospace;background:var(--line);padding:0 4px;border-radius:3px;overflow-wrap:anywhere}
.hd,main{padding:0 clamp(14px,2.5vw,40px)}.hd{padding-top:24px}h1{margin:0 0 6px;font-size:26px}
.order{max-width:110ch;color:var(--mut);margin:0 0 10px}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:13px;color:var(--mut)}
.lg i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:5px;vertical-align:-1px;background:var(--c)}
.lg.ride i{background:none;border:2px dashed var(--mut)}
.s-complete{--c:var(--complete)}.s-active{--c:var(--active)}.s-unclear{--c:var(--unclear)}.s-proposed{--c:var(--proposed)}
.now{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin:20px 0}
.now>div{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.now h4{margin:0 0 8px;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--mut)}
.mini{display:block;width:100%;text-align:left;font:inherit;font-size:13.5px;color:inherit;background:none;border:0;border-left:4px solid var(--c);
padding:4px 8px;margin:4px 0;border-radius:3px;cursor:pointer}.mini:hover,.mini.on{background:color-mix(in srgb,var(--c) 14%,transparent)}
.mini span{display:block;color:var(--mut);font-size:12px}.none,.note{font-size:13.5px;color:var(--mut);margin:4px 0}.note b{color:var(--fg)}
.bh{margin:28px 0 4px;font-size:20px}.hint{color:var(--mut);font-size:13px;margin:0 0 12px}
.board{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,270px),1fr));gap:14px;align-items:start}
.seg{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}
.seg header{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.seg h3{margin:0;font-size:15px}.seg h3 span{color:var(--mut)}.seg em{font-style:normal;font-size:11px;font-weight:600;
padding:1px 8px;border-radius:10px;border:1px solid var(--line);color:var(--mut)}.g-paused em{color:var(--active);border-color:var(--active)}
.g-done em{color:var(--complete);border-color:var(--complete)}.g-paused{border-style:dashed}
.aim{font-size:12.5px;color:var(--mut);margin:4px 0 8px}
.bar{display:flex;height:6px;border-radius:3px;overflow:hidden;background:var(--line);margin:6px 0 2px}.bar i{background:var(--c)}
.cnt{font-size:11.5px;color:var(--mut);margin-bottom:6px}
.chip{border:1px solid var(--line);border-left:5px solid var(--c);border-radius:6px;margin:8px 0;background:color-mix(in srgb,var(--c) 7%,var(--card))}
.chip.ride{border-left-style:dashed}.chip .hit{display:block;width:100%;text-align:left;font:inherit;color:inherit;background:none;border:0;padding:7px 9px;cursor:pointer}
.chip .hit:hover,.chip .hit.on{background:color-mix(in srgb,var(--c) 16%,transparent)}
.top{display:flex;justify-content:space-between;gap:6px;font-size:13px}.badge{font-size:11px;font-weight:600;color:var(--c)}
.ttl{display:block;font-size:13.5px;font-weight:500}.meta{display:block;font-size:12px;color:var(--mut)}
.tags{display:flex;flex-wrap:wrap;gap:4px;margin-top:3px}.tag{font-style:normal;font-size:10.5px;padding:0 6px;border-radius:8px;background:var(--line);color:var(--mut)}
.tags:empty{display:none}.kids{padding:0 8px 4px 12px}.chip.small{margin:5px 0}.chip.small .hit{padding:4px 7px}.chip.small .ttl{font-size:12.5px}
.fold summary{cursor:pointer;font-size:13px;color:var(--mut);margin:4px 0}
.grp h4,.grp>summary{font-size:12px;font-weight:600;color:var(--mut);margin:10px 0 4px;letter-spacing:.02em}
.grp>summary span{font-weight:400}
.full{margin:30px 0 60px;background:var(--card);border:1px solid var(--line);border-radius:10px}
.full summary{cursor:pointer;padding:12px 16px;font-weight:600}
.doc{display:grid;grid-template-columns:minmax(180px,250px) minmax(0,1fr);gap:24px;padding:0 16px 16px}
.doc nav{position:sticky;top:10px;align-self:start;max-height:95vh;overflow:auto;font-size:13px}
.doc nav a{display:block;color:var(--mut);text-decoration:none;padding:2px 0}.doc nav a.l3{padding-left:14px}
article{max-width:100ch}article h2{margin-top:36px;border-bottom:1px solid var(--line);padding-bottom:4px}
article li:target{background:color-mix(in srgb,var(--acc) 15%,transparent);border-radius:4px}
.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}td,th{border:1px solid var(--line);padding:5px 7px;vertical-align:top;text-align:left}
aside{position:fixed;top:0;right:0;bottom:0;width:min(560px,100vw);overflow:auto;background:var(--card);border-left:4px solid var(--c);
box-shadow:-8px 0 30px rgba(0,0,0,.25);padding:14px 22px;z-index:5;font-size:14.5px}
.ph{display:flex;justify-content:space-between;align-items:center}#pclose{font-size:22px;background:none;border:0;color:var(--mut);cursor:pointer}
aside h2{margin:4px 0 2px;font-size:19px}.pst{font-size:13px;color:var(--mut)}aside ul{padding-left:20px}.sec{list-style:none;margin-left:-20px;border-top:1px solid var(--line);padding:4px 0}.sec summary{cursor:pointer;padding:2px 0}
@media (max-width:800px){.doc{grid-template-columns:1fr}.doc nav{position:static;max-height:none}}
"""
