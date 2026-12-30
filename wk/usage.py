"""Locate Claude Code transcripts and flag supervisor chats and builders past their compact window.

Only recent breaches count. Cache each transcript's context sizes and compactions by file size and change time.
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import core, settings, upkeep
from .core import KitError

FLAG_DAYS = 2      # a breach older than this no longer shows
CACHE_VERSION = 2
TS, IN, CR, W5, W1 = range(5)


# ---------------------------------------------------------------- where things are

def projects() -> Path:
    return upkeep.claude_dir() / "projects"


def window() -> int | None:
    """The compact window in Claude's settings, or None when it isn't set (then there is no limit to check)."""
    try:
        value = core.read_json(upkeep.claude_dir() / "settings.json").get(upkeep.WINDOW)
    except (KitError, AttributeError):
        return None
    return value if isinstance(value, int) and value > 0 else None


def app_sessions() -> list[Path]:
    """Where the Claude desktop app keeps its chats' records (each names the Claude Code session it runs)."""
    places = [Path(os.environ["APPDATA"]) / "Claude"] if os.environ.get("APPDATA") else []
    places += [Path.home() / "Library" / "Application Support" / "Claude", Path.home() / ".config" / "Claude"]
    return [p / "claude-code-sessions" for p in places if (p / "claude-code-sessions").is_dir()]


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def sessions_of(link: str, apps: list[Path] | None = None) -> set[str]:
    """The Claude Code session ids a supervisor link stands for: a desktop chat's link (local_<id>) names the app's
    chat, whose record names its session; any id in the link may also be the session itself."""
    found = set()
    for uid in UUID.findall(link or ""):
        found.add(uid.lower())
        for place in app_sessions() if apps is None else apps:
            for rec in place.glob(f"*/*/local_{uid}.json"):
                try:
                    cli = core.read_json(rec).get("cliSessionId")
                except (KitError, AttributeError):
                    continue
                if isinstance(cli, str) and cli:
                    found.add(cli.lower())
    return found


# ---------------------------------------------------------------- reading one transcript

def parse(path: Path) -> dict:
    """Context inputs by message id (one call can span several blocks) and compaction times."""
    rows, compacts = {}, []
    with open(path, "rb") as handle:
        for raw in handle:
            if b'"compact_boundary"' in raw:
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if d.get("subtype") == "compact_boundary" and d.get("timestamp"):
                    compacts.append(d["timestamp"])
                continue
            if b'"assistant"' not in raw or b'"usage"' not in raw:
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            m = d.get("message") if d.get("type") == "assistant" else None
            if not isinstance(m, dict) or not isinstance(m.get("usage"), dict):
                continue
            model, u = str(m.get("model") or ""), m["usage"]
            if not model or model.startswith("<"):  # "<synthetic>": no API call behind it
                continue
            written = int(u.get("cache_creation_input_tokens") or 0)
            split = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
            hour = int(split.get("ephemeral_1h_input_tokens") or 0)
            row = [str(d.get("timestamp") or ""), int(u.get("input_tokens") or 0),
                   int(u.get("cache_read_input_tokens") or 0), written - min(hour, written), min(hour, written)]
            key = str(m.get("id") or d.get("requestId") or d.get("uuid"))
            seen = rows.get(key)
            rows[key] = row if seen is None else seen[:IN] + [max(a, b) for a, b in zip(seen[IN:], row[IN:])]
    return {"rows": rows, "compacts": compacts}


class Records:
    """Parsed transcripts, kept in memory and in a cache file, read again only when a file's size or time changed."""

    _shared: dict[str, "Records"] = {}
    _lock = threading.Lock()

    def __init__(self, cache: Path):
        self.cache, self.files, self.lock = cache, {}, threading.Lock()
        try:
            data = core.read_json(cache) if cache.is_file() else {}
            if data.get("version") == CACHE_VERSION:
                self.files = data.get("files") or {}
        except (KitError, AttributeError):
            self.files = {}

    @classmethod
    def at(cls, cache: Path | None = None) -> "Records":
        """One per cache file in this process, so a command center keeps its parsed files between visits."""
        cache = cache or settings.path().parent / "usage-cache.json"
        with cls._lock:
            if str(cache) not in cls._shared:
                cls._shared[str(cache)] = cls(cache)
            return cls._shared[str(cache)]

    def read(self, paths: list[Path]) -> dict[str, dict]:
        with self.lock:
            out, changed = {}, False
            for p in paths:
                try:
                    st = p.stat()
                except OSError:
                    continue
                key, stamp = core.posix(p), [st.st_mtime_ns, st.st_size]
                kept = self.files.get(key)
                if not kept or kept.get("stamp") != stamp:
                    try:
                        kept = {"stamp": stamp, "data": parse(p)}
                    except OSError:
                        continue
                    self.files[key], changed = kept, True
                out[key] = kept["data"]
            if changed:
                self.files = {k: v for k, v in self.files.items() if k in out or Path(k).is_file()}  # Claude cleans up
                try:
                    core.atomic_text(self.cache, json.dumps({"version": CACHE_VERSION, "files": self.files},
                                                            separators=(",", ":")))
                except OSError:
                    pass  # the next run parses again
            return out


# ---------------------------------------------------------------- the memory flag

def _at(ts: str) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def context(row: list) -> int:
    return row[IN] + row[CR] + row[W5] + row[W1]


def breaches(data: dict, limit: int) -> list[dict]:
    """Each stretch of calls whose context went past `limit`, ended by a compaction or a call back under it: when it
    started, its last call, and the largest context in it."""
    events = sorted([(r[TS], 1, context(r)) for r in data["rows"].values()] + [(c, 0, 0) for c in data["compacts"]])
    found, cur = [], None
    for ts, is_call, size in events:
        if is_call and size > limit:
            if cur is None:
                cur = {"start": ts, "last": ts, "peak": size}
                found.append(cur)
            cur["last"], cur["peak"] = ts, max(cur["peak"], size)
        else:
            cur = None
    return found


def _label(path: Path, is_sub: bool) -> str:
    if not is_sub:
        return "supervisor chat"
    try:
        what = str(core.read_json(path.with_suffix(".meta.json")).get("description") or "")
    except (KitError, AttributeError):
        what = ""
    return f"builder \"{what}\"" if what else f"builder {path.stem}"


def memory(s: dict, repo: str, product: str, link: str, now: datetime | None = None, limit: int | None = None,
           root: Path | None = None, apps: list[Path] | None = None, records: Records | None = None) -> list[dict]:
    """A list's supervisor chat and its builders that went past the compact window in the last FLAG_DAYS: one entry
    each (the chat in plain words, how far it went, when), newest breach first."""
    limit = limit or window()
    sids = sessions_of(link, apps)
    if not limit or not sids:
        return []
    now, root = now or datetime.now(timezone.utc), root or projects()
    since = now - timedelta(days=FLAG_DAYS)
    paths = []
    for sid in sids:
        paths += list(root.glob(f"*/{sid}.jsonl")) + list(root.glob(f"*/{sid}/subagents/*.jsonl"))
    paths = [p for p in paths if p.is_file() and datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) >= since]
    if not paths:
        return []
    parsed = (records or Records.at()).read(paths)
    found = []
    for p in paths:
        recent = [b for b in breaches(parsed.get(core.posix(p)) or {"rows": {}, "compacts": []}, limit)
                  if (_at(b["last"]) or since) > since]
        if recent:
            worst = max(recent, key=lambda b: b["peak"])
            last = _at(recent[-1]["last"]).astimezone()
            found.append({"chat": _label(p, p.parent.name == "subagents"), "peak": worst["peak"], "limit": limit, "times": len(recent),
                          "last": last, "when": f"{last.day} {last:%b %H:%M}"})
    return sorted(found, key=lambda x: x["last"], reverse=True)
