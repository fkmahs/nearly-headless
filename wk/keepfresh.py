"""Sign-ins stay fresh overnight: a short scheduled run opens each work site of a repo, checks it is still signed in,
and closes the tabs it opened, so idle sign-outs don't stop the owner's chats. This module is its bookkeeping; the
browser work is the run's own (skills/supervisor/keepfresh.md).

switch   on or off per repo (off until the owner switches it on)
due      what a run checks now: each switched-on repo's sites from its lists' browser maps, grouped by browser, less
         any site already signed out everywhere tonight; or why the run skips (another chat drove Claude in Chrome
         a moment ago)
record   one run's outcome for a repo: the sites signed in, the ones signed out everywhere, or why it skipped
nights   the log, one line per night: runs, skips, and each sign-out with its time

All of it is this laptop's own state in the repo's Git folder (like the routing run's last-checked times): never
committed, so a run every 15 minutes writes no commits.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from . import core, work
from .core import KitError

STATE, LOG = "nh-keepfresh.json", "nh-keepfresh.log"  # in the repo's shared Git folder
BUSY = timedelta(minutes=10)  # another chat drove Claude in Chrome this recently: the browser is busy, skip the run
NOON = 12                     # a night runs from noon to noon, so 18:00 and 03:00 are the same night
KEEP = timedelta(days=14)     # the log keeps this long
TAIL = 256 * 1024             # bytes of a chat's transcript read to find its last browser call
NOTE_MAX = 200
CHROME = re.compile(r"claude-in-chrome", re.I)  # Claude in Chrome's tools: one browser driven at a time
KINDS = ("on", "off", "fresh", "out", "skipped", "note")


def _dir(r: work.Repo) -> Path:
    return core.git_common_dir(r.top)


def _now(now: datetime | None = None) -> datetime:
    return (now or datetime.now().astimezone()).replace(second=0, microsecond=0)


def night(at: datetime) -> date:
    """The night a time belongs to, by the evening it starts: 2026-12-04 03:00 is the night of 2026-12-03."""
    return (at - timedelta(hours=NOON)).date()


def is_on(r: work.Repo) -> bool:
    path = _dir(r) / STATE
    try:
        return bool(path.is_file() and core.read_json(path).get("on"))
    except (KitError, AttributeError):
        return False


def sites(r: work.Repo) -> list[dict]:
    """Every site in the repo's lists' browser maps, once each (the first list's browser wins), by host."""
    seen = {}
    for product in r.products():
        for x in work.browsers(r, product):
            seen.setdefault(x["site"], {"site": x["site"], "browser": x["browser"], "account": x["account"]})
    return sorted(seen.values(), key=lambda x: x["site"])


def _write(r: work.Repo, kind: str, text: str, now: datetime) -> None:
    """Append one line to the log, dropping lines older than KEEP."""
    path = _dir(r) / LOG
    with core.locked(r.top, "keep-fresh", LOG + ".lock"):
        kept = [line for line in _lines(path) if _parse(line) and _parse(line)[0] >= now - KEEP]
        core.atomic_text(path, "".join(f"{line}\n" for line in kept) + f"{now.isoformat(timespec='minutes')}\t{kind}"
                                                                         f"\t{text}\n")


def _lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def _parse(line: str):
    parts = line.split("\t", 2)
    if len(parts) != 3 or parts[1] not in KINDS:
        return None
    try:
        at = datetime.fromisoformat(parts[0])
    except ValueError:
        return None
    return (at if at.tzinfo else at.astimezone()), parts[1], parts[2]


def entries(r: work.Repo) -> list[tuple]:
    return [e for e in map(_parse, _lines(_dir(r) / LOG)) if e]


def switch(r: work.Repo, on: bool, now: datetime | None = None) -> dict:
    now = _now(now)
    if not on and not is_on(r):
        return {"repo": r.name, "on": False, "changed": False}
    if on and not sites(r):
        raise KitError(f"{r.name} has no sites in its lists' browser maps yet: record them first with "
                       f"nh browser set {r.name} <list> <site-host> \"<browser>\"")
    core.write_json(_dir(r) / STATE, {"on": on, "since": now.isoformat(timespec="minutes")})
    _write(r, "on" if on else "off", "", now)
    return {"repo": r.name, "on": on, "changed": True}


def busy(now: datetime | None = None, root: Path | None = None) -> str:
    """Another chat used Claude in Chrome within BUSY: say which project and how long ago; "" when the browser is
    free. Reads only transcripts changed within BUSY, and only their tail."""
    now = now or datetime.now().astimezone()
    if root is None:
        from . import usage
        root = usage.projects()
    since = now - BUSY
    latest, where = None, ""
    for path in root.glob("**/*.jsonl") if root.is_dir() else ():
        try:
            if datetime.fromtimestamp(path.stat().st_mtime).astimezone() < since:
                continue
            with open(path, "rb") as f:
                f.seek(max(0, f.seek(0, os.SEEK_END) - TAIL))
                lines = f.read().decode("utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if "tool_use" not in line or not CHROME.search(line):
                continue
            try:
                d = json.loads(line)
                at = datetime.fromisoformat(str(d.get("timestamp", "")).replace("Z", "+00:00"))
                blocks = (d.get("message") or {}).get("content") or []
            except (ValueError, AttributeError, TypeError):
                continue
            used = any(isinstance(b, dict) and b.get("type") == "tool_use" and CHROME.search(str(b.get("name", "")))
                       for b in blocks if isinstance(blocks, list))
            if used and at.tzinfo and at >= since and (latest is None or at > latest):
                latest, where = at, path.relative_to(root).parts[0]
    if latest is None:
        return ""
    minutes = max(0, int((now - latest).total_seconds() // 60))
    return f"another chat ({where}) used Claude in Chrome {minutes} min ago"


def _out_tonight(r: work.Repo, now: datetime) -> dict:
    """Sites recorded signed out everywhere this night, each with the time it was found."""
    found = {}
    for at, kind, text in entries(r):
        if kind == "out" and night(at) == night(now):
            for host in text.split():
                found.setdefault(host, at.strftime("%H:%M"))
        if kind == "on" and night(at) == night(now):
            found = {}  # switched on again: the owner signed in, try them all
    return found


def due(s: dict, now: datetime | None = None, root: Path | None = None) -> dict:
    """What this run checks, per switched-on repo; when the browser is busy, the run skips and every switched-on repo
    logs it."""
    now = _now(now)
    repos = []
    for name in s.get("repos") or {}:
        try:
            r = work.Repo(s, name)
            if not is_on(r):
                continue
            out = _out_tonight(r, now)
            left = [x for x in sites(r) if x["site"] not in out]
        except KitError:
            continue
        repos.append({"repo": name, "sites": left, "left_out": out, "r": r})
    result = {"now": now.isoformat(timespec="minutes"), "busy": "", "repos": repos}
    if repos:
        result["busy"] = busy(root=root)  # the browser now, to the second
        if result["busy"]:
            for x in repos:
                _write(x["r"], "skipped", f"browser busy: {result['busy']}", now)
    for x in repos:
        x.pop("r")
    return result


def _hosts(r: work.Repo, given: list[str]) -> list[str]:
    known = {x["site"] for x in sites(r)}
    hosts = [work.site_host(h) for h in given]
    unknown = [h for h in hosts if h not in known]
    if unknown:
        raise KitError(f"Not in {r.name}'s browser maps: {', '.join(unknown)}. Its sites: {', '.join(sorted(known))}")
    return hosts


def record(r: work.Repo, fresh: list[str], out: list[str], skipped: str = "", note: str = "",
           now: datetime | None = None) -> dict:
    """One run's outcome for a repo."""
    now = _now(now)
    fresh, out = _hosts(r, fresh), _hosts(r, out)
    skipped, note = work._clean(skipped), work._clean(note)
    if not (fresh or out or skipped):
        raise KitError("Record what the run found: --fresh <hosts>, --out <hosts>, or --skipped \"<why>\"")
    if skipped and (fresh or out):
        raise KitError("A skipped run checked nothing: give --skipped alone")
    for text in (skipped, note):
        if len(text) > NOTE_MAX or re.search(r"[^\s@]+@[^\s@]+\.\w", text):
            raise KitError(f"Keep it to one line of at most {NOTE_MAX} characters, with no email address")
    for kind, text in (("fresh", " ".join(fresh)), ("out", " ".join(out)), ("skipped", skipped), ("note", note)):
        if text:
            _write(r, kind, text, now)
    return {"repo": r.name, "at": now.isoformat(timespec="minutes"), "fresh": fresh, "out": out, "skipped": skipped,
            "note": note}


def nights(r: work.Repo, count: int = 1, now: datetime | None = None) -> list[str]:
    """One line per night, newest first, for the last `count` nights that have runs: runs, skips, sign-outs."""
    now = _now(now)
    by = {}
    for at, kind, text in entries(r):
        if kind in ("fresh", "out", "skipped", "note"):
            by.setdefault(night(at), []).append((at, kind, text))
    lines = []
    for day in sorted(by, reverse=True)[:max(1, count)]:
        rows = by[day]
        runs = {at for at, kind, _ in rows if kind != "note"}
        skips = [text for _, kind, text in rows if kind == "skipped"]
        outs = {}
        for at, kind, text in rows:
            if kind == "out":
                for host in text.split():
                    outs.setdefault(host, at.strftime("%H:%M"))
        said = f"night of {day.isoformat()}: {len(runs)} run{'s' if len(runs) != 1 else ''}"
        if skips:
            said += f", {len(skips)} skipped ({_why(skips)})"
        said += ("; signed out: " + ", ".join(f"{h} at {t}" for h, t in outs.items()) if outs
                 else "; every site stayed signed in" if len(skips) < len(runs) else "")
        notes = [text for _, kind, text in rows if kind == "note"]
        lines.append(said + (f"; notes: {' | '.join(dict.fromkeys(notes))}" if notes else ""))
    return lines


def _why(skips: list[str]) -> str:
    kinds = [re.sub(r":.*", "", s) for s in skips]
    return ", ".join(f"{k} x{kinds.count(k)}" if kinds.count(k) > 1 else k for k in dict.fromkeys(kinds))


def summary(r: work.Repo, now: datetime | None = None) -> str:
    """The command center's line for a repo: the latest night, or that keep-fresh is on with no run yet; "" when it
    is off and has nothing to show."""
    on = is_on(r)
    last = nights(r, 1, now)
    if last:
        return ("Sign-ins kept fresh, " if on else "Sign-ins (now off), ") + last[0]
    return "Sign-ins kept fresh: on, no run yet" if on else ""
