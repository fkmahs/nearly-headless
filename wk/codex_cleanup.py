"""Archive local Codex chats only when every T3 reference is archived."""
import os
import re
import shutil
import sqlite3
import subprocess
import tomllib
from contextlib import closing
from pathlib import Path


def _read(path, query, params=()):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(query, params).fetchall()


def _references(path):
    rows = _read(path, """
        SELECT json_extract(p.payload_json, '$.nativeThreadRef.nativeId'), t.archived_at, t.deleted_at, p.status,
               CASE WHEN s.status = 'completed' AND s.completed_at IS NOT NULL AND p.status = 'idle'
                     AND json_extract(t.payload_json, '$.settledOverride') = 'settled'
                    THEN json_extract(parent.payload_json, '$.nativeThreadRef.nativeId') END
        FROM orchestration_v2_projection_provider_threads p
        LEFT JOIN orchestration_v2_projection_threads t ON t.thread_id = p.thread_id
        LEFT JOIN orchestration_v2_projection_subagents s ON s.child_thread_id = t.thread_id
        LEFT JOIN orchestration_v2_projection_provider_threads parent
          ON parent.thread_id = s.thread_id AND parent.driver = 'codex'
        WHERE p.driver = 'codex'
    """)
    archived = set()
    helpers = {}
    for ident, stamp, deleted, status, parent in rows:
        if ident is None:  # T3 may still be starting this chat.
            continue
        # Only pass plain identifiers to the Windows batch launcher.
        if not isinstance(ident, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", ident):
            raise ValueError("Invalid native ID")
        if stamp and not deleted and status != "active":
            archived.add(ident)
        else:
            helpers.setdefault(ident, set()).add(parent if not deleted else None)
    if rows and not (archived or helpers):
        raise ValueError("No native IDs in T3's Codex records")
    return archived - helpers.keys(), helpers


def _plan(path, eligible, helpers):
    # Codex follows spawn edges even through archived intermediates, not attachment links.
    rows = _read(path, """
        SELECT t.id, t.archived, e.parent_thread_id
        FROM threads t LEFT JOIN thread_spawn_edges e ON e.child_thread_id = t.id
        UNION ALL
        SELECT child_thread_id, NULL, parent_thread_id FROM thread_spawn_edges
        WHERE NOT EXISTS (SELECT 1 FROM threads WHERE id = child_thread_id)
    """)
    pending = set()
    parents = {}
    unsafe = set()
    for ident, archived, parent in rows:
        if parent:
            parents[ident] = parent
        if archived == 0 and ident in eligible:
            pending.add(ident)
        elif parent and archived != 1 and (archived is None or helpers.get(ident) != {parent}):
            unsafe.add(ident)

    # Walk up from every unsafe chat, including through closed or finished helpers.
    held = set()
    while unsafe:
        parent = parents.get(unsafe.pop())
        if parent and parent not in held:
            held.add(parent)
            unsafe.add(parent)
    return pending - held, pending & held


def _archive(program, ident):
    try:
        subprocess.run([program, "archive", ident], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    except subprocess.TimeoutExpired:
        pass  # The database decides whether the change took effect.


def run(dry_run):
    t3 = Path.home() / ".t3/userdata/statev2.sqlite"
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve() / "state_5.sqlite"
    config = codex.with_name("config.toml")
    try:
        if config.exists() and "sqlite_home" in tomllib.loads(config.read_text(encoding="utf-8")):
            print("Skipped: Codex uses a custom database location.")
            return 1
    except (OSError, ValueError):
        print("Skipped: Couldn't read the Codex configuration.")
        return 1

    done = busy = 0
    source = "T3"
    try:
        refs = _references(t3)
        source = "Codex"
        pending, held = _plan(codex, *refs)
        if not pending and not held:
            print("Nothing to archive.")
            return 0
        program = None
        for ident in sorted(pending):
            if dry_run:
                done += 1
                continue
            if not program:
                program = shutil.which("codex")
                if not program:
                    print("Skipped: Couldn't find the Codex command.")
                    return 1
            source = "T3"
            refs = _references(t3)
            source = "Codex"
            ready, blocked = _plan(codex, *refs)
            if ident in blocked:
                held.add(ident)
            if ident in ready:
                _archive(program, ident)
            # An earlier parent may already have archived this candidate.
            if _read(codex, "SELECT archived FROM threads WHERE id = ?", (ident,)) == [(1,)]:
                done += 1
            elif ident in ready:
                busy += 1
    except (sqlite3.Error, ValueError, OSError) as exc:
        if done:
            print(f"Archived {done} chat{'s' if done != 1 else ''} in Codex.", end=" ")
        if isinstance(exc, OSError):
            print("Couldn't run the Codex command.")
            return 1
        # The low byte also covers extended SQLite result codes.
        if getattr(exc, "sqlite_errorcode", 0) & 0xff in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            print(f"{source}'s records are busy. Will retry next time.")
            return 0
        print(("Stopped: " if done else "Skipped: ") + f"{source}'s records have changed, so the Codex clean-up can't read them.")
        return 1

    verb = "Would archive" if dry_run else "Archived"
    if busy:
        line = f"Archived {done}; {busy} {'is' if busy == 1 else 'are'} still open in Codex, will retry next time."
    else:
        line = f"{verb} {done} chat{'s' if done != 1 else ''} in Codex."
    if held:
        line += f" Skipped {len(held)} because linked chats are still open. Will retry next time."
    print(line)
    return 0
