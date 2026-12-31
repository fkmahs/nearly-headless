"""Archive local Codex chats only when every T3 reference is archived."""
import os
import re
import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path


def _read(path, query, params=()):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(query, params).fetchall()


def _eligible(path):
    rows = _read(path, """
        SELECT json_extract(p.payload_json, '$.nativeThreadRef.nativeId'), t.archived_at, t.deleted_at
        FROM orchestration_v2_projection_provider_threads p
        LEFT JOIN orchestration_v2_projection_threads t ON t.thread_id = p.thread_id
        WHERE p.driver = 'codex'
    """)
    archived, protected = set(), set()
    for ident, stamp, deleted in rows:
        if ident is None:  # T3 may still be starting this chat.
            continue
        # Only pass plain identifiers to the Windows batch launcher.
        if not isinstance(ident, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", ident):
            raise ValueError("Invalid native ID")
        (archived if stamp and not deleted else protected).add(ident)
    if rows and not (archived or protected):
        raise ValueError("No native IDs in T3's Codex records")
    return archived - protected


def _archive(program, ident):
    try:
        subprocess.run([program, "archive", ident], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    except subprocess.TimeoutExpired:
        pass  # The database decides whether the change took effect.


def run(dry_run):
    t3 = Path.home() / ".t3/userdata/statev2.sqlite"
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve() / "state_5.sqlite"
    source = "T3"
    try:
        eligible = _eligible(t3)
        source = "Codex"
        rows = _read(codex, "SELECT id, originator, source FROM threads WHERE archived = 0")
        pending = sorted(eligible.intersection(row[0] for row in rows))
        if not pending:
            print("Nothing to archive.")
            return 0
        if dry_run:
            print(f"Would archive {len(pending)} chat{'s' if len(pending) != 1 else ''} in Codex.")
            return 0

        program = shutil.which("codex")
        if not program:
            print("Skipped: Couldn't find the Codex command.")
            return 1
        done = busy = 0
        for ident in pending:
            source = "T3"
            if ident not in _eligible(t3):
                continue
            source = "Codex"
            _archive(program, ident)
            if _read(codex, "SELECT archived FROM threads WHERE id = ?", (ident,)) == [(1,)]:
                done += 1
            else:
                busy += 1
    except (sqlite3.Error, ValueError) as exc:
        # The low byte also covers extended SQLite result codes.
        if getattr(exc, "sqlite_errorcode", 0) & 0xff in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            print(f"{source}'s records are busy. Will retry next time.")
            return 0
        print(f"Skipped: {source}'s records have changed, so the Codex clean-up can't read them.")
        return 1
    except OSError:
        print("Couldn't run the Codex command.")
        return 1

    if busy:
        print(f"Archived {done}; {busy} {'is' if busy == 1 else 'are'} still open in Codex, will retry next time.")
    else:
        print(f"Archived {done} chat{'s' if done != 1 else ''} in Codex.")
    return 0
