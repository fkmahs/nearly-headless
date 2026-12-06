"""Each client's sign-in start addresses on this laptop, and nh login opening them in Chrome (wk/login.py)."""

import contextlib
import io
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from wk import cli, login

SETTINGS = ('owner = "Owner"\n[repos.app]\npath = "C:/Projects/app"\n[repos.shop]\npath = "C:/Projects/shop"\n'
            '[netsuite]\nchrome_profile = "Default"\n[netsuite.logins]\nsb1 = "https://1234567-sb1.app.netsuite.com/"\n')
PROD = "https://example.app.netsuite.com/app/center/card.nl"


class NhLogin(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.where = self.home / "settings.toml"
        self.where.write_text(SETTINGS, encoding="utf-8")

    def nh(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "chrome", return_value="C:/Chrome/chrome.exe"), \
                mock.patch("subprocess.Popen") as popen, mock.patch("webbrowser.open") as browser, \
                mock.patch("wk.upkeep.auto_update", return_value=None), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--settings", str(self.where), "login", *argv])
        browser.assert_not_called()
        return code, out.getvalue(), err.getvalue(), popen

    def saved(self):
        return tomllib.loads((self.home / "signins.toml").read_text(encoding="utf-8"))

    def test_save_list_open_and_remove(self):
        code, out, _, popen = self.nh("save", "app", "netsuite", PROD, "--profile", "Profile 2")
        self.assertEqual(code, 0)
        popen.assert_not_called()
        self.assertIn("Saved app netsuite", out)
        # the profile is named once per client; the next site reuses it
        self.assertEqual(self.nh("save", "app", "celigo", "https://integrator.example.io/signin")[0], 0)
        self.assertEqual(self.saved()["app"], {"netsuite": {"url": PROD, "profile": "Profile 2"},
                                               "celigo": {"url": "https://integrator.example.io/signin",
                                                          "profile": "Profile 2"}})
        self.assertFalse((self.where.read_text(encoding="utf-8")).count("signins"))  # the settings file is untouched

        code, out, _, _ = self.nh("app")
        self.assertEqual(code, 0)
        self.assertIn(f"app netsuite: {PROD} (Chrome profile Profile 2)", out)
        self.assertIn("app celigo:", out)

        code, out, _, popen = self.nh("app", "netsuite")
        self.assertEqual(code, 0)
        self.assertEqual(popen.call_args[0][0], ["C:/Chrome/chrome.exe", "--profile-directory=Profile 2", PROD])
        self.assertIn("Opened app netsuite", out)
        self.assertIn("Wait 15 seconds", out)

        code, out, _, _ = self.nh("remove", "app", "celigo")
        self.assertEqual(code, 0)
        self.assertEqual(list(self.saved()["app"]), ["netsuite"])
        self.assertEqual(self.nh("remove", "app", "celigo")[0], 2)

    def test_listing_everything_includes_the_older_netsuite_logins(self):
        self.nh("save", "shop", "netsuite-sb1", "https://example-sb1.app.netsuite.com/", "--profile", "Profile 3")
        code, out, _, _ = self.nh()
        self.assertEqual(code, 0)
        self.assertIn("shop netsuite-sb1: https://example-sb1.app.netsuite.com/ (Chrome profile Profile 3)", out)
        self.assertIn("sb1: https://1234567-sb1.app.netsuite.com/", out)

    def test_older_netsuite_logins_still_open(self):
        code, out, _, popen = self.nh("sb1")
        self.assertEqual(code, 0)
        self.assertEqual(popen.call_args[0][0], ["C:/Chrome/chrome.exe", "--profile-directory=Default",
                                                 "https://1234567-sb1.app.netsuite.com/"])

    def test_nothing_saved_says_the_one_command_to_save_it(self):
        code, _, err, popen = self.nh("app", "netsuite")
        self.assertEqual(code, 2)
        self.assertIn("nothing opened", err)
        self.assertIn("nh login save app netsuite", err)
        popen.assert_not_called()
        code, out, _, _ = self.nh("shop")
        self.assertEqual(code, 0)
        self.assertIn("none saved for shop", out)
        self.assertIn("nh login save shop", out)

    def test_bad_input_saves_nothing(self):
        for argv, said in [(("save", "nope", "netsuite", PROD, "--profile", "Default"), "not a repo"),
                           (("save", "app", "net suite", PROD, "--profile", "Default"), "site name"),
                           (("save", "app", "netsuite", "http://example.app.netsuite.com/", "--profile", "Default"),
                            "https"),
                           (("save", "app", "netsuite", "https://me:pw@example.app.netsuite.com/", "--profile",
                             "Default"), "https"),
                           (("save", "app", "netsuite", PROD), "--profile"),
                           (("save", "app", "netsuite", PROD, "--profile", "../x"), "profile"),
                           (("app", "netsuite", "--profile", "Default"), "only save"),
                           (("a", "b", "c"), "nh login")]:
            code, _, err, popen = self.nh(*argv)
            self.assertEqual(code, 2, argv)
            self.assertIn(said, err, argv)
            popen.assert_not_called()
        self.assertFalse((self.home / "signins.toml").exists())

    def test_a_client_page_never_opens_in_another_browser(self):
        self.nh("save", "app", "netsuite", PROD, "--profile", "Default")
        with mock.patch.object(cli, "chrome", return_value=""), mock.patch("webbrowser.open") as browser, \
                contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["--settings", str(self.where), "login", "app", "netsuite"])
        self.assertEqual(code, 2)
        browser.assert_not_called()

    def test_the_command_line(self):
        self.assertEqual(login.chrome_command("chrome", PROD, "Profile 2"),
                         ["chrome", "--profile-directory=Profile 2", PROD])
        self.assertEqual(login.chrome_command("chrome", PROD, ""), ["chrome", PROD])


if __name__ == "__main__":
    unittest.main()
