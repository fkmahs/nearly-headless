"""Check the compact-window warning and transcript cache with made-up records."""

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["NH_AUTO_UPDATE"] = "0"

from wk import check, core, upkeep, usage  # noqa: E402

SUP = "11111111-2222-3333-4444-555555555555"   # the desktop app's chat id in the supervisor link
CLI = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"   # the Claude Code session it runs
OTHER = "99999999-8888-7777-6666-555555555555"
NOW = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)


def ts(hours_ago: float) -> str:
    return (NOW - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")


def call(mid, hours_ago, model="claude-opus-5-5", inp=10, read=0, write=0, hour=0):
    usage_ = {"input_tokens": inp, "cache_read_input_tokens": read, "cache_creation_input_tokens": write,
              "cache_creation": {"ephemeral_1h_input_tokens": hour}}
    return {"type": "assistant", "timestamp": ts(hours_ago),
            "message": {"id": mid, "model": model, "role": "assistant", "content": [{"type": "text", "text": "x"}],
                        "usage": usage_}}


def compacted(hours_ago):
    return {"type": "system", "subtype": "compact_boundary", "timestamp": ts(hours_ago)}


def write(path: Path, lines: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    os.utime(path, (NOW.timestamp(), NOW.timestamp()))  # last written at NOW, like a chat in use then
    return path


class Usage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.claude = self.tmp / "claude"  # stands in for ~/.claude
        self.root = self.claude / "projects"
        self.apps = [self.tmp / "app" / "claude-code-sessions"]
        write(self.apps[0] / "org" / "acct" / f"local_{SUP}.json", [])
        (self.apps[0] / "org" / "acct" / f"local_{SUP}.json").write_text(
            json.dumps({"sessionId": f"local_{SUP}", "cliSessionId": CLI}), encoding="utf-8")
        (self.claude).mkdir(parents=True, exist_ok=True)
        (self.claude / "settings.json").write_text(json.dumps({upkeep.WINDOW: 1000}), encoding="utf-8")
        self.real = upkeep.claude_dir, usage.app_sessions, usage.Records.at
        upkeep.claude_dir = lambda: self.claude
        usage.app_sessions = lambda: self.apps
        self.records = usage.Records(self.tmp / "cache.json")
        usage.Records.at = lambda cache=None: self.records
        self.s = {}

    def tearDown(self):
        upkeep.claude_dir, usage.app_sessions, usage.Records.at = self.real

    def chat(self, sid, lines):
        return write(self.root / "C--repo" / f"{sid}.jsonl", lines)

    def builder(self, sid, name, lines, what="Build the export"):
        path = write(self.root / "C--repo" / sid / "subagents" / f"{name}.jsonl", lines)
        path.with_suffix(".meta.json").write_text(json.dumps({"description": what}), encoding="utf-8")
        return path

    # ---------------------------------------------------------------- parsing

    def test_a_call_logged_once_per_block_counts_once_and_cache_writes_keep_their_kind(self):
        path = self.chat(CLI, [call("m1", 5, inp=3, read=100, write=40, hour=30),
                               call("m1", 5, inp=3, read=100, write=40, hour=30),
                               call("m2", 4, model="<synthetic>"), compacted(3), {"type": "user"}, "not json"])
        data = usage.parse(path)
        self.assertEqual(list(data["rows"]), ["m1"])
        row = data["rows"]["m1"]
        self.assertEqual(row[usage.IN:], [3, 100, 10, 30])
        self.assertEqual(usage.context(row), 143)
        self.assertEqual(data["compacts"], [ts(3)])
    # ---------------------------------------------------------------- the memory flag

    def test_breaches_end_at_a_compaction_or_a_call_back_under_the_limit(self):
        data = usage.parse(self.chat(OTHER, [
            call("a", 10, read=900), call("b", 9, read=1200), call("c", 8, read=1500), compacted(7.5),
            call("d", 7, read=1100), call("e", 6, read=200), call("f", 5, read=1050)]))
        found = usage.breaches(data, 1000)
        self.assertEqual([(b["start"], b["peak"]) for b in found], [(ts(9), 1510), (ts(7), 1110), (ts(5), 1060)])

    def test_the_supervisor_chat_and_its_builders_past_the_window_are_found_by_their_link(self):
        self.chat(CLI, [call("s1", 30, read=500), call("s2", 20, read=2000), call("s3", 19, read=2500), compacted(18)])
        self.builder(CLI, "agent-x1", [call("b1", 10, read=1500)], what="Build the export")
        self.builder(CLI, "agent-x2", [call("b2", 10, read=900)], what="Fine builder")
        self.chat(OTHER, [call("o1", 5, read=5000)])  # no list's supervisor: not this list's business
        link = f"claude://claude.ai/epitaxy/local_{SUP}"
        hits = usage.memory(self.s, "acme", "reports", link, now=NOW, apps=self.apps)
        self.assertEqual([(h["chat"], h["peak"]) for h in hits],
                         [('builder "Build the export"', 1510), ("supervisor chat", 2510)])
        # older than FLAG_DAYS: quiet again, with nothing to acknowledge
        self.assertEqual(usage.memory(self.s, "acme", "reports", link, now=NOW + timedelta(days=3), apps=self.apps), [])
        # no compact window in Claude's settings: nothing to measure against
        (self.claude / "settings.json").write_text("{}", encoding="utf-8")
        self.assertEqual(usage.memory(self.s, "acme", "reports", link, now=NOW, apps=self.apps), [])

    def test_wk_check_names_the_chat_in_plain_words(self):
        self.chat(CLI, [call("s1", 1, read=3000)])
        found = check._memory(self.s, "acme", "reports", f"local_{SUP}", now=NOW)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["kind"], "memory")
        self.assertIn("acme reports supervisor chat: went past the 1K memory limit without compacting (up to 3K",
                      check.line(found[0]))
        self.assertEqual(check._memory(self.s, "acme", "reports", "", now=NOW), [])

    def test_a_transcript_is_parsed_again_only_when_it_changed(self):
        path = self.chat(CLI, [call("s1", 1)])
        parsed, real = [], usage.parse
        usage.parse = lambda p: parsed.append(p) or real(p)
        try:
            self.records.read([path])
            usage.Records(self.tmp / "cache.json").read([path])  # a later run, from the cache file
            self.assertEqual(len(parsed), 1)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(call("s2", 0)) + "\n")
            self.assertEqual(set(self.records.read([path])[core.posix(path)]["rows"]), {"s1", "s2"})
            self.assertEqual(len(parsed), 2)
        finally:
            usage.parse = real


if __name__ == "__main__":
    unittest.main()
