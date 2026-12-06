"""integrator.io's sign-in userscript template, read from its text, and `nh login install celigo`, which writes the
installed copy on this laptop. No browser, no integrator.io, no real secrets file.
The userscript's behaviour in a real browser: node toolkits/celigo/tests/signin_browser.js (laptop only)."""

import contextlib
import io
import json
import os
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

SCRIPT_PATH = ROOT / "toolkits" / "celigo" / "signin.user.js"
SCRIPT = SCRIPT_PATH.read_text(encoding="utf-8")
HEADER = SCRIPT.split("// ==/UserScript==")[0]
CODE = re.sub(r"(^|\s)//.*$", "", SCRIPT.split("// ==/UserScript==")[1], flags=re.M)  # without comments
FAKE_EMAIL, FAKE_PASSWORD = "fake.user.q7@example.test", "fake-Pa55word=x"


class TemplateLimits(unittest.TestCase):
    def test_it_matches_only_the_two_https_hosts(self):
        matches = re.findall(r"^// @(match|include)\s+(\S+)", HEADER, re.M)
        self.assertEqual(matches, [("match", "https://integrator.io/*"), ("match", "https://eu.integrator.io/*")])
        self.assertIn('var HOSTS = ["integrator.io", "eu.integrator.io"];', CODE)
        self.assertIn('protocol === "https:" && HOSTS.indexOf(String(hostname || "")) >= 0', CODE)
        self.assertNotRegex(CODE, r"\.(includes|endsWith|search|match)\(\s*[\"'][^\"']*integrator")

    def test_its_only_power_is_reading_the_secrets_file_and_it_has_no_network(self):
        self.assertEqual(re.findall(r"(?m)^// @grant\s+(\S+)", HEADER), ["GM_getResourceText"])
        self.assertEqual(re.findall(r"(?m)^// @resource\s+(\S+)\s+(\S+)$", HEADER),
                         [("secrets", cli.SECRETS_PLACE)])
        for banned in ("@connect", "@require", "@updateURL", "@downloadURL"):
            self.assertNotIn(banned, HEADER)
        self.assertEqual(re.findall(r"GM_\w+|GM\.\w+", CODE), ["GM_getResourceText"])
        for banned in ("fetch", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource", "Image(", "localStorage",
                       "indexedDB", "document.cookie", "postMessage", "eval(", "Function(", "window.open",
                       "location.href", "location.assign", ".submit()", "clipboard", "innerHTML", "alert(",
                       "setAttribute", "unsafeWindow"):
            self.assertNotIn(banned, CODE, banned)

    def test_no_path_address_or_credential_is_in_the_template(self):
        self.assertEqual(SCRIPT.count(cli.SECRETS_PLACE), 1)
        self.assertIsNone(re.search(r"(?i)file:/|(?<![a-z])[a-z]:[\\/]|\\users\\|/users/|/home/", SCRIPT))
        self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", SCRIPT))  # no email address
        self.assertEqual(re.findall(r"https://[^\s\"']+", SCRIPT), ["https://integrator.io/*",
                                                                     "https://eu.integrator.io/*"])

    def test_it_says_why_only_in_its_own_words_and_never_a_value(self):
        self.assertEqual(CODE.count("console."), 1)
        report = CODE[CODE.index("function report"):CODE.index("function signIn")]
        self.assertIn('win.console.info("nh signin: " + why)', report)
        self.assertIn("dataset.nhSignin = why", report)
        self.assertIn('box.textContent = "nh sign-in: " + why;', CODE)
        self.assertEqual(CODE.count("textContent ="), 1)
        # a value from the file or a field is never part of a reason, a mark or a note
        self.assertNotRegex(CODE, r"\+\s*(s\.|secrets|text\b|found\[|[\w.]*\.value\b)")
        self.assertNotRegex(CODE, r"setItem\([^)]*(\bs\.|email|password|value)")

    def test_values_go_only_into_their_fields(self):
        self.assertEqual(re.findall(r"setValue\([^)]*\)", CODE),
                         ["setValue(input, text)", "setValue(f.email, s.email)", "setValue(f.password, s.password)"])
        self.assertEqual(re.findall(r"\bs\.(?:email|password)\b", CODE), ["s.email", "s.password", "s.email"])
        self.assertIn("if (!s.email) {", CODE)  # the third: is it there at all

    def test_each_step_once_and_marks_clear_only_on_a_signed_in_page(self):
        self.assertIn("var ONCE_MS = 120000;", CODE)
        self.assertIn("var MAX_SIGNINS = 3;", CODE)
        self.assertEqual(CODE.count("forget()"), 2)  # its definition and the one call
        self.assertRegex(CODE, r"if \(!signedOut\(path\)\) \{\s*forget\(\);")
        self.assertNotIn("location.reload", CODE)

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_the_host_guard_and_the_secrets_reader_as_pure_functions(self):
        hosts = [["https:", "integrator.io", True], ["https:", "eu.integrator.io", True],
                 ["http:", "integrator.io", False], ["https:", "integrator.io.evil.test", False],
                 ["https:", "evilintegrator.io", False], ["https:", "x.integrator.io", False],
                 ["https:", "eu.integrator.io.", False], ["https:", "EU.integrator.io.evil", False],
                 ["https:", "", False], ["ftp:", "integrator.io", False]]
        files = [f"CELIGO_EMAIL={FAKE_EMAIL}\nCELIGO_PASSWORD={FAKE_PASSWORD}\n",
                 f"# note\r\nCELIGO_EMAIL = {FAKE_EMAIL} \r\nCELIGO_PASSWORD={FAKE_PASSWORD}\r\n",
                 "CELIGO_EMAIL=\nCELIGO_PASSWORD=\n", f"CELIGO_EMAIL={FAKE_EMAIL}\n", "", None,
                 "CELIGO_EMAIL=<email>\nCELIGO_PASSWORD=<password>\n", f"#CELIGO_EMAIL={FAKE_EMAIL}\nCELIGO_PASSWORD=x\n"]
        js = ("const vm=require('vm'),fs=require('fs');const w={__nhSigninTest:true};"
              "vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),{window:w});"
              "const c=JSON.parse(process.argv[2]),f=JSON.parse(process.argv[3]);"
              "console.log(JSON.stringify([c.map(([p,h])=>w.__nhSignin.allowed(p,h)),"
              "f.map((t)=>w.__nhSignin.secrets(()=>t))]))")
        out = subprocess.run(["node", "-e", js, str(SCRIPT_PATH), json.dumps(hosts), json.dumps(files)],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        guard, read = json.loads(out.stdout)
        self.assertEqual(guard, [c[2] for c in hosts])
        self.assertEqual(read[0], {"email": FAKE_EMAIL, "password": FAKE_PASSWORD})  # "=" inside a value is kept
        self.assertEqual(read[1], {"email": FAKE_EMAIL, "password": FAKE_PASSWORD})
        self.assertEqual([r["why"] for r in read[2:]], [
            "secrets file not filled in, sign in yourself", "secrets file not filled in, sign in yourself",
            "secrets file not found, run nh login install celigo", "secrets file not found, run nh login install celigo",
            "secrets file not filled in, sign in yourself", "secrets file not filled in, sign in yourself"])


class NhLoginInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "settings-home"
        self.home.mkdir()
        (self.home / "settings.toml").write_text('owner = "Owner"\n[celigo]\nchrome_profile = "Profile 3"\n',
                                                 encoding="utf-8")
        self.secrets = self.home / "secrets" / "celigo.env"
        self.script = self.home / "userscripts" / "celigo-signin.user.js"

    def tearDown(self):
        self.tmp.cleanup()

    def run_nh(self, *argv, json_out=False):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "open_in_chrome") as opened, \
                mock.patch.object(cli, "private_to_me", return_value=True) as private, \
                mock.patch("wk.upkeep.auto_update", return_value=None), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--settings", str(self.home / "settings.toml")] + (["--json"] if json_out else [])
                            + ["login", *argv])
        return code, out.getvalue(), err.getvalue(), opened, private

    def test_it_writes_the_script_with_the_secrets_file_filled_in_and_opens_it(self):
        code, out, _, opened, private = self.run_nh("install", "celigo")
        self.assertEqual(code, 0)
        text = self.script.read_text(encoding="utf-8")
        self.assertNotIn(cli.SECRETS_PLACE, text)
        self.assertIn(f"// @resource     secrets {self.secrets.resolve().as_uri()}\n", text)
        self.assertEqual(text.replace(self.secrets.resolve().as_uri(), cli.SECRETS_PLACE), SCRIPT)
        self.assertFalse(text.startswith("﻿"))
        opened.assert_called_once_with(self.script.resolve().as_uri(), "Profile 3")
        private.assert_called_once_with(self.secrets.resolve())
        self.assertIn("created with empty values", out)
        self.assertIn("Fill in the secrets file yourself", out)

    def test_it_creates_the_secrets_file_with_empty_values_only(self):
        self.run_nh("install", "celigo")
        lines = [x for x in self.secrets.read_text(encoding="utf-8").splitlines() if not x.startswith("#")]
        self.assertEqual(lines, ["CELIGO_EMAIL=", "CELIGO_PASSWORD="])
        self.assertNotIn(b"\r", self.secrets.read_bytes())

    def test_it_never_overwrites_or_prints_the_secrets_file(self):
        self.secrets.parent.mkdir()
        mine = f"CELIGO_EMAIL={FAKE_EMAIL}\nCELIGO_PASSWORD={FAKE_PASSWORD}\n"
        self.secrets.write_text(mine, encoding="utf-8")
        for json_out in (False, True):
            code, out, err, _, _ = self.run_nh("install", "celigo", json_out=json_out)
            self.assertEqual(code, 0)
            self.assertEqual(self.secrets.read_text(encoding="utf-8"), mine)
            for secret in (FAKE_EMAIL, FAKE_PASSWORD, "q7@"):
                self.assertNotIn(secret, out + err)
                self.assertNotIn(secret, self.script.read_text(encoding="utf-8"))
        self.assertIn("kept as it was", self.run_nh("install", "celigo")[1])
        self.assertIn("Every value in the secrets file is filled in", self.run_nh("install", "celigo")[1])

    def test_rerunning_regenerates_the_script(self):
        self.run_nh("install", "celigo")
        self.script.write_text("stale", encoding="utf-8")
        self.run_nh("install", "celigo")
        self.assertIn("@resource     secrets file:", self.script.read_text(encoding="utf-8"))

    def test_an_unknown_software_or_a_name_without_install_is_refused(self):
        code, _, err, opened, _ = self.run_nh("install", "acme")
        self.assertEqual(code, 2)
        self.assertIn("known: celigo", err)
        code, _, err, _, _ = self.run_nh("sb1", "celigo")
        self.assertEqual(code, 2)
        opened.assert_not_called()
        self.assertFalse(self.secrets.exists())

    def test_a_settings_folder_inside_a_git_repo_is_refused(self):
        (self.home / ".git").mkdir()
        code, _, err, opened, _ = self.run_nh("install", "celigo")
        self.assertEqual(code, 2)
        self.assertIn("outside every repo", err)
        self.assertFalse(self.secrets.exists())
        opened.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_on_windows_the_file_is_limited_to_the_current_user(self):
        f = Path(self.tmp.name) / "fake.env"
        f.write_text("CELIGO_EMAIL=\n", encoding="utf-8")
        self.assertTrue(cli.private_to_me(f))
        acl = subprocess.run(["icacls", str(f)], capture_output=True, text=True).stdout
        self.assertEqual(acl.count(":("), 1, acl)  # one entry: the current user's
        self.assertIn(os.environ["USERNAME"].lower() + ":(f)", acl.lower())


if __name__ == "__main__":
    unittest.main()
