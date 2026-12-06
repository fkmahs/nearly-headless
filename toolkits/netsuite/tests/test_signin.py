"""The NetSuite sign-in userscript's hard limits, read from its text, and `nh login`. No browser, no NetSuite.
The userscript's behaviour in a real browser: node toolkits/netsuite/tests/signin_browser.js (laptop only)."""

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from wk import cli  # noqa: E402

SCRIPT_PATH = ROOT / "toolkits" / "netsuite" / "signin.user.js"
SCRIPT = SCRIPT_PATH.read_text(encoding="utf-8")
HEADER = SCRIPT.split("// ==/UserScript==")[0]
CODE = re.sub(r"(^|\s)//.*$", "", SCRIPT.split("// ==/UserScript==")[1], flags=re.M)  # without comments


class UserscriptLimits(unittest.TestCase):
    def test_it_matches_only_https_netsuite_pages(self):
        matches = re.findall(r"^// @(match|include)\s+(\S+)", HEADER, re.M)
        self.assertEqual(matches, [("match", "https://netsuite.com/*"), ("match", "https://*.netsuite.com/*")])
        self.assertNotIn("@exclude-match", HEADER)

    def test_the_code_checks_the_host_again_by_exact_suffix(self):
        self.assertIn('protocol === "https:"', CODE)
        self.assertIn('h === "netsuite.com" || h.endsWith(".netsuite.com")', CODE)
        self.assertNotRegex(CODE, r"\.(includes|indexOf|search|match)\(\s*[\"'][^\"']*netsuite")

    def test_it_has_no_network_and_no_userscript_manager_powers(self):
        self.assertRegex(HEADER, r"(?m)^// @grant\s+none$")
        self.assertEqual(re.findall(r"(?m)^// @grant", HEADER), ["// @grant"])
        self.assertNotIn("@connect", HEADER)
        self.assertNotIn("@require", HEADER)
        for banned in ("fetch", "XMLHttpRequest", "GM_", "GM.", "sendBeacon", "WebSocket", "EventSource", "Image(",
                       "localStorage", "indexedDB", "document.cookie", "postMessage", "eval(",
                       "Function(", "window.open", "location.href", "location.assign", ".submit()", "writeText",
                       "innerHTML", "alert(", "setAttribute"):
            self.assertNotIn(banned, CODE, banned)

    def test_it_says_why_only_in_one_place_and_only_its_own_words(self):
        self.assertEqual(CODE.count("console."), 1)
        report = CODE[CODE.index("function report"):CODE.index("function start")]
        self.assertIn('win.console.info("nh signin: " + why)', report)
        self.assertIn("dataset.nhSignin = why", report)
        self.assertEqual(CODE.count("report("), 2)  # its definition and the one call, with start's reason
        self.assertNotRegex(CODE, r"\+\s*(clip|f\.code\.value|code\.value)")  # no reason holds the code

    def test_the_password_is_only_checked_for_being_non_empty(self):
        self.assertEqual(re.findall(r"password[\w.\]\[]*\.value[^;)&]*", CODE), ["password.value.length > 0"])
        self.assertNotRegex(CODE, r"=\s*[\w.]*password[\w.]*\.value\b")

    def test_the_clipboard_is_read_only_on_the_two_factor_page(self):
        self.assertEqual(CODE.count("navigator.clipboard"), 1)
        fill = CODE[CODE.index("function fill2fa"):CODE.index("function start")]
        self.assertIn("navigator.clipboard.readText()", fill)
        self.assertIn(r"/^\d{6}$/.test(clip)", fill)

    def test_it_reloads_only_an_unfilled_login_page_and_at_most_3_times(self):
        self.assertEqual(CODE.count("location.reload()"), 1)
        self.assertIn("var MAX_RELOADS = 3;", CODE)
        start = CODE[CODE.index("function start"):]
        self.assertIn("if (last === EMPTY) {", start)  # never the two-factor page, an error or a clicked Log In
        self.assertIn('setItem(MARK + "reloads", (count + 1) + ":" + first)', CODE)  # a count and a time only

    def test_the_note_shows_only_the_reason_and_marks_clear_only_off_the_sign_in_pages(self):
        note = CODE[CODE.index("function note"):CODE.index("function report")]
        self.assertIn('box.textContent = "nh sign-in: " + why;', note)
        self.assertEqual(CODE.count("textContent ="), 1)
        self.assertEqual(CODE.count("forget()"), 2)  # its definition and the one call
        start = CODE[CODE.index("function start"):]
        self.assertRegex(start, r"if \(!onSignInPath\(loc\)\) \{\s*forget\(\);")

    def test_no_account_address_is_in_the_script(self):
        self.assertIsNone(re.search(r"\d+[\w-]*\.app\.netsuite\.com", SCRIPT, re.I))
        self.assertEqual(re.findall(r"https://[^\s\"']+", SCRIPT),
                         ["https://netsuite.com/*", "https://*.netsuite.com/*", cli.SIGNIN_SCRIPT, cli.SIGNIN_SCRIPT])  # the kit's own file

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_the_host_guard_as_a_pure_function(self):
        cases = [["https:", "netsuite.com", True], ["https:", "system.netsuite.com", True],
                 ["https:", "1234567-SB1.app.netsuite.com", True], ["http:", "system.netsuite.com", False],
                 ["https:", "netsuite.com.evil.test", False], ["https:", "evilnetsuite.com", False],
                 ["https:", "xnetsuite.com", False], ["https:", "netsuite.co", False], ["https:", "", False],
                 ["https:", "a.netsuite.com/x", False], ["https:", "netsuite.com.", False], ["ftp:", "netsuite.com", False]]
        js = ("const vm=require('vm'),fs=require('fs');const w={__nhSigninTest:true};"
              "vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),{window:w});"
              "const c=JSON.parse(process.argv[2]);"
              "console.log(JSON.stringify(c.map(([p,h])=>w.__nhSignin.allowed(p,h))))")
        out = subprocess.run(["node", "-e", js, str(SCRIPT_PATH), json.dumps(cases)], capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout), [c[2] for c in cases])


class NhLogin(unittest.TestCase):
    def run_nh(self, settings: str, *argv):
        with tempfile.TemporaryDirectory() as d:
            where = Path(d) / "settings.toml"
            where.write_text(settings, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(cli, "open_in_chrome") as opened, mock.patch("wk.upkeep.auto_update",
                                                                                 return_value=None), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main(["--settings", str(where), "login", *argv])
            return code, out.getvalue(), err.getvalue(), opened

    SETTINGS = ('owner = "Owner"\n[netsuite]\nchrome_profile = "Profile 2"\n[netsuite.logins]\n'
                'sb1 = "https://1234567-sb1.app.netsuite.com/"\nbad = "http://1234567.app.netsuite.com/"\n'
                'evil = "https://netsuite.com.evil.test/"\n')

    def test_an_account_opens_its_login_page_in_the_chosen_profile(self):
        code, out, _, opened = self.run_nh(self.SETTINGS, "sb1")
        self.assertEqual(code, 0)
        opened.assert_called_once_with("https://1234567-sb1.app.netsuite.com/", "Profile 2")
        self.assertIn("Opened sb1", out)

    def test_install_opens_the_userscript(self):
        code, out, _, opened = self.run_nh(self.SETTINGS, "install")
        self.assertEqual(code, 0)
        opened.assert_called_once_with(cli.SIGNIN_SCRIPT, "Profile 2")
        self.assertIn("Install", out)

    def test_an_address_that_isnt_https_netsuite_is_refused(self):
        for name in ("bad", "evil"):
            code, _, err, opened = self.run_nh(self.SETTINGS, name)
            self.assertEqual(code, 2)
            self.assertIn("nothing opened", err)
            opened.assert_not_called()

    def test_an_unknown_account_is_refused_and_names_the_known_ones(self):
        code, _, err, opened = self.run_nh(self.SETTINGS, "prod")
        self.assertEqual(code, 2)
        self.assertIn("known: bad, evil, sb1", err)
        opened.assert_not_called()

    def test_no_account_lists_them_or_says_how_to_add_one(self):
        code, out, _, _ = self.run_nh(self.SETTINGS)
        self.assertEqual(code, 0)
        self.assertIn("sb1: https://1234567-sb1.app.netsuite.com/", out)
        code, out, _, opened = self.run_nh('owner = "Owner"\n')
        self.assertEqual(code, 0)
        self.assertIn("[netsuite.logins]", out)
        opened.assert_not_called()

    def test_the_address_check(self):
        for url, ok in [("https://system.netsuite.com/pages/customerlogin.jsp", True),
                        ("https://NETSUITE.com", True), ("http://system.netsuite.com/", False),
                        ("https://netsuite.com.evil.test/", False), ("https://evilnetsuite.com/", False),
                        ("https://user@evil.test/x.netsuite.com", False), ("javascript:alert(1)", False), ("", False)]:
            self.assertEqual(cli.netsuite_url(url), ok, url)


if __name__ == "__main__":
    unittest.main()
