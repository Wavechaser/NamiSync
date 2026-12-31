"""History page: how NamiSync developed, from the changelog, Git and sessions.

Generated from the checkout: CHANGELOG tasks, commits per day, tracked line
growth and per-area commit activity. Curated in ``history.json``: the
prototype's commit counts, key decisions, era summaries, Git events and the
page's lede. Session titles are optional and read from this machine's Claude
Code transcripts; they never enter the repository.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re

from ._common import HERE, PageError, git

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
GROWTH_START = date(2026, 7, 15)
GROWTH_CACHE = Path("build/pages/cache/growth.json")
GROWTH_PATHS = ("namisync", "tests", "docs", "tools")
_NUMBERS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
            "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen")
_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")

# Owning areas for the per-area waterfall; the first match wins.
LANES = (
    ("core", "Core contracts", r"^namisync/core/"),
    ("scanner", "Scanner", r"^namisync/modules/scanner"),
    ("planner", "Planner", r"^namisync/modules/planner"),
    ("preflight", "Preflight", r"^namisync/modules/preflight"),
    ("executor", "Executor", r"^namisync/modules/executor"),
    ("verifier", "Verifier", r"^namisync/modules/verifier"),
    ("dispatcher", "Dispatcher", r"^namisync/dispatcher/"),
    ("db", "Database", r"^namisync/db/"),
    ("workflows", "Workflows", r"^namisync/workflows/"),
    ("service", "Service & task lifecycle", r"^namisync/interfaces/(service|task_|session_observer|command_ingress|ui_state)"),
    ("cli", "CLI & launcher", r"^namisync/(interfaces/(cli|launcher)|__main__|__init__|version|interfaces/__init__|modules/__init__)"),
    ("bridge", "Bridge & desktop host", r"^namisync/interfaces/web/[^/]+\.py$"),
    ("ui", "Web UI", r"^(namisync/interfaces/(web/assets/|branding/)|ui_mockup/)"),
    ("tests", "Tests", r"^tests/"),
    ("tools", "Tools & packaging", r"^(tools/|pyproject\.toml|\.github/|requirements|uv\.lock|\.gitignore|\.gitattributes|LICENSE|\.claude/|conftest)"),
    ("docs", "Subject docs", r"^(docs/(?!HANDOFF|M\d|BUGS|obsolete|procedures)|README)"),
    ("plans", "Plans, handoff & records", r"^(docs/(HANDOFF|M\d|BUGS|obsolete|procedures)|CHANGELOG|AGENTS|CLAUDE|SIMPLIFICATION|evidence/)"),
)


def changelog(root: Path) -> dict:
    """Dated tasks and milestone/phase summaries from CHANGELOG.md."""

    tasks, ms_text, ph_text = [], {}, {}
    ms = ph = cur = pending = None
    gap = False
    for line in (root / "CHANGELOG.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            ms, ph, cur, pending = line[3:].strip(), None, None, ("ms", line[3:].strip())
            continue
        if line.startswith("### "):
            ph, cur, pending = line[4:].strip(), None, ("ph", line[4:].strip())
            continue
        m = re.match(r"#### (.+?) \((\d{4}-\d\d-\d\d)(?: – (\d{4}-\d\d-\d\d))?\)$", line)
        if m:
            cur = {"m": ms, "p": ph, "t": m.group(1), "s": m.group(2), "e": m.group(3) or m.group(2), "b": []}
            tasks.append(cur)
            pending = None
            continue
        if pending and line.strip() and not line.startswith("-"):
            target = ms_text if pending[0] == "ms" else ph_text
            target[pending[1]] = (target.get(pending[1], "") + " " + line.strip()).strip()
            continue
        if cur is None:
            continue
        if not line.strip():
            gap = True
            continue
        if line.startswith("- "):
            cur["b"].append(line[2:].strip())
        elif line.startswith("  ") and cur["b"]:
            text = line.strip()
            if text.startswith("- "):
                cur["b"].append("· " + text[2:])
            else:
                cur["b"][-1] += " " + text
        elif gap or not cur["b"]:  # An outcome written as paragraphs reads as one point each.
            cur["b"].append(line.strip())
        else:
            cur["b"][-1] += " " + line.strip()
        gap = False
    if not tasks:
        raise PageError("CHANGELOG.md has no dated #### tasks")
    return {"tasks": tasks, "ms": ms_text, "ph": ph_text}


def commits_per_day(root: Path) -> dict[str, int]:
    return dict(Counter(git(root, "log", "--format=%ad", "--date=short").split()))


def growth(root: Path) -> list[dict]:
    """Inserted lines per top-level folder for each day of HEAD's history.

    Sizes are cached by commit in ``build/pages/cache/growth.json``: a commit's
    tree never changes, so only days with new commits are counted again.
    """

    cache_file = root / GROWTH_CACHE
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    end = date.fromisoformat(git(root, "log", "-1", "--format=%cs").strip())
    # One log read instead of a rev-list per day: a day's commit is the first in
    # log order committed by 23:59 local time, as ``rev-list -1 --before`` picks.
    log = [(int(t), h) for h, t in (line.split() for line in git(root, "log", "--format=%H %ct", "HEAD").splitlines())]
    rows, used, d = [], {}, GROWTH_START
    while d <= end:
        cutoff = datetime(d.year, d.month, d.day, 23, 59).timestamp()
        commit = next((h for t, h in log if t <= cutoff), None)
        if commit:
            sizes = cache.get(commit)
            if not isinstance(sizes, dict) or set(sizes) != set(GROWTH_PATHS):
                sizes = {}
                for path in GROWTH_PATHS:
                    stat = git(root, "diff", "--shortstat", EMPTY_TREE, commit, "--", path)
                    m = re.search(r"(\d+) insertion", stat)
                    sizes[path] = int(m.group(1)) if m else 0
            used[commit] = sizes
            rows.append({"date": d.isoformat(), **sizes})
        d += timedelta(days=1)
    if used != cache:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(used, indent=0), encoding="utf-8")
    return rows


def area_activity(root: Path) -> dict:
    """Per-commit added and removed lines by owning area, for the waterfall."""

    rx = [(key, re.compile(pattern)) for key, _, pattern in LANES]
    out = git(root, "log", "--no-merges", "--numstat", "--format=@@%h\t%ad\t%s", "--date=short")
    commits, cur = [], None
    for line in out.splitlines():
        if line.startswith("@@"):
            h, d, s = line[2:].split("\t", 2)
            cur = [h, d, s, {}]
            commits.append(cur)
            continue
        if not line.strip() or cur is None:
            continue
        added, removed, path = line.split("\t", 2)
        if "=>" in path:
            path = re.sub(r"\{([^}]*) => ([^}]*)\}", r"\2", path).split(" => ")[-1]
        plus, minus = (int(added) if added != "-" else 0), (int(removed) if removed != "-" else 0)
        for key, r in rx:
            if r.search(path):
                pair = cur[3].setdefault(key, [0, 0])
                pair[0] += plus
                pair[1] += minus
                break
    return {"lanes": [[key, name] for key, name, _ in LANES], "commits": commits}


def transcripts_dir(root: Path) -> Path:
    """Where Claude Code keeps this checkout's session transcripts."""

    return Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(root))


def sessions(folder: Path | None) -> list[dict]:
    """Named Claude Code sessions with their last activity date, oldest first.

    Side chats are left out, and forks that share a title count once, at their
    latest activity. A missing folder yields no sessions.
    """

    if folder is None or not folder.is_dir():
        return []
    latest: dict[str, str] = {}
    for path in folder.glob("*.jsonl"):
        title = last = None
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"custom-title"' not in line and '"timestamp"' not in line:
                    continue
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if record.get("type") == "custom-title":
                    title = record.get("customTitle")
                if isinstance(record.get("timestamp"), str):
                    last = record["timestamp"][:10]
        if not title or not last or title == "Side chat" or title.startswith("btw:"):
            continue
        latest[title] = max(latest.get(title, ""), last)
    return sorted(({"t": t, "d": d} for t, d in latest.items()), key=lambda s: (s["d"], s["t"]))


def _weeks_word(first: str, last: str) -> str:
    weeks = round((date.fromisoformat(last) - date.fromisoformat(first)).days / 7)
    if weeks < len(_NUMBERS):
        return _NUMBERS[weeks]
    if weeks < 100:
        tens, ones = divmod(weeks, 10)
        word = _TENS[tens - 2]
        return f"{word}-{_NUMBERS[ones]}" if ones else word
    return str(weeks)


def collect(root: Path, *, transcripts: Path | None = None) -> dict:
    """Return the page data for the checkout at ``root``."""

    curated = json.loads((HERE / "history.json").read_text(encoding="utf-8"))
    log = changelog(root)
    per_day = commits_per_day(root)
    days = sorted(per_day)
    branch = git(root, "branch", "--show-current").strip() or "a detached HEAD"
    proto = curated["proto"]
    text = dict(curated["text"])
    text["title"] = f"NamiSync: one prototype week, then {_weeks_word(days[0], days[-1])} weeks of rebuild"
    text["protoDays"], text["protoCommits"] = proto["days"], proto["commits"]
    text["sources"] = (
        f"Sources: `CHANGELOG.md` ({len(log['tasks'])} dated tasks, verbatim), `git log` on `{branch}`, "
        f"the prototype repository ({proto['commits']} commits, curated in `tools/pages/history.json`) and Claude Code "
        "session titles in this project. Session ticks sit at each session's last activity, so long sessions appear late; "
        "decision markers use the dates the sessions themselves record. Line counts include tests' JSON fixtures and web "
        "assets, and are not a measure of effort."
    )
    # The latest era is still open: it runs to the last commit, whatever end it was curated with.
    eras = [dict(e) for e in curated["eras"]]
    dated = [e for e in eras if e.get("e")]
    if dated:
        latest = max(dated, key=lambda e: e["e"])
        latest["e"] = max(latest["e"], days[-1])
    return {
        **log,
        "commits": per_day,
        "proto": proto["perDay"],
        "growth": growth(root),
        "sessions": sessions(transcripts),
        "dec": curated["decisions"],
        "eras": eras,
        "mod": area_activity(root),
        "text": text,
    }
