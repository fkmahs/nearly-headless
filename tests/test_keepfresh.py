"""Sign-ins stay fresh overnight: on/off per repo, what a run checks, skipping a busy browser, the log (wk/keepfresh.py)."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["NH_AUTO_UPDATE"] = "0"

from wk import cli, core, keepfresh, settings, work  # noqa: E402

ZONE = timezone(timedelta(hours=5))
EVENING = datetime(2026, 12, 3, 22, 0, tzinfo=ZONE)


def sh(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout.strip()


def chrome_call(at: datetime, name="mcp__claude-in-chrome__navigate"):
    return json.dumps({"type": "assistant", "timestamp": at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                       "message": {"content": [{"type": "tool_use", "name": name, "id": "t", "input": {}}]}}) + "\n"


class KeepFresh(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        origin = self.tmp / "origin.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(origin)], check=True, capture_output=True)
        self.app = self.tmp / "app"
        self.app.mkdir()
        sh(self.app, "init", "-b", "main")
        sh(self.app, "config", "user.name", "t")
        sh(self.app, "config", "user.email", "t@example.org")
        sh(self.app, "commit", "--allow-empty", "-m", "init")
        sh(self.app, "remote", "add", "origin", str(origin))
        sh(self.app, "push", "-u", "origin", "main")
        self.settings = self.tmp / "settings.toml"
        self.settings.write_text(f'owner = "Pat Lee"\n\n[repos.acme]\npath = "{core.posix(self.app)}"\n',
                                 encoding="utf-8")
        self.projects = self.tmp / "projects"
        self.projects.mkdir()
        self.assertEqual(self.nh("product", "add", "acme", "books", "--line", "The books")[0], 0)
        self.nh("product", "add", "acme", "sync", "--line", "The sync")

    def nh(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch("wk.usage.projects", return_value=self.projects):
            code = cli.main(["--settings", str(self.settings), "--cwd", str(self.app), *argv])
        return code, out.getvalue() + err.getvalue()

    def repo(self):
        return work.Repo(settings.load(self.settings), "acme")

    def map_sites(self):
        self.nh("browser", "set", "acme", "books", "https://erp.example.com/app", "Chrome (work)")
        self.nh("browser", "set", "acme", "books", "erp-sb.example.com", "Chrome (work)")
        self.nh("browser", "set", "acme", "sync", "ipaas.example.com", "Chrome (work)")
        self.nh("browser", "set", "acme", "sync", "erp.example.com", "Chrome (other)")  # the first list's wins

    def test_off_until_switched_on_and_the_sites_come_from_the_browser_maps(self):
        self.assertIn("Nothing to do", self.nh("keepfresh", "due")[1])
        code, out = self.nh("keepfresh", "on", "acme")
        self.assertEqual(code, 2)
        self.assertIn("no sites in its lists' browser maps", out)
        self.map_sites()
        commits = sh(self.app, "rev-list", "--count", "HEAD")
        self.assertEqual(self.nh("keepfresh", "on", "acme")[0], 0)
        code, out = self.nh("keepfresh", "due")
        self.assertEqual(code, 0, out)
        self.assertIn("acme: Chrome (work): erp-sb.example.com, erp.example.com, ipaas.example.com", out)
        self.assertNotIn("Chrome (other)", out)
        self.assertEqual(self.nh("keepfresh", "record", "acme", "--fresh", "erp.example.com", "ipaas.example.com",
                                 "erp-sb.example.com")[0], 0)
        # this laptop's own state: nothing committed, nothing left in the checkout
        self.assertEqual(sh(self.app, "rev-list", "--count", "HEAD"), commits)
        self.assertEqual(sh(self.app, "status", "--porcelain"), "")
        self.assertIn("keep-fresh switched off", self.nh("keepfresh", "off", "acme")[1])
        self.assertIn("Nothing to do", self.nh("keepfresh", "due")[1])
        self.assertIn("already off", self.nh("keepfresh", "off", "acme")[1])

    def test_a_busy_browser_skips_the_run_and_logs_it(self):
        self.map_sites()
        self.nh("keepfresh", "on", "acme")
        chat = self.projects / "C--Projects-other" / "s1.jsonl"
        chat.parent.mkdir()
        now = datetime.now().astimezone()
        chat.write_text(chrome_call(now - timedelta(minutes=30)) + chrome_call(now - timedelta(minutes=3)),
                        encoding="utf-8")
        code, out = self.nh("keepfresh", "due")
        self.assertEqual(code, 0)
        self.assertIn("Browser busy: another chat (C--Projects-other) used Claude in Chrome 3 min ago", out)
        self.assertEqual([kind for _, kind, _ in keepfresh.entries(self.repo())], ["on", "skipped"])
        # older use, another browser's tools, or a mention in text: free
        chat.write_text(chrome_call(now - timedelta(minutes=20)) + chrome_call(now, "mcp__Claude_Browser__navigate")
                        + json.dumps({"type": "user", "timestamp": now.isoformat(),
                                      "message": {"content": "use claude-in-chrome tool_use"}}) + "\n",
                        encoding="utf-8")
        self.assertIn("now:", self.nh("keepfresh", "due")[1])
        self.assertEqual(keepfresh.busy(root=self.tmp / "missing"), "")

    def test_a_site_signed_out_everywhere_is_left_out_for_the_rest_of_the_night(self):
        self.map_sites()
        r = self.repo()
        keepfresh.switch(r, True, EVENING)
        keepfresh.record(r, ["erp.example.com", "ipaas.example.com"], ["erp-sb.example.com"], now=EVENING)
        s = settings.load(self.settings)
        with mock.patch("wk.keepfresh.busy", return_value=""):
            later = keepfresh.due(s, EVENING + timedelta(hours=5))["repos"][0]  # 03:00, the same night
            self.assertEqual([x["site"] for x in later["sites"]], ["erp.example.com", "ipaas.example.com"])
            self.assertEqual(later["left_out"], {"erp-sb.example.com": "22:00"})
            tomorrow = keepfresh.due(s, EVENING + timedelta(hours=20))["repos"][0]  # 18:00 next evening
            self.assertEqual(len(tomorrow["sites"]), 3)
            keepfresh.switch(r, True, EVENING + timedelta(hours=1))  # the owner signed in and switched it on again
            self.assertEqual(len(keepfresh.due(s, EVENING + timedelta(hours=2))["repos"][0]["sites"]), 3)

    def test_record_takes_only_the_maps_sites_and_one_kind_of_outcome(self):
        self.map_sites()
        for argv, says in [(["--fresh", "elsewhere.example.com"], "Not in acme's browser maps"),
                           ([], "Record what the run found"),
                           (["--fresh", "erp.example.com", "--skipped", "x"], "give --skipped alone"),
                           (["--skipped", "mail pat@example.com"], "no email address")]:
            code, out = self.nh("keepfresh", "record", "acme", *argv)
            self.assertEqual(code, 2, argv)
            self.assertIn(says, out)
        self.assertEqual(self.nh("keepfresh", "record", "acme", "--fresh", "https://ERP.example.com/x")[0], 0)

    def test_the_log_is_one_line_per_night_and_the_command_center_shows_the_latest(self):
        self.map_sites()
        r = self.repo()
        self.assertEqual(keepfresh.summary(r), "")
        keepfresh.switch(r, True, EVENING - timedelta(days=1))
        self.assertEqual(keepfresh.summary(r), "Sign-ins kept fresh: on, no run yet")
        keepfresh.record(r, ["erp.example.com"], [], now=EVENING - timedelta(days=1))
        keepfresh.record(r, ["erp.example.com"], [], now=EVENING)
        keepfresh.record(r, [], [], skipped="Chrome (work) not connected", now=EVENING + timedelta(minutes=15))
        keepfresh.record(r, ["erp.example.com"], ["ipaas.example.com"], note="erp-sb.example.com signed in only in "
                         "Chrome (other)", now=EVENING + timedelta(hours=5, minutes=15))
        lines = keepfresh.nights(r, 7, EVENING + timedelta(hours=10))
        self.assertEqual(lines, [
            "night of 2026-12-03: 3 runs, 1 skipped (Chrome (work) not connected); signed out: ipaas.example.com at "
            "03:15; notes: erp-sb.example.com signed in only in Chrome (other)",
            "night of 2026-12-02: 1 run; every site stayed signed in"])
        self.assertTrue(keepfresh.summary(r).startswith("Sign-ins kept fresh, night of 2026-12-03: 3 runs"))
        code, out = self.nh("keepfresh", "log")
        self.assertIn("acme: keep-fresh on\n  night of 2026-12-03", out)
        # the log keeps two weeks
        keepfresh.record(r, ["erp.example.com"], [], now=EVENING + timedelta(days=20))
        self.assertEqual(len(keepfresh.entries(r)), 1)


if __name__ == "__main__":
    unittest.main()
