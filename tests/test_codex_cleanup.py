"""Exercise the CLI with two disposable stores and a local Codex stand-in."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from functools import partial
from pathlib import Path
from unittest.mock import patch

from wk import cli


class Cleanup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="cleanup test ")
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.t3 = home / ".t3/userdata/statev2.sqlite"
        self.t3.parent.mkdir(parents=True)
        self.codex = home / "state_5.sqlite"
        self.calls = home / "calls"
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.enterContext(patch.dict(os.environ, CODEX_HOME=str(home)))
        with closing(sqlite3.connect(self.t3)) as db:
            db.executescript("""
                CREATE TABLE orchestration_v2_projection_threads(thread_id, archived_at, deleted_at);
                CREATE TABLE orchestration_v2_projection_provider_threads(thread_id, driver, payload_json);
            """)
        with closing(sqlite3.connect(self.codex)) as db:
            db.execute("CREATE TABLE threads(id, archived, originator, source)")
        script = home / "fake.py"
        script.write_text("""
import sqlite3, sys
from pathlib import Path
home = Path(__file__).parent
action, ident = sys.argv[1:]
assert action == "archive" and sys.stdin.read() == ""
with (home / "calls").open("a") as log:
    print(ident, file=log)
print("launcher output")
if ident == "locked":
    sys.exit(1)
if ident != "unchanged":
    with sqlite3.connect(home / "state_5.sqlite") as db:
        db.execute("UPDATE threads SET archived = 1 WHERE id = ?", (ident,))
""")
        launcher = home / ("codex.cmd" if os.name == "nt" else "codex")
        prefix, args = ("@echo off", "%*") if os.name == "nt" else ("#!/bin/sh", '"$@"')
        launcher.write_text(f'{prefix}\n"{sys.executable}" "{script}" {args}\n')
        launcher.chmod(0o755)
        self.enterContext(patch("wk.codex_cleanup.shutil.which", return_value=str(launcher)))

    def chat(self, ident, stamp="today", driver="codex", archived=0, deleted=None):
        with closing(sqlite3.connect(self.t3)) as db, db:
            key = db.execute("SELECT count(*) FROM orchestration_v2_projection_threads").fetchone()[0]
            db.execute("INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, ?)", (key, stamp, deleted))
            payload = json.dumps({"nativeThreadRef": {"nativeId": ident}})
            if driver:
                db.execute("INSERT INTO orchestration_v2_projection_provider_threads VALUES (?, ?, ?)",
                           (key, driver, payload))
        with closing(sqlite3.connect(self.codex)) as db, db:
            db.execute("INSERT INTO threads SELECT ?, ?, '', '' WHERE NOT EXISTS (SELECT 1 FROM threads WHERE id=?)",
                       (ident, archived, ident))

    def check_line(self, expected, *args, status=0):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli.main(["codex-cleanup", *args]), status)
        self.assertEqual(output.getvalue(), expected + "\n")

    def test_only_archived_in_every_reference(self):
        self.chat("eligible")
        self.chat("eligible")
        self.chat("shared")
        self.chat("shared", None)
        self.chat("open", None)
        self.chat("settled", None)
        self.chat("running", None)
        self.chat("other", driver="other")
        self.chat("native", driver=None)
        self.chat("already", archived=1)
        self.chat("deleted", stamp=None, deleted="today")
        self.check_line("Archived 1 chat in Codex.")
        self.assertEqual(self.calls.read_text().splitlines(), ["eligible"])
        self.check_line("Nothing to archive.")

    def test_locked_and_unconfirmed_are_retried(self):
        for ident in ("locked", "unchanged", "works"):
            self.chat(ident)
        self.check_line("Archived 1; 2 are still open in Codex, will retry next time.")
        self.check_line("Archived 0; 2 are still open in Codex, will retry next time.")

    def test_dry_run(self):
        self.chat("preview")
        self.check_line("Would archive 1 chat in Codex.", "--dry-run")
        self.assertFalse(self.calls.exists())

    def test_starting_chat_does_not_block_an_archive(self):
        self.chat(None, stamp=None)
        self.chat("eligible")
        self.check_line("Archived 1 chat in Codex.")
        self.assertEqual(self.calls.read_text().splitlines(), ["eligible"])

    def test_no_native_ids_in_codex_rows(self):
        self.check_line("Nothing to archive.")
        self.chat(None)
        self.check_line("Skipped: T3's records have changed, so the Codex clean-up can't read them.", status=1)
        self.assertFalse(self.calls.exists())

    def test_busy_database_waits_for_next_run(self):
        self.chat("eligible")
        for source, path in (("T3", self.t3), ("Codex", self.codex)):
            with closing(sqlite3.connect(path)) as db:
                db.execute("BEGIN EXCLUSIVE")
                with patch("sqlite3.connect", partial(sqlite3.connect, timeout=0)):
                    self.check_line(f"{source}'s records are busy. Will retry next time.")
        self.assertFalse(self.calls.exists())

    def test_changed_records(self):
        self.chat("eligible")
        for source, path, table in (("Codex", self.codex, "threads"),
                                    ("T3", self.t3, "orchestration_v2_projection_threads")):
            with closing(sqlite3.connect(path)) as db:
                db.execute(f"ALTER TABLE {table} RENAME TO old")
            self.check_line(f"Skipped: {source}'s records have changed, so the Codex clean-up can't read them.",
                            status=1)
        self.assertFalse(self.calls.exists())
