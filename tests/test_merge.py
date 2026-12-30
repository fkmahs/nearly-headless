"""nh merge and its hook, against throwaway repositories: gh is faked (its merge makes a real merge commit on a bare
origin); git is real. No real repo or remote is touched."""

import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["NH_AUTO_UPDATE"] = "0"

from wk import cli, core, merge, turns, upkeep, work  # noqa: E402

BODY = "## What was wrong\nx\n## What changed\nx\n## How it was tested\nx\n## What it means for you\nx\n"
GREEN = [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SUCCESS", "workflowName": "tests"}]


def sh(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(where, name, text, push=None):
    (where / name).write_text(text, encoding="utf-8")
    sh(where, "add", "-A")
    sh(where, "commit", "-q", "-m", f"change {name}")
    if push:
        sh(where, "push", "-q", "-u", "origin", push)
    return sh(where, "rev-parse", "HEAD")


class Merge(unittest.TestCase):
    """An app repo with an origin, a builder worktree on feat-a with PR #7 open, and a fake gh."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.origin = self.tmp / "origin.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(self.origin)], check=True, capture_output=True)
        self.app = self.tmp / "app"
        self.app.mkdir()
        sh(self.app, "init", "-q", "-b", "main")
        sh(self.app, "config", "user.name", "t")
        sh(self.app, "config", "user.email", "t@example.org")
        commit(self.app, "VERSION", "1.2.3\n")
        commit(self.app, "README.md", "app\n")
        sh(self.app, "remote", "add", "origin", str(self.origin))
        sh(self.app, "push", "-q", "-u", "origin", "main")
        self.settings = self.tmp / "settings.toml"
        self.settings.write_text(f'owner = "Pat Lee"\n\n[repos.app]\npath = "{core.posix(self.app)}"\n'
                                 'release = []\n', encoding="utf-8")
        self.wt = self.tmp / "wa"
        sh(self.app, "worktree", "add", "-q", "-b", "feat-a", str(self.wt))
        self.head = commit(self.wt, "code.py", "print('new')\n", push="feat-a")
        self.pr = {"state": "OPEN", "headRefOid": self.head, "headRefName": "feat-a", "baseRefName": "main",
                   "url": "https://github.com/acme/app/pull/7", "statusCheckRollup": GREEN, "comments": [],
                   "mergeCommit": None, "title": "Faster export", "body": BODY, "createdAt": "2026-01-01T00:00:00Z",
                   "reviews": []}
        self.calls, self.extra = [], None
        self.real = turns._gh
        turns._gh = self.gh

    def tearDown(self):
        turns._gh = self.real

    def gh(self, cwd, *args):
        self.calls.append(args)
        if args[:2] == ("pr", "view"):
            return json.dumps(self.pr)
        if args[:2] == ("pr", "comment"):
            self.pr["comments"].append({"body": args[args.index("--body") + 1], "author": {"login": "the-bot"}})
            return ""
        if args[:2] == ("pr", "merge"):
            assert "--squash" not in args and "--rebase" not in args
            assert args[args.index("--match-head-commit") + 1] == self.pr["headRefOid"]
            work_ = self.tmp / "github"
            subprocess.run(["git", "clone", "-q", str(self.origin), str(work_)], check=True, capture_output=True)
            sh(work_, "config", "user.name", "gh")
            sh(work_, "config", "user.email", "gh@example.org")
            sh(work_, "merge", "-q", "--no-ff", "-m", "Merge pull request #7", "origin/feat-a")
            if self.extra:  # GitHub's merge holding something else than the approved code
                (work_ / "code.py").write_text(self.extra, encoding="utf-8")
                sh(work_, "commit", "-q", "-a", "--amend", "--no-edit")
            sh(work_, "push", "-q", "origin", "main")
            self.pr |= {"state": "MERGED", "mergeCommit": {"oid": sh(work_, "rev-parse", "HEAD")}}
            return ""
        if args[:2] == ("api", "user"):
            return "the-bot\n"
        if args[0] == "api":
            return "[]"
        raise AssertionError(args)

    def nh(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--settings", str(self.settings), "--cwd", str(self.app), *argv])
        return code, out.getvalue() + err.getvalue()

    def merged(self):
        return any(a[:2] == ("pr", "merge") for a in self.calls)

    def test_dry_run_prints_the_steps_and_does_nothing(self):
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head[:9], "--piece", "P1", "--release", "v1.2.3",
                            "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.calls, [])
        for step in ("approve: post 'Approved by the owner: merge @", "gate: nh gate fresh --pr 7", "ci:",
                     "version: the version file says 1.2.3", "merge: gh pr merge 7 --merge --match-head-commit",
                     "same:", "teardown:", "piece: set P1 to merged", "tag: git tag v1.2.3", "never: no production"):
            self.assertIn(step, out)

    def test_happy_path_merges_tears_down_sets_the_piece_and_tags(self):
        self.nh("product", "add", "app", "reports", "--line", "Monthly reports")
        self.nh("piece", "add", "app", "reports", "Faster export")
        self.nh("piece", "set", "app", "reports", "P1", "--pr", "7", "--branch", "feat-a")
        # A legacy note cannot block a merge or release.
        self.assertEqual(self.nh("piece", "note", "app", "reports", "P1", "--add", "Started")[0], 0)
        sh(self.wt, "merge", "-q", "origin/main")  # the list's own commits on main: taken, as a builder would
        self.head = sh(self.wt, "rev-parse", "HEAD")
        sh(self.wt, "push", "-q", "origin", "feat-a")
        self.pr["headRefOid"] = self.head
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head[:9], "--piece", "P1", "--release", "v1.2.3")
        self.assertEqual(code, 0, out)
        steps = [x.split(":")[0].split()[-1] for x in out.splitlines() if x.startswith("ok")]
        self.assertEqual(steps, ["approve", "gate", "ci", "version", "merge", "same", "piece", "tag", "teardown"])
        self.assertIn("Not done: no production deploy", out)
        self.assertEqual(self.pr["comments"][0]["body"], f"Approved by the owner: merge @ {self.head[:9]}")
        oid = self.pr["mergeCommit"]["oid"]
        self.assertEqual(sh(self.origin, "rev-parse", "v1.2.3^{commit}"), oid)  # on the merge commit, not HEAD
        self.assertFalse(self.wt.exists())
        self.assertEqual(sh(self.app, "branch", "--list", "feat-a"), "")
        self.assertEqual(sh(self.app, "ls-remote", "--heads", "origin", "feat-a"), "")
        row = work.pieces(work.Repo(__import__("wk").settings.load(self.settings), "app"), "reports")[0]
        self.assertEqual((row["state"], row["approved"]), ("merged", self.head[:9]))
        # a second run finds the PR merged at the approved code and finishes again, changing nothing
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head[:9], "--piece", "P1", "--release", "v1.2.3")
        self.assertEqual(code, 0, out)
        self.assertIn("is already merged", out)
        self.assertIn("(it was already there)", out)
        self.assertIn("feat-a was already gone here and on origin", out)
        self.assertEqual(len(self.pr["comments"]), 1)
        self.assertEqual(sum(a[:2] == ("pr", "merge") for a in self.calls), 1)

    def test_a_rerun_after_a_stop_after_the_merge_resumes_and_finishes(self):
        self.settings.write_text(self.settings.read_text(encoding="utf-8").replace(
            "release = []", 'release = ["command-center"]'), encoding="utf-8")

        def down(v, **k):
            raise turns.Refused("the command center still shows 1.2.2")
        with mock.patch.object(merge, "command_center", down):
            code, out = self.nh("merge", "--pr", "7", "--sha", self.head, "--release", "v1.2.3")
        self.assertEqual(code, 1)
        self.assertIn("STOP  release:", out)
        self.assertTrue(self.wt.exists())  # teardown comes after the release
        with mock.patch.object(merge, "command_center", lambda v, **k: f"shows {v}"):
            code, out = self.nh("merge", "--pr", "7", "--sha", self.head, "--release", "v1.2.3")
        self.assertEqual(code, 0, out)
        self.assertIn("ok    tag: v1.2.3", out)
        self.assertIn("ok    release: shows 1.2.3", out)
        self.assertFalse(self.wt.exists())
        self.assertEqual(sum(a[:2] == ("pr", "merge") for a in self.calls), 1)

    def test_a_pr_merged_at_other_code_than_approved_stops(self):
        self.pr |= {"state": "MERGED", "mergeCommit": {"oid": self.head}}
        code, out = self.nh("merge", "--pr", "7", "--sha", "abcdef1")
        self.assertEqual(code, 1)
        self.assertIn("STOP  approve:", out)
        self.assertIn("not at the approved abcdef1", out)

    def test_a_carried_over_yes_counts_for_a_resume_only_from_the_gh_account_nh_merge_runs_as(self):
        old = "abcdef1"
        self.pr |= {"state": "MERGED", "mergeCommit": {"oid": self.head},
                    "comments": [{"body": merge._carried(old, self.head), "author": {"login": "a-commenter"}}]}
        code, out = self.nh("merge", "--pr", "7", "--sha", old)
        self.assertEqual(code, 1)
        self.assertIn("STOP  approve:", out)
        self.pr["comments"][0]["author"]["login"] = "The-Bot"
        code, out = self.nh("merge", "--pr", "7", "--sha", old)
        self.assertIn("ok    approve: PR #7 is already merged", out)

    def test_run_from_the_prs_own_worktree_leaves_its_local_part_and_succeeds(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--settings", str(self.settings), "--cwd", str(self.wt), "merge", "--pr", "7", "--sha",
                             self.head])
        said = out.getvalue() + err.getvalue()
        self.assertEqual(code, 0, said)
        self.assertIn("LEFT  teardown: nh merge ran inside", said)
        self.assertIn("git worktree remove", said)
        self.assertTrue(self.wt.exists())
        self.assertEqual(sh(self.app, "ls-remote", "--heads", "origin", "feat-a"), "")

    def test_a_branch_checked_out_in_the_main_checkout_is_left_with_the_command(self):
        sh(self.app, "worktree", "remove", str(self.wt))
        sh(self.app, "checkout", "-q", "feat-a")
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head)
        self.assertEqual(code, 0, out)
        self.assertIn("LEFT  teardown: feat-a is checked out in the repo's main checkout", out)
        self.assertIn("git switch main", out)
        self.assertEqual(sh(self.app, "branch", "--show-current"), "feat-a")  # never switched

    def test_release_refuses_in_a_repo_whose_settings_name_no_release_steps(self):
        self.settings.write_text(self.settings.read_text(encoding="utf-8").replace("release = []\n", ""),
                                 encoding="utf-8")
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head, "--release", "v1.2.3")
        self.assertNotEqual(code, 0)
        self.assertIn("A pushed tag can trigger a deploy", out)
        self.assertEqual(self.calls, [])

    def test_the_version_is_read_from_its_field_not_any_quoted_match(self):
        self.assertEqual(merge.version_in("wk/__init__.py", 'OLD = "1.2.3"\n__version__ = "1.2.4"\n'), "1.2.4")
        self.assertEqual(merge.version_in("package.json", '{"name": "1.2.3", "version": "2.0.0"}'), "2.0.0")
        self.assertEqual(merge.version_in("pyproject.toml", 'name = "1.2.3"\nversion = "3.1.0"\n'), "3.1.0")
        self.assertEqual(merge.version_in("VERSION", "1.2.3\n"), "1.2.3")

    def test_a_carried_over_yes_already_on_the_pr_is_not_posted_again(self):
        old = "abcdef1"
        self.pr["comments"] = [{"body": f"Approved by the owner: merge @ {old}"}, {"body": merge._carried(old, self.head)}]
        with mock.patch.object(turns, "gate_fresh", lambda *a: {"head": self.head[:12]}):
            code, out = self.nh("merge", "--pr", "7", "--sha", old)
        self.assertEqual(code, 0, out)
        self.assertFalse(any(a[:2] == ("pr", "comment") for a in self.calls))

    def test_gate_refusal_stops_before_the_merge(self):
        commit(self.app, "code.py", "print('main')\n")
        sh(self.app, "push", "-q", "origin", "main")  # main changed the PR's own file
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head)
        self.assertEqual(code, 1)
        self.assertIn("ok    approve:", out)
        self.assertIn("STOP  gate:", out)
        self.assertIn("lacks the latest main", out)
        self.assertFalse(self.merged())

    def test_red_ci_stops_before_the_merge(self):
        self.pr["statusCheckRollup"] = [GREEN[0] | {"conclusion": "FAILURE"}]
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head)
        self.assertEqual(code, 1)
        self.assertIn("STOP  ci: not green", out)
        self.assertFalse(self.merged())

    def ci_file(self, text):
        """The repo's workflow on main, taken into the PR's branch."""
        (self.app / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
        commit(self.app, ".github/workflows/tests.yml", text, push="main")
        sh(self.wt, "merge", "-q", "--no-edit", "origin/main")

    def test_a_markdown_pr_with_no_test_run_stops_where_ci_tests_markdown_or_cant_be_read(self):
        sh(self.wt, "rm", "-q", "code.py")
        commit(self.wt, "guide.md", "x\n")
        for text in ("on: pull_request\n", "on: {pull_request: {paths-ignore: ['**.md']}}\n"):
            self.ci_file(text)
            sh(self.wt, "push", "-q", "origin", "feat-a")
            self.pr |= {"headRefOid": sh(self.wt, "rev-parse", "HEAD"), "statusCheckRollup": []}
            code, out = self.nh("merge", "--pr", "7", "--sha", self.pr["headRefOid"])
            self.assertEqual(code, 1)
            self.assertIn(f"STOP  ci: not green on {self.pr['headRefOid'][:12]}: {turns.NO_TESTS}", out)
        self.assertFalse(self.merged())

    def test_no_test_run_merges_only_when_the_pr_changes_nothing_but_markdown(self):
        self.ci_file('on:\n  pull_request:\n    paths-ignore: ["**.md"]\n')
        self.head = commit(self.wt, "code.py", "print('newer')\n", push="feat-a")
        self.pr["headRefOid"] = self.head
        self.pr["statusCheckRollup"] = []
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head)  # code.py
        self.assertEqual(code, 1)
        self.assertIn("STOP  ci: not green", out)
        self.head = commit(self.wt, "guide.md", "x\n", push="feat-a")  # markdown beside it: still ordinary
        self.pr["headRefOid"] = self.head
        self.assertIn("STOP  ci: not green", self.nh("merge", "--pr", "7", "--sha", self.head)[1])
        sh(self.wt, "rm", "-q", "code.py")
        self.head = commit(self.wt, "guide.md", "y\n", push="feat-a")
        self.pr["headRefOid"] = self.head
        self.pr["statusCheckRollup"] = [GREEN[0] | {"conclusion": "FAILURE"}]
        self.assertIn("STOP  ci: not green", self.nh("merge", "--pr", "7", "--sha", self.head)[1])
        self.pr["statusCheckRollup"] = [GREEN[0] | {"status": "IN_PROGRESS", "conclusion": ""}]
        self.assertIn("still running", self.nh("merge", "--pr", "7", "--sha", self.head)[1])
        self.assertFalse(self.merged())
        self.pr["statusCheckRollup"] = []
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head)
        self.assertEqual(code, 0, out)
        self.assertIn(f"ok    ci: {turns.ONLY_TEXT} on {self.head[:12]}", out)

    def test_a_head_that_moved_past_the_approved_sha_stops(self):
        approved = self.head
        self.pr["headRefOid"] = commit(self.wt, "code.py", "print('later')\n", push="feat-a")
        code, out = self.nh("merge", "--pr", "7", "--sha", approved)
        self.assertEqual(code, 1)
        self.assertIn("STOP  gate:", out)
        self.assertIn("does not carry over", out)
        self.assertFalse(self.merged())

    def test_a_merge_that_isnt_the_approved_code_stops_before_teardown(self):
        self.extra = "print('something else')\n"
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head)
        self.assertEqual(code, 1)
        self.assertIn("STOP  same:", out)
        self.assertTrue(self.wt.exists())  # nothing torn down

    def test_a_version_file_that_disagrees_stops_before_the_merge(self):
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head, "--release", "v1.2.4")
        self.assertEqual(code, 1)
        self.assertIn("STOP  version: VERSION at", out)
        self.assertFalse(self.merged())

    def test_a_branch_with_work_outside_main_is_kept(self):
        commit(self.wt, "more.py", "x\n")  # committed after the PR's head, never pushed
        code, out = self.nh("merge", "--pr", "7", "--sha", self.head)
        self.assertEqual(code, 1)
        self.assertIn("ok    merge:", out)
        self.assertIn("ok    same:", out)
        self.assertIn("STOP  teardown: feat-a has commits that aren't in origin/main", out)
        self.assertTrue(self.wt.exists())
        self.assertEqual(sh(self.app, "branch", "--list", "feat-a").strip(" *+"), "feat-a")

    def test_release_steps_run_after_the_tag(self):
        self.settings.write_text(self.settings.read_text(encoding="utf-8").replace(
            "release = []", 'release = ["command-center"]'), encoding="utf-8")
        with mock.patch.object(merge, "command_center", lambda v, **k: f"shows {v}"):
            code, out = self.nh("merge", "--pr", "7", "--sha", self.head, "--release", "v1.2.3")
        self.assertEqual(code, 0, out)
        self.assertIn("ok    release: shows 1.2.3", out)


class Guard(unittest.TestCase):
    """The PreToolUse hook: a merge outside nh merge is refused in any chat, on the repos nh manages."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = self.tmp / "settings.toml"
        remotes = {"app": "https://github.com/Acme/app.git", "kit": "git@github.com:acme/kit.git",
                   "clone": "https://github.com/acme/app", "other": "https://github.com/else/lib.git", "none": ""}
        for name, url in remotes.items():
            sh(self.tmp, "init", "-q", name)
            if url:
                sh(self.tmp / name, "remote", "add", "origin", url)
        self.app, self.other = self.tmp / "app", self.tmp / "other"
        at = lambda n: core.posix(self.tmp / n)  # noqa: E731
        self.settings.write_text(f'kit = "{at("kit")}"\n[repos.app]\npath = "{at("app")}"\n', encoding="utf-8")

    def feed(self, text):
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(text)), redirect_stdout(out), \
                mock.patch.dict(os.environ, {"GH_REPO": ""}):
            code = cli.main(["--settings", str(self.settings), "merge-guard"])
        self.assertEqual(code, 0)
        return out.getvalue()

    def run_hook(self, command, cwd=None, **more):
        return self.feed(json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
                                     "tool_input": {"command": command}, "cwd": str(cwd or self.app)} | more))

    def tool(self, cwd=None, name="mcp__t3-code__pull_request_merge", **given):
        return self.run_hook("", cwd, tool_name=name, tool_input={"expectedHeadSha": "abc1234"} | given)

    def log(self):
        return (self.tmp / "merge-guard.log").read_text(encoding="utf-8")

    def test_a_raw_merge_is_refused_in_any_chat_and_in_a_subagent(self):
        decision = json.loads(self.run_hook("cd . && gh pr merge 7 --merge"))["hookSpecificOutput"]
        self.assertEqual((decision["hookEventName"], decision["permissionDecision"]), ("PreToolUse", "deny"))
        self.assertIn("nh merge --pr N --sha S", decision["permissionDecisionReason"])
        self.assertNotIn("couldn't tell", decision["permissionDecisionReason"])
        self.assertIn("deny\tcd . && gh pr merge 7 --merge", self.log())
        self.assertIn('"deny"', self.run_hook("gh pr merge 7", agent_id="a1"))
        for folder in ("kit", "clone"):  # the kit itself, and a second clone of a managed repo
            self.assertIn('"deny"', self.run_hook("gh pr merge 7", self.tmp / folder), folder)

    def test_an_apps_own_merge_tool_is_refused_with_no_escape_offered(self):
        for said in (self.tool(repository="acme/app", number=7), self.tool(number=7),
                     self.tool(self.other, repository="https://github.com/acme/app"),
                     self.tool(self.other, name="mcp__t3_code__pull_request_merge", repository="ACME/app"),  # Codex's spelling
                     self.tool(self.other, name="mcp__github__merge_pull_request", owner="acme", repo="app")):
            reason = json.loads(said)["hookSpecificOutput"]["permissionDecisionReason"]
            self.assertIn("nh merge --pr N --sha S", reason)
            self.assertNotIn(merge.ESCAPE, reason)
        self.assertIn("deny\tmcp__t3-code__pull_request_merge", self.log())
        self.assertEqual(self.tool(repository="else/lib"), "")
        self.assertEqual(self.tool(self.other, number=7), "")
        self.assertEqual(self.tool(name="mcp__t3-code__pull_request_read", number=7), "")

    def test_a_raw_merge_with_gh_flags_or_in_powershell_is_refused_but_its_words_in_text_are_not(self):
        for command in ("gh -R acme/app pr merge 14 --merge", "gh --repo acme/app pr merge 14",
                        "cd .; if ($?) { gh pr merge 14 }", "FOO=1 gh pr merge 14"):
            self.assertIn('"deny"', self.run_hook(command), command)
        self.assertIn('"deny"', self.run_hook("gh pr merge 14", tool_name="PowerShell"))
        encoded = __import__("base64").b64encode("gh pr merge 5".encode("utf-16-le")).decode()
        for command in ("& gh pr merge 5", r"& 'C:\Program Files\GitHub CLI\gh.exe' pr merge 5",
                        "bash -c 'gh pr merge 5'", 'pwsh -Command "gh pr merge 5"', "bash -lc 'cd . && gh pr merge 5'",
                        "pwsh -NoProfile -EncodedCommand " + encoded, "cmd /c gh pr merge 5",
                        "$(gh pr merge 5)", "(gh pr merge 5)", "{ gh pr merge 5; }", "if (1) { gh pr merge 5 }",
                        "env gh pr merge 5", "xargs gh pr merge", "time gh pr merge 5", "sudo -E gh pr merge 5"):
            self.assertIn('"deny"', self.run_hook(command), command)
        for command in ('grep -n "gh pr merge" skills/supervisor/merge.md', 'git commit -m "use gh pr merge less"',
                        "echo 'gh pr merge 7'", "gh pr merge --help", "bash -c 'grep \"gh pr merge\" x'",
                        "bash script.sh"):
            self.assertEqual(self.run_hook(command), "", command)

    def test_a_repo_nh_doesnt_manage_is_let_through(self):
        other = core.posix(self.other)
        for command in ("gh pr merge 7 -R else/lib", "gh -R else/lib pr merge 7", f'cd "{other}" && gh pr merge 7',
                        "GH_REPO=else/lib gh pr merge 7", "gh pr merge https://github.com/else/lib/pull/7 --merge"):
            self.assertEqual(self.run_hook(command), "", command)
        self.assertEqual(self.run_hook("gh pr merge 7", self.other), "")
        app = core.posix(self.app)
        for command in ("gh pr merge 7 -R acme/app", f"cd {app}; gh pr merge 7", f"(cd {app} && gh pr merge 7)",
                        "gh pr merge https://github.com/acme/app/pull/7", "gh pr merge 1; gh pr merge 2 -R acme/app"):
            self.assertIn('"deny"', self.run_hook(command, self.other), command)
        for command in (f"(cd {other} && ls); gh pr merge 7",  # the merge itself still runs here
                        'gh pr merge 7 --body "as https://github.com/else/lib/pull/3 did"'):
            self.assertIn('"deny"', self.run_hook(command), command)

    def test_a_repo_it_cant_tell_is_refused_and_says_how_to_name_it(self):
        for command in ('cd "$DIR" && gh pr merge 7', "gh pr merge 7 -R $REPO", "popd; gh pr merge 7"):
            self.assertIn("couldn't tell which repo", self.run_hook(command, self.other), command)
        self.assertIn("(repository)", self.tool(self.tmp / "none", number=7))
        self.settings.write_text("", encoding="utf-8")  # nh manages nothing here: nothing to guard
        self.assertEqual(self.run_hook('cd "$DIR" && gh pr merge 7'), "")

    def test_the_repo_named_wins_over_the_folder_however_it_is_quoted_or_wrapped(self):
        for args in ('--body "done" -R "{}"', '--subject "x" --repo "{}"', "--body 'a b' --repo='{}' -t \"c d\"", "-sdR {}",
                     "\\\n  --merge \\\n  --repo {}", "\\\r\n  -R {}", '--body "it said \\"-R no/no\\"" -R {}',
                     '--body "$(cat notes.md)" -R {}', "$(gh pr list -q x) -R {}", "-b https://github.com/x/y/pull/1 -R {}"):
            command = "gh pr merge 5 " + args
            self.assertIn('"deny"', self.run_hook(command.format("acme/app"), self.other), command)
            self.assertEqual(self.run_hook(command.format("else/lib")), "", command)
        for args in ("`\n  --repo {}", "`\r\n -R '{}'", "(gh pr list -q x) -R {}", '--body "say `"hi`"" -R {}'):
            command = "gh pr merge 5 " + args
            self.assertIn('"deny"', self.run_hook(command.format("acme/app"), self.other, tool_name="PowerShell"), command)
            self.assertEqual(self.run_hook(command.format("else/lib"), tool_name="PowerShell"), "", command)

    def test_a_merge_counts_whatever_wraps_it(self):
        for command in ("for n in 5 6; do gh pr merge $n --merge; done", "if true; then gh pr merge 5; fi",
                        "timeout 60 gh pr merge 5", "timeout -k 5 60 gh pr merge 5", "gh pr view 5 & gh pr merge 5",
                        "! gh pr merge 5", "while ! gh pr merge 5; do sleep 9; done", "gh pr view 5 2>&1 && gh pr merge 5",
                        'out="$(gh pr merge 5 2>&1)"', 'echo "$(gh pr merge 5)"', "echo `gh pr merge 5`", 'eval "gh pr merge 5"',
                        "echo 5 | xargs -I{} gh pr merge {}", "gh pr -R acme/app merge 5", "f() { gh pr merge 5; }; f",
                        "bash <<EOF\ngh pr merge 5\nEOF", "cat > $S/m.sh <<'EOF'\ngh pr merge $1\nEOF\nsh $S/m.sh 5",
                        "cat <<EOF > m.sh\ngh pr merge 5\nEOF\nchmod +x m.sh && ./m.sh", "bash -c \"bash -c 'gh pr merge 5'\"", "echo it's; gh pr merge 5",
                        "echo 'gh pr merge 5' | sh", "printf 'gh pr merge 5\\n' | bash -s", "echo gh pr merge 5 | sudo bash",
                        'bash <<< "gh pr merge 5"', 'bash <<<"gh pr merge 5"',
                        "gh pr create --title 'a b' --body \"$(bash <<'EOF'\ngh pr merge 5\nEOF\n)\"",
                        '"$(' * 40 + "; gh pr merge 5"):  # quotes that never close are read once
            self.assertIn('"deny"', self.run_hook(command), command)
        for command in ("$out = gh pr merge 5 2>&1", "$out = (gh pr merge 5)", "'gh pr merge 5' | iex", "5, 6 | ForEach-Object { gh pr merge $_ }",
                        "foreach ($n in 5, 6) { gh pr merge $n }", 'try { gh pr merge 5 } catch { "no" }', 'iex "gh pr merge 5"',
                        'cd "C:\\"; gh pr merge 5'):
            self.assertIn('"deny"', self.run_hook(command, tool_name="PowerShell"), command)

    def test_a_cd_counts_only_where_it_surely_holds(self):
        app, other = core.posix(self.app), core.posix(self.other)
        self.assertIn('"deny"', self.run_hook(f'bash -c "cd {other} && ls"; gh pr merge 5'))
        self.assertEqual(self.run_hook(f'bash -c "cd {app} && ls"; gh pr merge 5', self.other), "")
        self.assertEqual(self.run_hook(f"bash -c 'cd {other} && gh pr merge 5'"), "")
        for command in (f"pwsh -WorkingDirectory {app} -Command 'gh pr merge 5'", f"env -C {app} gh pr merge 5",
                        f"if true; then cd {other}; fi; gh pr merge 5", f"{{ cd {app}; }}; gh pr merge 5"):
            self.assertIn("couldn't tell which repo", self.run_hook(command, self.other), command)

    def test_a_repo_only_the_shell_knows_is_refused(self):
        for command in ('gh pr merge 5 -R "$env:ORG/app"', "gh pr merge 5 -R (gh repo view)", "$env:GH_REPO = 'acme/app'; gh pr merge 5"):
            self.assertIn("couldn't tell which repo", self.run_hook(command, self.other, tool_name="PowerShell"), command)
        for command in ('gh pr merge 5 -R "${ORG}/app"', "gh pr merge 5 -R $(cat repo)", "export GH_REPO=acme/app; gh pr merge 5"):
            self.assertIn("couldn't tell which repo", self.run_hook(command, self.other), command)

    def test_the_words_as_text_are_let_through(self):
        for command in ("cat > notes.md <<'EOF'\nThen run:\ngh pr merge 5\nEOF\ngh pr comment 5 -F notes.md; bash x.sh", "cat <<-EOF >> run.sh\n\tgh pr merge 5\n\tEOF",
                        "git commit -m \"$(cat <<'EOF'\nDon't run\ngh pr merge 5\nEOF\n)\"", "echo gh pr merge 5",
                        "gh pr create --title 'Refuse bash -c merges' --body \"$(cat <<'EOF'\nNot\ngh pr merge 5\nEOF\n)\"",
                        "echo 'gh pr merge 5' | tee notes.md", "echo 'gh pr merge 5' | bash lint.sh", "echo 'gh pr merge 5' || bash",
                        "printf 'gh pr merge 5 -R else/lib\\n' | sh",
                        "# gh pr merge 5\nls", "gh pr comment 5 --body 'run; gh pr merge 5'", "ls # then gh pr merge 5",
                        "for f in *.md; do grep 'gh pr merge' $f; done", 'nh piece note P1 "(gh pr merge 5)"'):
            self.assertEqual(self.run_hook(command), "", command)
        self.assertEqual(self.run_hook("@'\nDon't run\ngh pr merge 5\n'@ | Set-Content x.md", tool_name="PowerShell"), "")

    def test_nh_merge_the_logged_escape_and_everything_else_go_through(self):
        for command in ("nh merge --pr 7 --sha abcdef1", "gh pr view 7", "git merge origin/main", "ls"):
            self.assertEqual(self.run_hook(command), "", command)
        self.assertFalse((self.tmp / "merge-guard.log").exists())
        self.assertEqual(self.run_hook("NH_RAW_MERGE=1 gh pr merge 7 --merge"), "")
        self.assertIn("escaped\tNH_RAW_MERGE=1", self.log())

    def test_an_ordinary_call_reads_no_settings(self):
        with mock.patch.object(merge.settings, "load", side_effect=AssertionError):
            self.assertEqual(self.run_hook("git status && ls -la"), "")
        self.assertFalse(cli._may_merge({"tool_name": "Bash", "tool_input": {"command": "git status"}}))

    @unittest.skipIf(os.name == "nt", "the shell launcher needs sh on PATH")
    def test_launcher_keeps_escaped_and_encoded_merges(self):
        launcher = Path(__file__).resolve().parents[1] / "bin" / "nh"
        env = os.environ | {"NH_SETTINGS": str(self.settings), "GH_REPO": ""}
        encoded = __import__("base64").b64encode("gh pr merge 5".encode("utf-16-le")).decode()
        for command in ("gh pr merge 5", "pwsh -EnC " + encoded):
            hook = {"cwd": str(self.app), "tool_name": "Bash", "tool_input": {"command": command}}
            data = json.dumps(hook, indent=2).replace("merge", r"m\u0065rge")
            done = subprocess.run(["sh", str(launcher), "merge-guard"], input=data, text=True,
                                  capture_output=True, env=env, check=True, cwd=self.tmp)
            self.assertIn('"deny"', done.stdout, command)

    def test_windows_launcher_falls_back_when_py_is_unusable(self):
        launcher = Path(__file__).resolve().parents[1] / "bin" / "nh"
        env = os.environ | {"OS": "Windows_NT", "NH_SETTINGS": str(self.settings), "GH_REPO": "",
                            "PATH": str(self.tmp) + os.pathsep + os.environ["PATH"]}
        data = json.dumps({"cwd": str(self.app), "tool_name": "Bash", "tool_input": {"command": "gh pr merge 5"}})
        python = core.posix(Path(sys.executable))
        fallback = self.tmp / "python3"
        fallback.write_bytes(f'#!/bin/sh\nexec "{python}" "$@"\n'.encode())
        fallback.chmod(0o755)
        for case, script in (("missing runtime", "exit 103"),
                             ("old Python", f'[ "$1" = -c ] || exit 2\nexec "{python}" -c "import sys; sys.version_info=(3,10); $2"')):
            with self.subTest(case=case):
                py = self.tmp / "py"
                py.write_bytes(f"#!/bin/sh\n{script}\n".encode())
                py.chmod(0o755)
                done = subprocess.run(["sh", str(launcher), "merge-guard"], input=data, text=True,
                                      capture_output=True, env=env, cwd=self.tmp)
                self.assertIn('"deny"', done.stdout, done.stderr)

    def test_bad_input_or_settings_let_the_call_through(self):
        for text in ("", "not json gh pr merge", "[]", "null", '{"tool_name": "Bash", "tool_input": "gh pr merge 7"}',
                     '{"tool_name": "Bash", "tool_input": {"command": ["gh", "pr", "merge"]}}', '{"tool_input": {"x": "merge"}}'):
            self.assertEqual(self.feed(text), "", text)
        self.settings.write_text("repos = [", encoding="utf-8")
        self.assertEqual(self.run_hook("gh pr merge 7"), "")

    def test_setup_installs_it_beside_the_other_hooks(self):
        self.assertIn(upkeep.MERGE_GUARD, upkeep.HOOKS)
        for name, hit in (("Bash", 1), ("PowerShell", 1), ("mcp__t3-code__pull_request_merge", 1),
                          ("mcp__t3_code__pull_request_merge", 1), ("mcp__github__merge_pull_request", 1),
                          ("BashOutput", 0), ("mcp__t3-code__pull_request_read", 0), ("Read", 0)):
            self.assertEqual(bool(re.search(upkeep.MERGE_GUARD[1], name)), bool(hit), name)


if __name__ == "__main__":
    unittest.main()
