"""Sign-ins stay fresh: each repo's own sites, the Windows scheduled job on and off, one run, the log
(wk/keepfresh.py)."""

import io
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


class FakeDesktop:
    """Chrome's windows as a run sees them: opening a site adds the window(s) Chrome would open, titled by the page
    each lands on. Window 1 is the owner's own."""

    def __init__(self, titles, idle=None):
        self.titles, self.open_now, self.next = titles, {1: "Mail - Google Chrome"}, 100
        self.closed, self.opened, self.idles, self.slept = [], [], list(idle or []), 0.0

    def windows(self):
        return dict(self.open_now)

    def foreground(self):
        return 1

    def open(self, url):
        self.opened.append(url)
        title = self.titles[url]
        for t in (title if isinstance(title, list) else [title]):
            self.next += 1
            self.open_now[self.next] = t

    def tuck(self, hwnd, back):
        pass

    def close(self, hwnd):
        self.closed.append(hwnd)
        self.open_now.pop(hwnd)

    def idle(self):
        return self.idles.pop(0) if self.idles else 999

    def sleep(self, seconds):
        self.slept += seconds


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
        self.assertEqual(self.nh("product", "add", "acme", "books", "--line", "The books")[0], 0)

    def nh(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--settings", str(self.settings), "--cwd", str(self.app), *argv])
        return code, out.getvalue() + err.getvalue()

    def repo(self):
        return work.Repo(settings.load(self.settings), "acme")

    def folder(self):
        return core.git_common_dir(self.app)

    def add_sites(self):
        self.assertEqual(self.nh("keepfresh", "site", "add", "acme", "https://erp.example.com/app", "--name",
                                 "erp")[0], 0)
        self.nh("keepfresh", "site", "add", "acme", "erp-sb.example.com", "--name", "sandbox")
        self.nh("keepfresh", "site", "add", "acme", "ipaas.example.com")

    def test_the_site_list_is_the_repos_own_and_stays_out_of_the_checkout(self):
        commits = sh(self.app, "rev-list", "--count", "HEAD")
        self.add_sites()
        out = self.nh("keepfresh", "site", "list", "acme")[1]
        self.assertIn("keep-fresh off, Chrome profile Default", out)
        self.assertIn("erp: https://erp.example.com/app\n  sandbox: https://erp-sb.example.com\n"
                      "  ipaas.example.com: https://ipaas.example.com", out)
        self.assertIn("nothing new added", self.nh("keepfresh", "site", "add", "acme", "erp-sb.example.com")[1])
        for argv, says in [(["https://x.example.com", "--name", "two words"], "can't be a site's name"),
                           (["not a site"], "is not a site's host"), ([], "Give the site's address")]:
            code, out = self.nh("keepfresh", "site", "add", "acme", *argv)
            self.assertEqual(code, 2, argv)
            self.assertIn(says, out)
        self.assertIn("Chrome profile Profile 2", self.nh("keepfresh", "site", "add", "acme", "--profile",
                                                          "Profile 2")[1])
        self.assertIn("removed sandbox; 2 left", self.nh("keepfresh", "site", "remove", "acme", "sandbox")[1])
        self.assertIn("keeps no site", self.nh("keepfresh", "site", "remove", "acme", "sandbox")[1])
        # this laptop's own state: nothing committed, nothing left in the checkout
        self.assertEqual(sh(self.app, "rev-list", "--count", "HEAD"), commits)
        self.assertEqual(sh(self.app, "status", "--porcelain"), "")
        # or every site of the lists' browser maps
        self.nh("browser", "set", "acme", "books", "crm.example.com", "Chrome (work)")
        self.assertIn("added crm.example.com", self.nh("keepfresh", "site", "add", "acme", "--from-maps")[1])

    def test_on_registers_the_job_off_removes_it_and_on_is_windows_only(self):
        r = self.repo()
        with self.assertRaisesRegex(core.KitError, "Windows-only for now"):
            keepfresh.switch(r, True, EVENING, windows=False)
        with self.assertRaisesRegex(core.KitError, "no keep-fresh sites"):
            keepfresh.switch(r, True, EVENING, windows=True)
        self.add_sites()
        program = self.tmp / "pf" / "Google" / "Chrome" / "Application" / "chrome.exe"
        program.parent.mkdir(parents=True)
        program.write_text("", encoding="utf-8")
        calls, xml = [], []

        def schtasks(argv):  # Task Scheduler is never called for real here
            calls.append(argv)
            if "/XML" in argv:
                xml.append(Path(argv[argv.index("/XML") + 1]).read_text(encoding="utf-16"))
            return subprocess.CompletedProcess(argv, 1 if argv[0] == "/Query" else 0, "", "")

        env = {"LOCALAPPDATA": str(self.tmp / "local"), "PROGRAMFILES": str(self.tmp / "pf"), "USERDOMAIN": "LAPTOP",
               "USERNAME": "someone"}
        with mock.patch.dict(os.environ, env), mock.patch("wk.keepfresh._schtasks", side_effect=schtasks):
            with self.assertRaisesRegex(core.KitError, "no profile folder 'Default'"):
                keepfresh.switch(r, True, EVENING, windows=True)
            self.assertEqual(calls, [])
            (self.tmp / "local" / "Google" / "Chrome" / "User Data" / "Default").mkdir(parents=True)
            result = keepfresh.switch(r, True, EVENING, windows=True)
            self.assertEqual(result["job"], "nh keepfresh acme")
            self.assertEqual(calls[0][:4] + calls[0][5:], ["/Create", "/TN", "nh keepfresh acme", "/XML", "/F"])
            self.assertFalse(Path(calls[0][4]).exists())  # the job's file is gone once registered
            for part in ("<Interval>PT15M</Interval>", "<StartBoundary>2026-12-03T22:00:00</StartBoundary>",
                         "<UserId>LAPTOP\\someone</UserId>", "<LogonType>InteractiveToken</LogonType>",
                         "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>",
                         "<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>",
                         f'nh-keepfresh.pyw" "{self.folder()}"</Arguments>'):
                self.assertIn(part, xml[0])
            self.assertNotIn("<Duration>", xml[0])  # all day, every day
            self.assertTrue(keepfresh.is_on(r))
            self.assertTrue(keepfresh.switch(r, False, EVENING + timedelta(hours=1), windows=True)["changed"])
            self.assertEqual(calls[1:], [["/Delete", "/TN", "nh keepfresh acme", "/F"],
                                         ["/Query", "/TN", "nh keepfresh acme"]])
            self.assertFalse(keepfresh.switch(r, False, windows=True)["changed"])
        self.assertEqual([kind for _, kind, _ in keepfresh.entries(r)], ["on", "off"])
        # off elsewhere only clears the switch; it never calls Task Scheduler
        with mock.patch("wk.keepfresh._schtasks") as never:
            self.assertFalse(keepfresh.switch(r, False, windows=False)["changed"])
            never.assert_not_called()

    def test_a_run_opens_each_site_in_its_own_window_and_closes_only_that(self):
        self.add_sites()
        desk = FakeDesktop({"https://erp.example.com/app": "Home - Acme ERP - Google Chrome",
                            "https://erp-sb.example.com": "Login - Acme ERP - Google Chrome",
                            "https://ipaas.example.com": ["Restored - Google Chrome", "ipaas - Google Chrome"]})
        result = keepfresh.run(self.folder(), desk, EVENING, by_hand=True)
        self.assertEqual(result["results"], {"erp": "in", "sandbox": "out", "ipaas.example.com": "unsure"})
        self.assertEqual(desk.closed, [101, 102])  # two windows at once: left alone
        self.assertIn(1, desk.open_now)  # the owner's own window untouched
        self.assertEqual(keepfresh.entries(self.repo())[-1][1:],
                         ("run", "erp=in sandbox=out ipaas.example.com=unsure"))
        # someone typing: it waits for quiet, then skips and logs it, opening nothing
        with mock.patch.object(keepfresh, "WAIT_QUIET", 60):
            busy = FakeDesktop({}, idle=[1] * 20)
            self.assertEqual(keepfresh.run(self.folder(), busy, EVENING, by_hand=True), {"skipped": "in use"})
            self.assertEqual(busy.opened, [])
            self.assertGreaterEqual(busy.slept, 60)
        # switched off, a job left behind does nothing; a job pointing nowhere stops at once
        self.assertEqual(keepfresh.run(self.folder(), busy, EVENING), {"skipped": "keep-fresh is off"})
        self.assertEqual(keepfresh.scheduled([str(self.tmp / "nowhere")]), 2)

    def test_the_title_says_signed_in_signed_out_or_cant_tell(self):
        url = "https://erp.example.com/app"
        for title, said in [("Dashboard - Acme ERP - Google Chrome", "in"), ("Sign In - Google Chrome", "out"),
                            ("Your session has expired", "out"), ("Enter verification code", "out"),
                            ("erp.example.com - Google Chrome", "unsure"), ("This site can't be reached", "unsure"),
                            ("New Tab - Google Chrome", "unsure"), ("", "unsure")]:
            self.assertEqual(keepfresh.verdict(title, url), said, title)

    def test_the_log_is_one_line_per_night_and_the_command_center_shows_the_latest(self):
        self.add_sites()
        r, folder = self.repo(), self.folder()
        self.assertEqual(keepfresh.summary(r), "")
        data = keepfresh.state(folder)
        data["on"] = True
        core.write_json(folder / keepfresh.STATE, data)
        self.assertEqual(keepfresh.summary(r), "Sign-ins kept fresh: on, no run yet")
        keepfresh._write(folder, "run", "erp=in sandbox=in", EVENING - timedelta(days=1))
        keepfresh._write(folder, "run", "erp=in sandbox=in ipaas=unsure", EVENING)
        keepfresh._write(folder, "skipped", "in use", EVENING + timedelta(minutes=15))
        keepfresh._write(folder, "run", "erp=in sandbox=out ipaas=in", EVENING + timedelta(hours=5, minutes=15))
        keepfresh._write(folder, "run", "erp=out sandbox=in junk ipaas=bogus", EVENING + timedelta(hours=10))
        with open(folder / keepfresh.LOG, "a", encoding="utf-8") as f:
            f.write("not a line\n")
        self.assertEqual(keepfresh.nights(r, 7), [
            "night of 2026-12-03: 3 runs, 1 skipped (in use); signed out: sandbox at 03:15 (signed in again later), "
            "erp at 08:00; couldn't tell: ipaas x1",
            "night of 2026-12-02: 1 run; every site stayed signed in"])
        self.assertTrue(keepfresh.summary(r).startswith("Sign-ins kept fresh, night of 2026-12-03: 3 runs"))
        out = self.nh("keepfresh", "log")[1]
        self.assertIn("acme: keep-fresh on\n  night of 2026-12-03", out)
        # the log keeps two weeks
        keepfresh._write(folder, "run", "erp=in", EVENING + timedelta(days=20))
        self.assertEqual(len(keepfresh.entries(r)), 1)


if __name__ == "__main__":
    unittest.main()
