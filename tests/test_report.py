import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".claude" / "tools"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import force_step  # noqa: E402
FIX = ROOT / "tests" / "fixtures" / "flutter_mini"


def tool(name, root, *args):
    return subprocess.run([sys.executable, str(TOOLS / name), "--root", str(root), *args],
                          capture_output=True, text=True)


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "proj"
        shutil.copytree(FIX, self.root)
        tool("state.py", self.root, "init")
        tool("state.py", self.root, "feature", "add", "login")
        tool("state.py", self.root, "feature", "add", "profile")
        force_step(self.root, "login", "build")      # báo cáo đọc số; thứ tự bước do test_state kiểm
        for t in ("A", "B", "C"):
            tool("state.py", self.root, "task", "add", "login", t)
        for i in ("1", "2", "3"):
            tool("state.py", self.root, "task", "done", "login", i, "--skip-tests")
        tool("state.py", self.root, "task", "add", "profile", "D")
        v = self.root / "docs/napoleon/features/login/verify.md"
        v.parent.mkdir(parents=True)
        v.write_text("## Máy\n- [x] format\n- [x] test\n## Verifier\n- [x] yêu cầu 1\n## Người\n- [ ] UI\n")

    def tearDown(self):
        self.tmp.cleanup()

    def render(self):
        r = tool("report.py", self.root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return (self.root / "reports/roadmap.html").read_text(encoding="utf-8")

    def test_html_generated_with_sections(self):
        html = self.render()
        for s in ("Feature", "Task", "Commit", "Codegraph", "Verify", "Việc hẹn lại", "Audit"):
            self.assertIn(s, html)

    def test_numbers_from_state(self):
        html = self.render()
        self.assertRegex(html, r'data-stat="features">2<')
        self.assertRegex(html, r'data-stat="tasks-done">3<')
        self.assertRegex(html, r'data-stat="tasks-total">4<')

    def test_quick_tasks_count_as_tasks_not_as_a_feature(self):
        tool("state.py", self.root, "quick", "sửa chữ nút")
        html = self.render()
        self.assertRegex(html, r'data-stat="features">2<')
        self.assertRegex(html, r'data-stat="tasks-total">5<')
        self.assertNotIn("<td>_quick</td><td><span class='badge'>", html)      # bảng Feature; bảng thời gian theo task vẫn có

    def test_dropped_task_counted_apart(self):
        tool("state.py", self.root, "task", "drop", "profile", "1", "trùng với login")
        html = self.render()
        self.assertRegex(html, r'data-stat="tasks-total">3<')
        self.assertRegex(html, r'data-stat="tasks-dropped">1<')

    def test_no_git_repo(self):
        html = self.render()
        m = re.search(r'id="commits".*?</section>', html, re.S)
        self.assertIsNotNone(m)
        self.assertIn("không có dữ liệu", m.group(0))

    def test_no_external_resources(self):
        html = self.render()
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("<script src", html)

    def test_guard_section_counts_from_log(self):
        self.assertIn("không có dữ liệu", re.search(r'id="guard".*?</section>', self.render(), re.S).group(0))
        log = self.root / "reports/guard.jsonl"
        log.write_text('{"at": "2026-11-28T10:00:00", "kind": "grep-symbol", "detail": "CompareTray", "tool": "Bash"}\n'
                       '{"at": "2026-11-28T10:01:00", "kind": "grep-symbol", "detail": "CompareTray", "tool": "Grep"}\n'
                       'dòng hỏng\n'
                       '{"at": "2026-11-28T10:02:00", "kind": "bash-write", "detail": "lib/a.dart", "tool": "Bash"}\n',
                       encoding="utf-8")
        html = self.render()
        self.assertRegex(html, r'data-stat="guard-grep-symbol">2<')
        self.assertRegex(html, r'data-stat="guard-bash-write">1<')
        self.assertIn("CompareTray ×2", html)

    def test_verify_counts_machine_only(self):
        html = self.render()
        self.assertRegex(html, r"data-stat='verify-login'>3/3<")    # ô mục Người không kéo tỉ lệ xuống
        self.assertNotIn("verify-human", html)                       # mục Người tuỳ chọn, không đếm như nợ
        self.assertNotIn("Người chờ", html)

    def test_followups_section(self):
        tool("state.py", self.root, "followup", "add", "login", "thêm chip B26", "--source", "ADR-020")
        html = self.render()
        self.assertRegex(html, r'data-stat="followups-open">1<')
        self.assertIn("thêm chip B26", html)
        self.assertIn("ADR-020", html)

    def test_verify_rounds_column(self):
        force_step(self.root, "login", "verify")
        tool("state.py", self.root, "verify", "login", "fail", "--issue", "hardcode")
        force_step(self.root, "login", "build"); force_step(self.root, "login", "verify")
        tool("state.py", self.root, "verify", "login", "pass")
        m = re.search(r'id="verify".*?</section>', self.render(), re.S)
        self.assertIn("<td>2</td>", m.group(0))

    def test_every_stat_has_source_note(self):
        html = self.render()
        sections = re.findall(r"<section.*?</section>", html, re.S)
        self.assertGreaterEqual(len(sections), 6)
        for s in sections:
            self.assertIn('class="src"', s)

    def test_codegraph_section_no_data_when_schema_unknown(self):
        sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
        from make_fake_codegraph import make_unknown_db
        make_unknown_db(self.root / ".codegraph/codegraph.db")
        html = self.render()
        m = re.search(r'id="codegraph".*?</section>', html, re.S)
        self.assertIn("không có dữ liệu", m.group(0))
        self.assertNotIn("foo", m.group(0))

    def test_codegraph_section_counts_when_schema_known(self):
        sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
        from make_fake_codegraph import make_db_real_schema
        files = ["lib/main.dart", "lib/domain/user.dart"]
        make_db_real_schema(self.root / ".codegraph/codegraph.db", files, [("lib/main.dart", "lib/domain/user.dart")])
        html = self.render()
        m = re.search(r'id="codegraph".*?</section>', html, re.S)
        self.assertRegex(m.group(0), r'data-stat="cg-files">2<')
        self.assertNotIn("unresolved_refs", m.group(0))

    def test_commit_count_uses_word_boundary(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        import os
        env = {**os.environ, **env}
        tool("state.py", self.root, "feature", "add", "ui")
        for msg in ("feat(ui): header", "build ui-kit", "guide update", "fix: ui"):
            subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", msg], cwd=self.root, env=env, check=True)
        html = self.render()
        m = re.search(r"<td>ui</td><td>(\d+)</td>", html)
        self.assertIsNotNone(m, html)
        self.assertEqual(m.group(1), "2")  # "feat(ui): header" và "fix: ui"; không tính ui-kit, guide

    def test_audit_exception_does_not_kill_report(self):
        mm = self.root / ".claude/instructions/module-map.md"
        mm.parent.mkdir(parents=True)
        mm.write_bytes(b"\xff\xfe## Ph\xe1\xbb\xa5 thu\xe1\xbb\x99c cho ph\xc3\xa9p\n| a | b |\n")
        html = self.render()
        self.assertIn("Audit", html)

    def effort_section(self, config_dir):
        import os
        r = subprocess.run([sys.executable, str(TOOLS / "report.py"), "--root", str(self.root)],
                           capture_output=True, text=True, env={**os.environ, "CLAUDE_CONFIG_DIR": str(config_dir)})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        html = (self.root / "reports/roadmap.html").read_text(encoding="utf-8")
        return re.search(r'id="effort".*?</section>', html, re.S).group(0)

    def set_spans(self, spans):
        import json
        p = self.root / "docs/napoleon/state.json"
        st = json.loads(p.read_text())
        st["features"]["login"]["tasks"][0]["spans"] = spans
        p.write_text(json.dumps(st))

    def test_effort_section_time_from_state_tokens_from_transcripts(self):
        import json
        from datetime import datetime, timezone
        sys.path.insert(0, str(TOOLS))
        import usage
        self.set_spans([["2026-12-01T10:00:00", "2026-12-01T10:12:00"], ["2026-12-01T11:00:00", "2026-12-01T11:03:00"]])
        cfg = Path(self.tmp.name) / "cfg"
        tdir = usage.transcript_dir(self.root.resolve(), cfg)
        tdir.mkdir(parents=True)
        utc = lambda s: datetime.fromisoformat(s).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        line = lambda mid, at, out: json.dumps({"type": "assistant", "timestamp": utc(at), "message": {
            "id": mid, "usage": {"input_tokens": 2, "output_tokens": out, "cache_read_input_tokens": 100,
                                 "cache_creation_input_tokens": 10}}})
        (tdir / "s.jsonl").write_text("\n".join([line("m1", "2026-12-01T10:05:00", 500),
                                                 line("m2", "2026-12-01T10:30:00", 9999),   # ngoài quãng
                                                 line("m3", "2026-12-01T11:01:00", 250)]), encoding="utf-8")
        sec = self.effort_section(cfg)
        self.assertIn("15p", sec)                                   # 12 + 3 phút, cộng các quãng
        self.assertRegex(sec, r'data-stat="effort-out">750<')
        self.assertNotIn("9999", sec)

    def test_effort_section_without_transcripts_keeps_time(self):
        self.set_spans([["2026-12-01T10:00:00", "2026-12-01T10:12:00"]])
        sec = self.effort_section(Path(self.tmp.name) / "không-có")
        self.assertIn("12p", sec)
        self.assertIn("không có dữ liệu", sec)

    def test_broken_spans_do_not_kill_report(self):
        self.set_spans([["x"], "hỏng", ["2026-12-01T10:00:00", "2026-12-01T10:12:00"]])
        self.assertIn("12p", self.effort_section(Path(self.tmp.name) / "không-có"))

    def test_effort_failure_does_not_kill_report(self):
        """Mục công sức đọc dữ liệu ngoài repo; nó hỏng thì các mục khác vẫn phải ra."""
        import json
        p = self.root / "docs/napoleon/state.json"
        st = json.loads(p.read_text())
        task = st["features"]["login"]["tasks"][0]
        task["spans"] = [["2026-12-01T10:00:00", "2026-12-01T10:12:00"]]
        del task["title"]
        p.write_text(json.dumps(st))
        self.assertIn("không có dữ liệu", self.effort_section(Path(self.tmp.name) / "không-có"))

    def test_effort_section_no_spans(self):
        self.assertIn("không có dữ liệu", self.effort_section(Path(self.tmp.name) / "không-có"))

    def test_custom_out_path(self):
        r = tool("report.py", self.root, "--out", "x/y.html")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / "x/y.html").exists())


if __name__ == "__main__":
    unittest.main()
