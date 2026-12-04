"""The kit's own agent-facing text (skills, AGENTS.md, docs, templates, toolkit guides) held to rules code can check, so
the prose needn't repeat them: within its word budget, every `nh` command it names exists with that action and those
options, it never names the old `wk` command, and every skill reference file is pointed to by its skill."""

import argparse
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["NH_AUTO_UPDATE"] = "0"

from wk import check, cli  # noqa: E402

KIT = Path(__file__).resolve().parents[1]
TEXT = ("skills", "docs", "templates", "toolkits", "apps")  # folders whose .md files agents read
TOP = ("AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md", "README.md")
PLANNED = {"log"}  # commands a skill names for a mode that is off and not built yet (the WWID responder)
SPAN = re.compile(r"`(nh [^`]+)`")
OLD = re.compile(r"(?<![\w./-])(?<!-m )wk (?:" + "|".join(
    sorted(next(a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction)).choices)) + r")\b")


def text_files(top: Path) -> list[Path]:
    files = [top / n for n in TOP if (top / n).is_file()]
    for d in TEXT:
        files += sorted((top / d).rglob("*.md"))
    return files


def _lines(top: Path):
    for f in text_files(top):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            yield f"{f.relative_to(top).as_posix()}:{n}", line


def unknown_commands(top: Path) -> list[str]:
    """Each `nh ...` in backticks whose command, action (a positional with choices) or --option the CLI lacks."""
    p = cli.parser()
    subs = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction)).choices
    every = {o for a in p._actions for o in a.option_strings}
    found = []
    for where, line in _lines(top):
        for m in SPAN.finditer(line):
            words = m.group(1).split()
            cmd = words[1] if len(words) > 1 else ""
            if not re.fullmatch(r"[a-z][a-z-]*", cmd) or cmd in PLANNED:
                continue  # `nh <command>`, `nh --version`: placeholders and the launcher's own options
            if cmd not in subs:
                found.append(f"{where}: no command `nh {cmd}`")
                continue
            sp = subs[cmd]
            options = every | {o for a in sp._actions for o in a.option_strings}
            actions = [a for a in sp._actions if not a.option_strings and a.choices]
            if actions and len(words) > 2 and re.fullmatch(r"[a-z][a-z-]*", words[2]) \
                    and words[2] not in actions[0].choices:
                found.append(f"{where}: `nh {cmd}` has no action {words[2]}")
            for w in words[2:]:
                flag = w.split("=")[0].rstrip(",.;:)")
                if re.fullmatch(r"--[a-z][a-z-]*", flag) and flag not in options:
                    found.append(f"{where}: `nh {cmd}` has no option {flag}")
    return found


def old_name(top: Path) -> list[str]:
    """Each place the text runs a command by the old `wk` name instead of `nh`."""
    return [where for where, line in _lines(top) if OLD.search(line)]


def unreferenced(top: Path) -> list[str]:
    """Each skill reference file (a .md beside a SKILL.md) that no file of the kit's skills names: no agent is ever
    told to read it, so it is dead prose."""
    skills = sorted((top / "skills").glob("*/SKILL.md"))
    named = " ".join(f.read_text(encoding="utf-8") for s in skills for f in s.parent.glob("*.md"))
    return [f.relative_to(top).as_posix() for s in skills for f in sorted(s.parent.glob("*.md"))
            if f.name != "SKILL.md" and f"`{f.name}`" not in named]


class KitText(unittest.TestCase):
    def test_the_kits_own_instructions_stay_within_their_word_budget(self):
        self.assertEqual(check.long_instructions(KIT), [])

    def test_every_nh_command_the_text_names_exists(self):
        self.assertEqual(unknown_commands(KIT), [])

    def test_the_text_never_runs_the_old_wk_name(self):
        self.assertEqual(old_name(KIT), [])

    def test_every_skill_reference_file_is_pointed_to(self):
        self.assertEqual(unreferenced(KIT), [])


class Checks(unittest.TestCase):
    """Each check finds what it is for, in a made-up kit."""

    def setUp(self):
        self.top = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top, ignore_errors=True)
        (self.top / "skills" / "close").mkdir(parents=True)

    def write(self, rel: str, text: str):
        (self.top / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.top / rel).write_text(text, encoding="utf-8")

    def test_a_wrong_command_action_or_option_is_found(self):
        self.write("skills/close/SKILL.md", "Run `nh pice add`, then `nh piece sett P3`, then `nh piece set P3 --nmae x`."
                                            "\nFine: `nh piece set <repo> <product> P3 --state done`, `nh <command>`, "
                                            "`nh --version`, `nh check --fix`, `nh log`.\n")
        self.assertEqual(unknown_commands(self.top), [
            "skills/close/SKILL.md:1: no command `nh pice`",
            "skills/close/SKILL.md:1: `nh piece` has no action sett",
            "skills/close/SKILL.md:1: `nh piece` has no option --nmae"])

    def test_the_old_name_is_found_but_the_module_and_folder_are_not(self):
        self.write("docs/guide.md", "Run wk piece list.\nRun `py -m wk check` or edit wk/work.py; `wk` is the old name.\n")
        self.assertEqual(old_name(self.top), ["docs/guide.md:1"])

    def test_a_reference_file_no_skill_names_is_found(self):
        self.write("skills/close/SKILL.md", "Read `steps.md` first.\n")
        self.write("skills/close/steps.md", "Steps.\n")
        self.write("skills/close/old.md", "Nobody reads this.\n")
        self.assertEqual(unreferenced(self.top), ["skills/close/old.md"])

    def test_text_over_its_budget_is_found(self):
        self.write("skills/close/SKILL.md", "word " * (check.WORD_BUDGET["skill"] + 1))
        self.assertEqual(check.long_instructions(self.top),
                         [("skills/close/SKILL.md", check.WORD_BUDGET["skill"] + 1, check.WORD_BUDGET["skill"])])


if __name__ == "__main__":
    unittest.main()
