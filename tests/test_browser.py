"""A chat lists browsers only to find one: the reminder hook, and saved memory against the kit (wk/browser.py)."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from wk import browser, cli, upkeep

CHROME = "mcp__claude-in-chrome__"


def call(name, uid=""):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "id": uid, "input": {}}]}}


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.chat = self.tmp / "chat.jsonl"

    def run_hook(self, calls, tool="select_browser", **more):
        self.chat.write_text("".join(json.dumps(c) + "\n" for c in calls), encoding="utf-8")
        hook = {"hook_event_name": "PreToolUse", "tool_name": CHROME + tool, "tool_input": {},
                "transcript_path": str(self.chat), "session_id": "s1"} | more
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(hook))), redirect_stdout(out):
            code = cli.main(["browser-guard"])
        self.assertEqual(code, 0)
        return out.getvalue()

    def test_listing_again_after_working_in_the_browser_gets_a_reminder_but_still_runs(self):
        picked = [call(CHROME + "list_connected_browsers"), call(CHROME + "select_browser"), call(CHROME + "navigate")]
        said = json.loads(self.run_hook(picked, tool="list_connected_browsers"))["hookSpecificOutput"]
        self.assertEqual(said["hookEventName"], "PreToolUse")
        self.assertNotIn("permissionDecision", said)  # never a refusal
        self.assertIn("select the map's browser directly", said["additionalContext"])

    def test_selecting_again_is_never_reminded(self):
        # the selection is shared by every chat, so a chat selects its browser again before each sign-in check
        picked = [call(CHROME + "list_connected_browsers"), call(CHROME + "select_browser"), call(CHROME + "navigate")]
        self.assertEqual(self.run_hook(picked), "")

    def test_the_first_look_and_looks_in_a_row_are_quiet(self):
        look = "list_connected_browsers"
        self.assertEqual(self.run_hook([], tool=look), "")
        self.assertEqual(self.run_hook([call(CHROME + look)], tool=look), "")
        self.assertEqual(self.run_hook([call(CHROME + "select_browser"), call(CHROME + "select_browser")], tool=look), "")
        # the call being decided, already in the transcript, doesn't count as work
        self.assertIn("select the map's browser", self.run_hook(
            [call(CHROME + "select_browser"), call(CHROME + "navigate"), call(CHROME + look, "t9")],
            tool=look, tool_use_id="t9"))

    def test_subagents_other_tools_and_bad_input_are_let_through(self):
        worked, look = [call(CHROME + "select_browser"), call(CHROME + "navigate")], "list_connected_browsers"
        self.assertEqual(self.run_hook(worked, tool=look, agent_id="a1"), "")
        self.assertEqual(self.run_hook(worked, tool="navigate"), "")
        self.assertEqual(self.run_hook(worked, tool=look, transcript_path=str(self.tmp / "gone.jsonl")), "")
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO("not json")), redirect_stdout(out):
            self.assertEqual(cli.main(["browser-guard"]), 0)
        self.assertEqual(out.getvalue(), "")

    def test_setup_installs_it_for_the_browser_picking_tools(self):
        import re
        self.assertIn(upkeep.BROWSER_GUARD, upkeep.HOOKS)
        matcher = re.compile(upkeep.BROWSER_GUARD[1])
        for tool in ("select_browser", "list_connected_browsers"):
            self.assertTrue(matcher.fullmatch(CHROME + tool), tool)
        self.assertFalse(matcher.fullmatch(CHROME + "navigate"))


class Conflicts(unittest.TestCase):
    def test_a_memory_telling_chats_to_select_the_browser_again_is_not_against_the_kit(self):
        tmp = Path(tempfile.mkdtemp())
        top = tmp / "repos" / "app"
        memory = tmp / "projects" / browser.slug(top) / "memory"
        memory.mkdir(parents=True)
        (memory / "browser.md").write_text(
            "# Browser\nRe-select the work browser every turn.\nAlways call select_browser before each step.\n",
            encoding="utf-8")
        self.assertEqual(browser.conflicts(top, tmp / "projects"), [])

    def test_a_memory_telling_chats_to_ask_the_owner_to_switch_browsers_is_found(self):
        tmp = Path(tempfile.mkdtemp())
        top = tmp / "repos" / "app"
        memory = tmp / "projects" / browser.slug(top) / "memory"
        memory.mkdir(parents=True)
        (memory / "browser.md").write_text(
            "On a mismatch, stop and ask the owner to switch to the work browser.\n"
            "Never ask the owner to switch browsers.\nWork sites live in one Chrome.\n"
            "Tell the user to switch Chrome profiles if signed out.\n", encoding="utf-8")
        found = [(h["line"], h["what"]) for h in browser.conflicts(top, tmp / "projects")]
        self.assertEqual([n for n, _ in found], [1, 4])
        self.assertIn("switch browsers", found[0][1])

    def test_the_reminder_says_fix_the_map_never_ask_to_switch(self):
        self.assertIn("nh browser set", browser.PINNED)
        self.assertIn("never ask the owner to switch", browser.PINNED)
        self.assertNotIn("stop and tell the owner", browser.PINNED)

    def test_the_folder_name_is_claude_codes(self):
        self.assertEqual(browser.slug(Path("C:/Projects/work-kit")) if sys.platform == "win32" else
                         browser.slug(Path("/home/u/work-kit")),
                         "C--Projects-work-kit" if sys.platform == "win32" else "-home-u-work-kit")


if __name__ == "__main__":
    unittest.main()
