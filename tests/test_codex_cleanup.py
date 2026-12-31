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
                CREATE TABLE orchestration_v2_projection_threads(thread_id, archived_at, deleted_at, payload_json);
                CREATE TABLE orchestration_v2_projection_subagents(thread_id, child_thread_id, status, completed_at);
                CREATE TABLE orchestration_v2_projection_provider_threads(thread_id, driver, payload_json, status);
            """)
        with closing(sqlite3.connect(self.codex)) as db:
            db.execute("CREATE TABLE threads(id, archived)")
            db.execute("CREATE TABLE thread_spawn_edges(parent_thread_id, child_thread_id)")
        script = home / "fake.py"
        script.write_text('''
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
        db.execute("""WITH RECURSIVE family(id) AS (
            SELECT ? UNION SELECT child_thread_id FROM thread_spawn_edges JOIN family ON parent_thread_id=id
        ) UPDATE threads SET archived = 1 WHERE id IN family""", (ident,))
''')
        launcher = home / ("codex.cmd" if os.name == "nt" else "codex")
        prefix, args = ("@echo off", "%*") if os.name == "nt" else ("#!/bin/sh", '"$@"')
        launcher.write_text(f'{prefix}\n"{sys.executable}" "{script}" {args}\n')
        launcher.chmod(0o755)
        self.enterContext(patch("wk.codex_cleanup.shutil.which", return_value=str(launcher)))

    def chat(self, ident, stamp="today", driver="codex", archived=0, deleted=None, status="idle"):
        with closing(sqlite3.connect(self.t3)) as db, db:
            key = db.execute("SELECT count(*) FROM orchestration_v2_projection_threads").fetchone()[0]
            db.execute("INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, ?, ?)",
                       (key, stamp, deleted, json.dumps({"settledOverride": "settled"})))
            payload = json.dumps({"nativeThreadRef": {"nativeId": ident}})
            if driver:
                db.execute("INSERT INTO orchestration_v2_projection_provider_threads VALUES (?, ?, ?, ?)",
                           (key, driver, payload, status))
        with closing(sqlite3.connect(self.codex)) as db, db:
            db.execute("INSERT INTO threads SELECT ?, ? WHERE NOT EXISTS (SELECT 1 FROM threads WHERE id=?)",
                       (ident, archived, ident))

        return key

    def link(self, parent, child, helper=None, driver="codex"):
        key = self.chat(child, stamp=None, driver=driver)
        with closing(sqlite3.connect(self.codex)) as db, db:
            db.execute("INSERT INTO thread_spawn_edges VALUES (?, ?)", (parent, child))
        if helper:
            with closing(sqlite3.connect(self.t3)) as db, db:
                db.execute("""INSERT INTO orchestration_v2_projection_subagents
                              SELECT thread_id, ?, ?, ? FROM orchestration_v2_projection_provider_threads
                              WHERE json_extract(payload_json, '$.nativeThreadRef.nativeId') = ?""",
                           (key, helper, "today" if helper == "completed" else None, parent))

    def check_held(self):
        tail = " 0 chats in Codex. Skipped 1 because linked chats are still open. Will retry next time."
        self.check_line("Would archive" + tail, "--dry-run")
        self.check_line("Archived" + tail)
        self.assertFalse(self.calls.exists())

    def test_finished_helper_goes_with_parent(self):
        self.chat("parent")
        self.link("parent", "helper", "completed")
        self.check_line("Would archive 1 chat in Codex.", "--dry-run")
        self.check_line("Archived 1 chat in Codex.")
        self.assertEqual(self.calls.read_text().splitlines(), ["parent"])
        with closing(sqlite3.connect(self.codex)) as db:
            self.assertEqual(db.execute("SELECT sum(archived) FROM threads").fetchone(), (2,))

    def test_active_archived_chat_stays_open(self):
        self.chat("active", status="active")
        self.check_line("Nothing to archive.")
        self.assertFalse(self.calls.exists())

    def test_active_archived_helper_holds_parent(self):
        self.chat("parent")
        self.link("parent", "helper", "completed")
        with closing(sqlite3.connect(self.t3)) as db, db:
            db.execute("UPDATE orchestration_v2_projection_threads SET archived_at = 'today'")
            db.execute("""UPDATE orchestration_v2_projection_provider_threads SET status = 'active'
                          WHERE thread_id IN (SELECT child_thread_id FROM orchestration_v2_projection_subagents)""")
        self.check_held()

    def test_custom_database_location_skips_cleanup(self):
        self.chat("eligible")
        self.codex.with_name("config.toml").write_text('sqlite_home = "elsewhere"')
        self.check_line("Skipped: Codex uses a custom database location.", status=1)
        self.assertFalse(self.calls.exists())

    def test_partial_progress_survives_command_failure(self):
        self.chat("first")
        self.chat("second")
        from wk.codex_cleanup import _archive

        def interrupt(program, ident):
            if ident == "second":
                raise OSError
            _archive(program, ident)

        with patch("wk.codex_cleanup._archive", side_effect=interrupt):
            self.check_line("Archived 1 chat in Codex. Couldn't run the Codex command.", status=1)

    def test_working_helper_holds_parent(self):
        self.chat("parent")
        self.link("parent", "helper", "running")
        self.check_held()

    def test_separate_settled_chat_holds_parent(self):
        self.chat("parent")
        self.link("parent", "separate")
        self.check_held()

    def test_grandchild_holds_parent(self):
        self.chat("parent")
        self.link("parent", "helper", "completed")
        self.link("helper", "working", "running")
        self.check_held()

    def test_unknown_chat_holds_parent(self):
        self.chat("parent")
        self.link("parent", "unknown", driver=None)
        self.check_held()

    def test_link_added_before_archive(self):
        self.chat("parent")
        def add_link(program):
            self.link("parent", "new", driver=None)
            return "unused"
        with patch("wk.codex_cleanup.shutil.which", side_effect=add_link):
            self.check_line("Archived 0 chats in Codex. Skipped 1 because linked chats are still open. "
                            "Will retry next time.")
        self.assertFalse(self.calls.exists())

    def test_two_eligible_chats_counted_once_each(self):
        self.chat("first")
        self.chat("second")
        with closing(sqlite3.connect(self.codex)) as db, db:
            db.execute("INSERT INTO thread_spawn_edges VALUES ('first', 'second')")
        self.check_line("Would archive 2 chats in Codex.", "--dry-run")
        self.check_line("Archived 2 chats in Codex.")
        self.assertEqual(self.calls.read_text().splitlines(), ["first"])

    def test_missing_links_stop_cleanup(self):
        self.chat("parent")
        with closing(sqlite3.connect(self.codex)) as db:
            db.execute("ALTER TABLE thread_spawn_edges RENAME TO old")
        self.check_line("Skipped: Codex's records have changed, so the Codex clean-up can't read them.", status=1)
        self.assertFalse(self.calls.exists())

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
