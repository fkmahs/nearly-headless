"""Sign-ins stay fresh: a Windows scheduled job, no model, opens each of a repo's work sites in a new Chrome window
every 15 minutes, reads the window's title to tell a signed-in page from a sign-in page, closes only the window it
opened, and logs one line per run.

sites    the repo's own list of sites (name and address) and the Chrome profile they open in
switch   on registers the repo's Task Scheduler job ("nh keepfresh <repo>"), off removes it (Windows only)
run      one pass over the sites: what the job runs, or the owner by hand (nh keepfresh run <repo>)
nights   the log, one line per night: runs, skips, each site that signed out and whether it came back

The sites, the switch and the log are client data, so they stay on this laptop in the repo's Git folder: never
committed, never in the kit's public code.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from . import core, work
from .core import KitError

STATE, LOG = "nh-keepfresh.json", "nh-keepfresh.log"  # in the repo's shared Git folder
EVERY = 15                    # minutes between runs, all day: idle sign-outs happen during the working day too
NOON = 12                     # a night runs from noon to noon, so 18:00 and 03:00 are the same night
KEEP = timedelta(days=14)     # the log keeps this long
QUIET = 30                    # seconds without keyboard or mouse before a window may open: never catch typing
WAIT_QUIET = 300              # seconds a run waits for that quiet before it skips
APPEAR, LOAD = 20, 25         # seconds for the new window to appear, then for its page to land
KINDS = ("on", "off", "run", "skipped")
RESULTS = ("in", "out", "unsure")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
# A page whose title says it is a sign-in, password, one-time-code or expired-session page
SIGN_IN = re.compile(r"sign[\s-]?in|sign[\s-]?on|log[\s-]?in|log[\s-]?on|authenticat|password|verif(y|ication)|"
                     r"one[\s-]?time|two[\s-]?(factor|step)|2-step|\bmfa\b|session (has )?(expired|timed out)|"
                     r"signed out|logged out", re.I)
# Chrome's own pages when a site didn't load (otherwise the window shows the site's host or address)
NO_PAGE = re.compile(r"can.t be reached|not available|no internet|is not secure|privacy error|^new tab$|^untitled$",
                     re.I)


def task_name(repo: str) -> str:
    return f"nh keepfresh {repo}"


# --- the site list and switch -----------------------------------------------------------------------------------

def _dir(r: work.Repo) -> Path:
    return core.git_common_dir(r.top)


def state(folder: Path) -> dict:
    path = folder / STATE
    try:
        data = core.read_json(path) if path.is_file() else {}
    except KitError:
        data = {}
    data = data if isinstance(data, dict) else {}
    data.setdefault("on", False)
    data.setdefault("profile", "Default")
    data["sites"] = [x for x in data.get("sites") or [] if isinstance(x, dict) and x.get("name") and x.get("url")]
    return data


def is_on(r: work.Repo) -> bool:
    return bool(state(_dir(r))["on"])


def _url(given: str) -> str:
    url = work._clean(given)
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    work.site_host(url)  # refuses what isn't a site
    if re.search(r"[\s\"<>]", url):
        raise KitError(f"'{given}' is not a site's address")
    return url


def _profile(given: str) -> str:
    profile = work._clean(given)
    if not profile or re.search(r"[\\/\":*?<>|]", profile):
        raise KitError(f"'{given}' is not a Chrome profile folder name (e.g. Default, \"Profile 2\")")
    return profile


def site_add(r: work.Repo, url: str = "", name: str = "", profile: str = "", from_maps: bool = False) -> dict:
    """Add a site (or every site of the repo's lists' browser maps) to the repo's keep-fresh list; set the profile."""
    folder = _dir(r)
    data = state(folder)
    adding = []
    if from_maps:
        hosts = sorted({x["site"] for p in r.products() for x in work.browsers(r, p)})
        if not hosts:
            raise KitError(f"{r.name}'s lists have no browser maps yet: add each site with nh keepfresh site add "
                           f"{r.name} <address> --name <short-name>")
        adding = [(f"https://{h}/", h) for h in hosts]
    elif url:
        adding = [(_url(url), work._clean(name) or work.site_host(url))]
    elif not profile:
        raise KitError(f"Give the site's address: nh keepfresh site add {r.name} <address> [--name <short-name>]")
    names, added = {x["name"] for x in data["sites"]}, []
    for address, label in adding:
        if not NAME.match(label):
            raise KitError(f"'{label}' can't be a site's name: up to 40 letters, digits, dots, dashes or "
                           f"underscores, no spaces")
        if label in names or any(x["url"] == address for x in data["sites"]):
            continue
        data["sites"].append({"name": label, "url": address})
        names.add(label)
        added.append(label)
    if profile:
        data["profile"] = _profile(profile)
    core.write_json(folder / STATE, data)
    return {"repo": r.name, "added": added, "profile": data["profile"], "sites": data["sites"], "on": data["on"]}


def site_remove(r: work.Repo, which: str) -> dict:
    folder = _dir(r)
    data = state(folder)
    keep = [x for x in data["sites"] if which not in (x["name"], x["url"])]
    if len(keep) == len(data["sites"]):
        raise KitError(f"{r.name} keeps no site named or at '{which}': nh keepfresh site list {r.name}")
    if data["on"] and not keep:
        raise KitError(f"That is {r.name}'s last site: switch keep-fresh off first (nh keepfresh off {r.name})")
    data["sites"] = keep
    core.write_json(folder / STATE, data)
    return {"repo": r.name, "removed": which, "sites": keep}


def user_data() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data"


def chrome() -> str:
    """Chrome's program on this laptop, or "" when it isn't installed in a usual place."""
    for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        path = Path(os.environ.get(base, "")) / "Google" / "Chrome" / "Application" / "chrome.exe"
        if os.environ.get(base) and path.is_file():
            return str(path)
    return ""


def _pythonw() -> Path:
    """This Python without a console window, so a run every 15 minutes never flashes one."""
    here = Path(sys.executable)
    quiet = here.with_name("pythonw.exe")
    return quiet if quiet.is_file() else here


def task_xml(folder: Path, user: str, start: datetime, kit: Path | None = None, python: str = "") -> str:
    """The Task Scheduler job: every EVERY minutes from `start`, all day, as the signed-in user and only while they
    are logged on (it needs their desktop Chrome), on battery too, never two at once, no console window."""
    kit = kit or Path(__file__).resolve().parents[1]
    args = f'"{kit / "bin" / "nh-keepfresh.pyw"}" "{folder}"'
    about = "nearly-headless keep-fresh: opens this repo's work sites so their sign-ins stay fresh. No model."
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{escape(about)}</Description></RegistrationInfo>
  <Triggers>
    <TimeTrigger>
      <Repetition><Interval>PT{EVERY}M</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
      <StartBoundary>{start.strftime("%Y-%m-%dT%H:%M:00")}</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT{EVERY}M</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(python or str(_pythonw()))}</Command>
      <Arguments>{escape(args)}</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def _schtasks(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *argv], capture_output=True, text=True, errors="replace")


def switch(r: work.Repo, on: bool, now: datetime | None = None, windows: bool | None = None) -> dict:
    """On registers (or refreshes) the repo's Task Scheduler job, off removes it. Windows only for now."""
    now = _now(now)
    windows = sys.platform == "win32" if windows is None else windows
    folder = _dir(r)
    data = state(folder)
    name = task_name(r.name)
    if on:
        if not windows:
            raise KitError("nh keepfresh on is Windows-only for now: it registers a Windows Task Scheduler job")
        if not re.match(r"^[\w.-]+$", r.name):
            raise KitError(f"'{r.name}' can't name a scheduled job: letters, digits, dots, dashes or underscores")
        if not data["sites"]:
            raise KitError(f"{r.name} has no keep-fresh sites yet: nh keepfresh site add {r.name} <address> "
                           f"--name <short-name> (or --from-maps)")
        if not chrome():
            raise KitError("Google Chrome isn't installed in a usual place on this laptop")
        if not (user_data() / data["profile"]).is_dir():
            raise KitError(f"Chrome has no profile folder '{data['profile']}' on this laptop. Set the right one: nh "
                           f"keepfresh site add {r.name} --profile \"<folder>\" (the last part of the Profile Path "
                           f"that chrome://version shows in that profile)")
        user = "\\".join(x for x in (os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", "")) if x)
        fd, tmp = tempfile.mkstemp(suffix=".xml", prefix="nh-keepfresh-")
        os.close(fd)
        try:
            Path(tmp).write_text(task_xml(folder, user, now), encoding="utf-16")  # Task Scheduler reads UTF-16
            done = _schtasks(["/Create", "/TN", name, "/XML", tmp, "/F"])
        finally:
            Path(tmp).unlink(missing_ok=True)
        if done.returncode != 0:
            raise KitError(f"Task Scheduler refused the job: {(done.stderr or done.stdout).strip()}")
    elif windows:
        _schtasks(["/Delete", "/TN", name, "/F"])
        if _schtasks(["/Query", "/TN", name]).returncode == 0:
            raise KitError(f"Task Scheduler still has the job \"{name}\": remove it there by hand")
    changed = on or data["on"]
    if changed:
        data.update(on=on, since=now.isoformat(timespec="minutes"))
        core.write_json(folder / STATE, data)
        _write(folder, "on" if on else "off", "", now)
    return {"repo": r.name, "on": on, "changed": changed, "job": name, "every": EVERY, "profile": data["profile"],
            "sites": [x["name"] for x in data["sites"]]}


# --- one run ----------------------------------------------------------------------------------------------------

def verdict(title: str, url: str) -> str:
    """What a window's title says about a site: in (a page of the site), out (a sign-in page), unsure (no page)."""
    title = re.sub(r"\s+-\s+Google Chrome.*$", "", title or "").strip()
    host, low = work.site_host(url), title.lower()
    if not title or NO_PAGE.search(title) or low in (host, url.lower().rstrip("/")) or \
            low.startswith(("http://", "https://")):
        return "unsure"
    return "out" if SIGN_IN.search(title) else "in"


class Desktop:
    """The Windows desktop, through user32: Chrome's windows, opening one, closing one, and how long since the
    keyboard or mouse was used. Nothing here types, clicks or reads a page."""

    def __init__(self, program: str, profile: str):
        import ctypes
        from ctypes import wintypes
        self.c, self.w = ctypes, wintypes
        self.user32, self.kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self.program, self.profile = program, profile

    def windows(self) -> dict:
        """Chrome's visible top-level windows on this desktop: handle -> title."""
        c, w, found = self.c, self.w, {}

        def each(hwnd, _):
            if self.user32.IsWindowVisible(hwnd) and self._is_chrome(hwnd):
                size = self.user32.GetWindowTextLengthW(hwnd)
                text = c.create_unicode_buffer(size + 1)
                self.user32.GetWindowTextW(hwnd, text, size + 1)
                found[hwnd] = text.value
            return True

        self.user32.EnumWindows(c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)(each), 0)
        return found

    def _is_chrome(self, hwnd) -> bool:
        c, w = self.c, self.w
        kind = c.create_unicode_buffer(64)
        self.user32.GetClassNameW(hwnd, kind, 64)
        if kind.value != "Chrome_WidgetWin_1":  # Chrome's windows, and other apps built on Chromium
            return False
        pid = w.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, c.byref(pid))
        process = self.kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not process:
            return False
        try:
            path, size = c.create_unicode_buffer(1024), w.DWORD(1024)
            ok = self.kernel32.QueryFullProcessImageNameW(process, 0, path, c.byref(size))
            return bool(ok) and Path(path.value).name.lower() == "chrome.exe"
        finally:
            self.kernel32.CloseHandle(process)

    def open(self, url: str) -> None:
        subprocess.Popen([self.program, f"--profile-directory={self.profile}", "--new-window", url],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def foreground(self):
        return self.user32.GetForegroundWindow()

    def tuck(self, hwnd, back) -> None:
        """Minimize the new window without taking the keyboard, and hand the keyboard back to the window that had
        it."""
        self.user32.ShowWindow(hwnd, 7)  # SW_SHOWMINNOACTIVE
        if back:
            self.user32.SetForegroundWindow(back)

    def close(self, hwnd) -> None:
        self.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE: that window only

    def idle(self) -> float:
        """Seconds since the keyboard or mouse was last used."""
        c, w = self.c, self.w

        class LastInput(c.Structure):
            _fields_ = [("cbSize", w.UINT), ("dwTime", w.DWORD)]

        info = LastInput(c.sizeof(LastInput), 0)
        if not self.user32.GetLastInputInfo(c.byref(info)):
            return float("inf")
        return ((self.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


def _quiet(desk) -> bool:
    """Wait until nobody has typed or moved the mouse for QUIET seconds, at most WAIT_QUIET: a window that opens
    while someone types could catch their keys."""
    waited = 0.0
    while (idle := desk.idle()) < QUIET:
        if waited >= WAIT_QUIET:
            return False
        step = max(1.0, QUIET - idle)
        desk.sleep(step)
        waited += step
    return True


def check(desk, url: str) -> str:
    """Open one site in its own new window, read where it landed, close that window. Only ever closes the window it
    can tell it opened: when two windows appear at once (Chrome starting and restoring others), it leaves them."""
    before = set(desk.windows())
    back = desk.foreground()
    desk.open(url)
    new = []
    for _ in range(APPEAR):
        desk.sleep(1)
        if [h for h in desk.windows() if h not in before]:
            desk.sleep(1)  # let Chrome finish opening whatever it opens at once
            new = [h for h in desk.windows() if h not in before]
            break
    if len(new) != 1:
        return "unsure"
    hwnd = new[0]
    desk.tuck(hwnd, back)
    desk.sleep(LOAD)
    title = desk.windows().get(hwnd, "")
    desk.close(hwnd)
    return verdict(title, url)


def run(folder: Path, desk=None, now: datetime | None = None, by_hand: bool = False) -> dict:
    """One pass over the repo's sites, logged as one line: each site in, out or unsure; or why it skipped."""
    data = state(folder)
    if not (data["on"] or by_hand):
        return {"skipped": "keep-fresh is off"}  # a job left behind: nothing to log
    if not data["sites"]:
        return _skip(folder, "no sites", now)
    if desk is None:
        if sys.platform != "win32":
            raise KitError("A keep-fresh run is Windows-only for now")
        program = chrome()
        if not program:
            return _skip(folder, "Chrome not found", now)
        desk = Desktop(program, data["profile"])
    found = {}
    for site in data["sites"]:
        if not _quiet(desk):
            if not found:
                return _skip(folder, "in use", now)
            break
        found[site["name"]] = check(desk, site["url"])
    _write(folder, "run", " ".join(f"{n}={v}" for n, v in found.items()), _now(now))
    return {"results": found}


def _skip(folder: Path, why: str, now: datetime | None) -> dict:
    _write(folder, "skipped", why, _now(now))
    return {"skipped": why}


def scheduled(argv: list[str]) -> int:
    """What the Task Scheduler job runs (bin/nh-keepfresh.pyw <the repo's Git folder>). It has no window to show an
    error in, so one goes to the log."""
    folder = Path(argv[0]) if argv else None
    if folder is None or not (folder / STATE).is_file():
        return 2
    try:
        run(folder)
    except Exception as exc:  # noqa: BLE001 - the job has no window: the log is the only place to say it
        _write(folder, "skipped", f"error: {type(exc).__name__}: {exc}"[:200], _now())
        return 1
    return 0


# --- the log ----------------------------------------------------------------------------------------------------

def _now(now: datetime | None = None) -> datetime:
    return (now or datetime.now().astimezone()).replace(second=0, microsecond=0)


def night(at: datetime) -> date:
    """The night a time belongs to, by the evening it starts: 2026-12-04 03:00 is the night of 2026-12-03."""
    return (at - timedelta(hours=NOON)).date()


def _write(folder: Path, kind: str, text: str, now: datetime) -> None:
    """Append one line to the log, dropping lines older than KEEP."""
    path = folder / LOG
    kept = [line for line in _lines(path) if (e := _parse(line)) and e[0] >= now - KEEP]
    core.atomic_text(path, "".join(f"{line}\n" for line in kept)
                     + f"{now.isoformat(timespec='minutes')}\t{kind}\t{' '.join(text.split())}\n")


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


def results(text: str) -> dict:
    """A run line's per-site results: "erp=in sandbox=out" -> {"erp": "in", "sandbox": "out"}."""
    found = {}
    for word in text.split():
        name, _, value = word.partition("=")
        if name and value in RESULTS:
            found[name] = value
    return found


def entries(r: work.Repo) -> list[tuple]:
    return [e for e in map(_parse, _lines(_dir(r) / LOG)) if e]


def nights(r: work.Repo, count: int = 1) -> list[str]:
    """One line per night, newest first, for the last `count` nights with runs: runs, skips, each site that signed
    out (first seen, and whether a later run found it signed in again), each site a run couldn't tell."""
    by = {}
    for at, kind, text in entries(r):
        if kind in ("run", "skipped"):
            by.setdefault(night(at), []).append((at, kind, text))
    lines = []
    for day in sorted(by, reverse=True)[:max(1, count)]:
        rows = by[day]
        runs = [(at, results(text)) for at, kind, text in rows if kind == "run"]
        skips = [text for _, kind, text in rows if kind == "skipped"]
        said = f"night of {day.isoformat()}: {len(runs)} run{'s' if len(runs) != 1 else ''}"
        if skips:
            said += f", {len(skips)} skipped ({_why(skips)})"
        first, last, unsure = {}, {}, {}
        for at, found in runs:
            for name, value in found.items():
                if value == "out":
                    first.setdefault(name, at.strftime("%H:%M"))
                if value == "unsure":
                    unsure[name] = unsure.get(name, 0) + 1
                else:
                    last[name] = value
        if first:
            said += "; signed out: " + ", ".join(
                f"{n} at {t}" + (" (signed in again later)" if last.get(n) == "in" else "") for n, t in first.items())
        elif any(v == "in" for _, found in runs for v in found.values()):
            said += "; every site stayed signed in"
        if unsure:
            said += "; couldn't tell: " + ", ".join(f"{n} x{c}" for n, c in unsure.items())
        lines.append(said)
    return lines


def _why(skips: list[str]) -> str:
    kinds = [re.sub(r":.*", "", s) for s in skips]
    return ", ".join(f"{k} x{kinds.count(k)}" if kinds.count(k) > 1 else k for k in dict.fromkeys(kinds))


def summary(r: work.Repo) -> str:
    """The command center's line for a repo: the latest night, or that keep-fresh is on with no run yet; "" when it
    is off and has nothing to show."""
    on = is_on(r)
    last = nights(r, 1)
    if last:
        return ("Sign-ins kept fresh, " if on else "Sign-ins (now off), ") + last[0]
    return "Sign-ins kept fresh: on, no run yet" if on else ""
