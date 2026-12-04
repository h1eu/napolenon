import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".claude" / "tools"))
import usage  # noqa: E402


def line(mid, at, out=10, inp=1, read=100, create=5, kind="assistant"):
    return json.dumps({"type": kind, "timestamp": at, "message": {"id": mid, "usage": {
        "input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": read, "cache_creation_input_tokens": create}}})


class UsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_transcript_dir_follows_claude_code_naming(self):
        d = usage.transcript_dir(Path("/Users/a b/my_app.v2"), Path("/cfg"))
        self.assertEqual(d, Path("/cfg/projects/-Users-a-b-my-app-v2"))

    def test_missing_dir_is_none_not_zero(self):
        self.assertIsNone(usage.load(self.dir / "x"))

    def test_same_message_counted_once(self):
        """Claude Code ghi một dòng cho mỗi khối nội dung, cùng message.id và cùng usage."""
        (self.dir / "a.jsonl").write_text("\n".join([line("m1", "2026-12-01T03:00:00.000Z"),
                                                     line("m1", "2026-12-01T03:00:01.000Z"),
                                                     "dòng hỏng",
                                                     line("u1", "2026-12-01T03:00:02.000Z", kind="user")]),
                                          encoding="utf-8")
        rows = usage.load(self.dir)
        self.assertEqual(len(rows), 1)
        self.assertEqual(usage.total(rows, None), {"out": 10, "in": 6, "cache": 100})

    def test_forked_session_copy_with_zero_usage_does_not_erase_tokens(self):
        """Phiên fork/resume chép lại message với usage 0; thứ tự đọc file không được quyết định kết quả."""
        for real, copy in (("a.jsonl", "z.jsonl"), ("z.jsonl", "a.jsonl")):
            d = self.dir / real[0]
            d.mkdir()
            (d / real).write_text(line("m1", "2026-12-01T03:00:00.000Z", out=703))
            (d / copy).write_text(line("m1", "2026-12-01T03:00:00.000Z", out=0, inp=0, read=0, create=0))
            self.assertEqual(usage.total(usage.load(d), None)["out"], 703, real)

    def test_worktree_transcripts_belong_to_the_project(self):
        cfg, root = self.dir / "cfg", Path("/Users/a/app")
        main = usage.transcript_dir(root, cfg)
        wt = main.with_name(main.name + "--claude-worktrees-fix-1")
        other = main.with_name(main.name + "-old")                 # dự án khác trùng tiền tố
        for d in (main, wt, other):
            d.mkdir(parents=True)
        self.assertEqual(sorted(usage.transcript_dirs(root, cfg)), sorted([main, wt]))
        (wt / "s.jsonl").write_text(line("w1", "2026-12-01T03:00:00.000Z", out=9))
        (other / "s.jsonl").write_text(line("o1", "2026-12-01T03:00:00.000Z", out=1000))
        self.assertEqual(usage.total(usage.load(usage.transcript_dirs(root, cfg)), None)["out"], 9)

    def test_no_dirs_is_none(self):
        self.assertIsNone(usage.load(usage.transcript_dirs(Path("/không/có"), self.dir / "cfg")))

    def test_odd_usage_values_do_not_crash(self):
        (self.dir / "a.jsonl").write_text(
            json.dumps({"type": "assistant", "timestamp": "2026-12-01T03:00:00Z",
                        "message": {"id": "m1", "usage": {"output_tokens": "abc", "input_tokens": {"x": 1}}}}))
        self.assertEqual(usage.total(usage.load(self.dir), None), {"out": 0, "in": 0, "cache": 0})

    def test_seconds_never_negative_and_bad_spans_skipped(self):
        self.assertEqual(usage.seconds([["2026-12-01T10:00:05", "2026-12-01T10:00:00"], ["x"], None]), 0)
        self.assertEqual(usage.total([], [["x"], None]), {"out": 0, "in": 0, "cache": 0})

    def test_subagent_transcripts_included(self):
        sub = self.dir / "sess" / "subagents"
        sub.mkdir(parents=True)
        (sub / "agent-1.jsonl").write_text(line("s1", "2026-12-01T03:00:00.000Z", out=7))
        self.assertEqual(usage.total(usage.load(self.dir), None)["out"], 7)

    def test_total_filters_by_spans(self):
        (self.dir / "a.jsonl").write_text("\n".join(line(f"m{h}", f"2026-12-01T{h:02d}:30:00+00:00", out=h)
                                                    for h in (1, 2, 3, 4)))
        rows = usage.load(self.dir)
        spans = [["2026-12-01T01:00:00+00:00", "2026-12-01T02:00:00+00:00"],
                 ["2026-12-01T03:00:00+00:00", ""]]          # quãng còn mở → tính tới hiện tại
        self.assertEqual(usage.total(rows, spans)["out"], 1 + 3 + 4)

    def test_seconds_sums_closed_spans_only(self):
        spans = [["2026-12-01T10:00:00", "2026-12-01T10:12:00"], ["2026-12-01T11:00:00", ""]]
        self.assertEqual(usage.seconds(spans), 720)

    def test_fmt_duration(self):
        self.assertEqual([usage.fmt_duration(s) for s in (45, 720, 3900)], ["45s", "12p", "1g 05p"])


if __name__ == "__main__":
    unittest.main()
