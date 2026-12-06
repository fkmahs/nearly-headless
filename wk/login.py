"""Each client's sign-in start addresses, on this laptop only: signins.toml beside the settings file, never committed.

    [app.netsuite]                                  # [<repo>.<site>]: the repo's name in the settings, any site name
    url = "https://example.app.netsuite.com/app/center/card.nl"   # the exact address the password manager has saved
    profile = "Profile 2"                           # the client's Chrome profile folder

`nh login <repo> <site>` opens the address in the owner's own Chrome window, in that profile, where the password
manager fills and the sign-in userscript clicks. Nothing here fills or clicks anything. The older [netsuite.logins]
table in the settings file still opens with `nh login <name>`.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from . import core
from .core import KitError

FILE = "signins.toml"
WAIT = 15  # seconds an agent waits after opening: the userscripts finish in about 5
NAME = re.compile(r"[A-Za-z0-9_-]+")
PROFILE = re.compile(r"[A-Za-z0-9 _.-]+")
HEAD = ("# Sign-in start addresses per client, for nh login <repo> <site>. Written by nh login save; never commit.\n"
        "# [<repo>.<site>] url = the exact address the password manager has saved; profile = the Chrome profile folder.\n")


def path(settings_file: Path) -> Path:
    return Path(settings_file).parent / FILE


def load(settings_file: Path) -> dict:
    """{repo: {site: {"url", "profile"}}}; {} when the file is missing."""
    where = path(settings_file)
    if not where.is_file():
        return {}
    try:
        data = tomllib.loads(where.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise KitError(f"Cannot read {core.posix(where)} ({exc}); fix or delete it, then save the addresses again")
    return {repo: {site: {"url": str(v.get("url") or ""), "profile": str(v.get("profile") or "")}
                   for site, v in sites.items() if isinstance(v, dict)}
            for repo, sites in data.items() if isinstance(sites, dict)}


def _write(settings_file: Path, saved: dict) -> None:
    lines = [HEAD]
    for repo in sorted(saved):
        for site in sorted(saved[repo]):
            e = saved[repo][site]
            lines += [f"[{repo}.{site}]", f"url = {core.toml_str(e['url'])}", f"profile = {core.toml_str(e['profile'])}",
                      ""]
    core.atomic_text(path(settings_file), "\n".join(lines))


def good_url(url: str) -> bool:
    """An https address with a host and no name or password in it."""
    try:
        u = urlsplit(str(url).strip())
        return u.scheme == "https" and bool(u.hostname) and not (u.username or u.password)
    except ValueError:
        return False


def save(s: dict, settings_file: Path, repo: str, site: str, url: str, profile: str = "") -> dict:
    """Save (or replace) one client's site. The profile may be left out once the client has one saved."""
    if repo not in (s.get("repos") or {}):
        raise KitError(f"'{repo}' is not a repo in this laptop's settings (known: "
                       f"{', '.join(sorted(s.get('repos') or {})) or 'none'}); nothing saved")
    if not NAME.fullmatch(site):
        raise KitError(f"site name '{site}' may use only letters, digits, - and _ (e.g. netsuite, netsuite-sb1, "
                       "celigo); nothing saved")
    if not good_url(url):
        raise KitError("the address must be https, with no name or password in it; nothing saved")
    saved = load(settings_file)
    sites = saved.setdefault(repo, {})
    profile = profile.strip() or next((e["profile"] for e in sites.values() if e["profile"]), "")
    if not profile:
        raise KitError(f"name {repo}'s Chrome profile folder the first time: --profile \"Profile 2\" "
                       "(chrome://version shows it as the last part of Profile Path); nothing saved")
    if not PROFILE.fullmatch(profile):
        raise KitError(f"'{profile}' is not a Chrome profile folder name (e.g. Default, Profile 2); nothing saved")
    sites[site] = {"url": url.strip(), "profile": profile}
    _write(settings_file, saved)
    return {"repo": repo, "site": site, **sites[site]}


def remove(settings_file: Path, repo: str, site: str) -> dict:
    saved = load(settings_file)
    if site not in saved.get(repo, {}):
        raise KitError(f"no sign-in address saved for {repo} {site}; nothing removed")
    gone = saved[repo].pop(site)
    if not saved[repo]:
        del saved[repo]
    _write(settings_file, saved)
    return {"repo": repo, "site": site, **gone}


def save_hint(repo: str = "<repo>", site: str = "<site>") -> str:
    return f'nh login save {repo} {site} "https://<the exact address the password manager has saved>" --profile "Profile 2"'


def find(settings_file: Path, repo: str, site: str) -> dict:
    sites = load(settings_file).get(repo, {})
    e = sites.get(site)
    if not e:
        known = f" (saved for {repo}: {', '.join(sorted(sites))})" if sites else ""
        raise KitError(f"no sign-in address saved for {repo} {site}{known}; nothing opened. Save it once: "
                       + save_hint(repo, site))
    if not good_url(e["url"]) or not PROFILE.fullmatch(e["profile"]):
        raise KitError(f"{repo} {site} in {core.posix(path(settings_file))} needs an https address and a profile; "
                       "save it again: " + save_hint(repo, site))
    return {"repo": repo, "site": site, **e}


def chrome_command(program: str, url: str, profile: str) -> list[str]:
    """Chrome's command line: a new tab at the address, in the owner's window for that profile."""
    return [program] + ([f"--profile-directory={profile}"] if profile else []) + [url]
