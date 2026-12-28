"""CI cost guard: checks a repo's GitHub workflows against the nearly-headless template (templates/tests.yml).

CI minutes are a shared, capped budget. A workflow should run on PRs and pushes to the base branch only, skip
draft PRs, cancel superseded runs, cap its runtime, and ignore `.work/` so recording work never runs CI. A schedule is
allowed only for a small check: at most once a day, with every job capped at SCHEDULED_MINUTES (the daily privacy
sweep, say).
"""

from __future__ import annotations

import re
from pathlib import Path

SCHEDULED_MINUTES = 5  # a scheduled workflow's jobs each stop within this many minutes


def cheap_schedule(text: str) -> bool:
    """Every cron runs at most once a day (a fixed minute and hour) and every job has a timeout of SCHEDULED_MINUTES
    or less."""
    crons = re.findall(r"cron\s*:\s*['\"]([^'\"]+)['\"]", text)
    caps = [int(m) for m in re.findall(r"timeout-minutes\s*:\s*(\d+)", text)]
    jobs = len(re.findall(r"^\s*runs-on\s*:", text, re.M))
    daily = all(len(c.split()) == 5 and c.split()[0].isdigit() and c.split()[1].isdigit() for c in crons)
    return bool(crons) and daily and len(caps) >= jobs and all(m <= SCHEDULED_MINUTES for m in caps)


_KEY = re.compile(r"""(["']?)([\w.-]+)\1:(?:\s+(.*))?""")
EVERY_MD = {"**.md", "**/*.md"}  # the paths-ignore patterns that cover every markdown file


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _keys(lines: list[str]) -> dict:
    """{key: (the value on its line, the lines under it)} of one YAML block; ValueError for a form it doesn't know."""
    out, key = {}, None
    for line in lines:
        text, deep = line.strip(), _indent(line) - _indent(lines[0])
        if deep > 0 or (text.startswith("- ") and key):
            out[key][1].append(line)
            continue
        m = _KEY.fullmatch(text)
        if deep < 0 or not m or m[2] in out:
            raise ValueError(text)
        key = m[2]
        out[key] = ((m[3] or "").strip(), [])
    return out


def _items(value: tuple) -> list[str]:
    """A YAML list of plain or quoted words, on one line or one per line; ValueError for any other form."""
    inline, under = value
    if inline and not under and inline[0] == "[" and inline[-1] == "]":
        found = [x.strip() for x in inline[1:-1].split(",") if x.strip()]
    elif under and not inline and all(x.strip().startswith("- ") for x in under):
        found = [x.strip()[2:].strip() for x in under]
    else:
        raise ValueError(inline)
    words = [m[2] for x in found if (m := re.fullmatch(r"""(["']?)([^"'\[\]{}&]+)\1""", x))]
    if len(words) != len(found):
        raise ValueError(inline)
    return words


def skips_markdown(text: str) -> bool | None:
    """Whether a workflow skips a PR that changes only markdown: True when every way it runs on a PR's commits ignores
    all .md files, False when one doesn't, None when it never runs on them. ValueError when its `on:` can't be read
    for sure (this reads only the plain forms, with no YAML library)."""
    lines = [x for x in (re.sub(r"(^|\s)#.*$", "", y).rstrip() for y in text.splitlines()) if x.strip()]
    if any("\t" in x for x in lines):
        raise ValueError("a tab")
    starts = [i for i, x in enumerate(lines) if re.match(r"""(["']?)on\1\s*:""", x)]
    if len(starts) != 1:
        raise ValueError("no single on:")
    end = next((i for i in range(starts[0] + 1, len(lines)) if lines[i][0] not in " -"), len(lines))
    inline, under = _keys(lines[starts[0]:end])["on"]
    if inline or under[:1] and under[0].strip().startswith("- "):  # events with no filter of their own
        events = _items((inline, under)) if under or inline[:1] == "[" else [inline]
        if not all(re.fullmatch(r"\w+", e) for e in events):
            raise ValueError(inline)
        return False if {"pull_request", "pull_request_target", "push"} & set(events) else None
    found = []
    for event, (value, body) in _keys(under).items():
        if event not in ("pull_request", "pull_request_target", "push"):
            continue
        if value:
            raise ValueError(value)
        keys = _keys(body)
        if event == "push":  # one kept to named branches, or to tags, never runs on a PR's branch
            if "branches" in keys and not any(set(b) & set("*?+!") for b in _items(keys["branches"])):
                continue
            if "tags" in keys and not {"branches", "branches-ignore"} & set(keys):
                continue
        ignored = _items(keys["paths-ignore"]) if "paths-ignore" in keys else []
        found.append(bool(EVERY_MD & set(ignored)) and not any(p.startswith("!") for p in ignored))
    return all(found) if found else None


def check(repo: Path) -> list[dict]:
    issues = []
    for wf in sorted((repo / ".github" / "workflows").glob("*.y*ml")):
        text = wf.read_text(encoding="utf-8", errors="replace")
        name = wf.name
        if re.search(r"""['"]\*\*['"]""", text) and "branches" in text:
            issues.append({"workflow": name, "problem": "runs on pushes to every branch"})
        if re.search(r"^\s*schedule\s*:", text, re.M) and not cheap_schedule(text):
            issues.append({"workflow": name, "problem": "runs on a schedule"})
        if "concurrency:" not in text:
            issues.append({"workflow": name, "problem": "no concurrency group: superseded runs keep spending"})
        if "timeout-minutes" not in text:
            issues.append({"workflow": name, "problem": "no timeout-minutes"})
        if re.search(r"^\s*push\s*:", text, re.M) and ".work/" not in text:
            issues.append({"workflow": name, "problem": "pushes that only record work (.work/) run CI"})
        if "pull_request" in text and "draft" not in text:
            issues.append({"workflow": name, "problem": "draft PRs run CI"})
    return issues
