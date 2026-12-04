import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / ".claude" / "tools" / "state.py"


def run(root, *args):
    return subprocess.run(
        [sys.executable, str(TOOL), "--root", str(root), *args],
        capture_output=True, text=True,
    )


def state_of(root):
    return json.loads((Path(root) / "docs/napoleon/state.json").read_text())


def write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class StateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.assertEqual(run(self.root, "init").returncode, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_creates_schema(self):
        s = state_of(self.root)
        self.assertEqual(s["version"], 2)
        self.assertEqual(s["features"], {})
        self.assertEqual(s["followups"], [])
        self.assertEqual(set(s["last_session"]), {"feature", "note", "at"})

    def test_init_twice_fails(self):
        r = run(self.root, "init")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)

    def test_feature_add_and_step(self):
        self.assertEqual(run(self.root, "feature", "add", "login").returncode, 0)
        self.assertEqual(state_of(self.root)["features"]["login"]["step"], "spec")
        run(self.root, "feature", "step", "login", "build")
        self.assertEqual(state_of(self.root)["features"]["login"]["step"], "build")
        self.assertEqual(run(self.root, "feature", "step", "login", "xyz").returncode, 1)

    def test_feature_name_with_spaces(self):
        r = run(self.root, "feature", "add", "my feature")
        self.assertEqual(r.returncode, 1)
        self.assertIn("a-z0-9-", r.stderr)

    def test_task_lifecycle(self):
        run(self.root, "feature", "add", "login")
        tid = run(self.root, "task", "add", "login", "viết bloc", "--files", "lib/a.dart").stdout.strip()
        self.assertEqual(tid, "1")
        run(self.root, "task", "start", "login", tid)
        self.assertEqual(state_of(self.root)["features"]["login"]["tasks"][0]["status"], "in_progress")
        run(self.root, "task", "block", "login", tid, "chờ API")
        t = state_of(self.root)["features"]["login"]["tasks"][0]
        self.assertEqual((t["status"], t["blocker"]), ("blocked", "chờ API"))
        run(self.root, "task", "done", "login", tid)
        t = state_of(self.root)["features"]["login"]["tasks"][0]
        self.assertEqual((t["status"], t["blocker"]), ("done", ""))

    def test_task_spans_record_work_windows(self):
        run(self.root, "feature", "add", "login")
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()
        task = lambda: state_of(self.root)["features"]["login"]["tasks"][0]
        self.assertEqual(task()["spans"], [])
        run(self.root, "task", "start", "login", tid)
        run(self.root, "task", "start", "login", tid)          # gọi lại không mở quãng thứ hai
        self.assertEqual(len(task()["spans"]), 1)
        self.assertEqual(task()["spans"][0][1], "")
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        start, end = task()["spans"][0]
        self.assertTrue(start and end and start <= end)
        run(self.root, "task", "start", "login", tid)          # mở lại task đã done → quãng mới
        run(self.root, "task", "block", "login", tid, "chờ API")
        self.assertEqual(len(task()["spans"]), 2)
        self.assertTrue(task()["spans"][1][1], "block phải đóng quãng: thời gian chờ không tính là làm")

    def test_starting_another_task_closes_the_open_span(self):
        """Task bỏ dở mà quãng còn mở sẽ ôm token của mọi task làm sau nó."""
        run(self.root, "feature", "add", "login")
        run(self.root, "feature", "add", "profile")
        t1 = run(self.root, "task", "add", "login", "a").stdout.strip()
        t2 = run(self.root, "task", "add", "profile", "b").stdout.strip()
        run(self.root, "task", "start", "login", t1)
        run(self.root, "task", "start", "profile", t2)
        feats = state_of(self.root)["features"]
        self.assertTrue(feats["login"]["tasks"][0]["spans"][0][1])
        self.assertEqual(feats["login"]["tasks"][0]["status"], "in_progress")   # chỉ đóng quãng, không đổi trạng thái
        self.assertEqual(feats["profile"]["tasks"][0]["spans"][0][1], "")

    def test_span_timestamps_carry_utc_offset(self):
        run(self.root, "feature", "add", "login")
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()
        run(self.root, "task", "start", "login", tid)
        self.assertRegex(state_of(self.root)["features"]["login"]["tasks"][0]["spans"][0][0], r"[+-]\d\d:\d\d$")

    def test_task_done_without_start_has_no_span(self):
        run(self.root, "feature", "add", "login")
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        self.assertEqual(state_of(self.root)["features"]["login"]["tasks"][0]["spans"], [])

    def test_old_state_without_spans_still_works(self):
        run(self.root, "feature", "add", "login")
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()
        p = self.root / "docs/napoleon/state.json"
        st = json.loads(p.read_text())
        del st["features"]["login"]["tasks"][0]["spans"]
        p.write_text(json.dumps(st))
        self.assertEqual(run(self.root, "task", "start", "login", tid).returncode, 0)
        self.assertEqual(len(state_of(self.root)["features"]["login"]["tasks"][0]["spans"]), 1)

    def test_task_unknown_id(self):
        run(self.root, "feature", "add", "login")
        self.assertEqual(run(self.root, "task", "start", "login", "9").returncode, 1)

    def test_session_note_updates_and_journals(self):
        run(self.root, "feature", "add", "login")
        run(self.root, "session", "note", "login", "dừng ở task 2")
        s = state_of(self.root)
        self.assertEqual(s["last_session"]["feature"], "login")
        journal = (self.root / "docs/napoleon/journal.md").read_text()
        self.assertIn("dừng ở task 2", journal)
        self.assertIn("— login", journal)

    def test_show_brief_max_5_lines(self):
        for i in range(8):
            run(self.root, "feature", "add", f"f{i}")
        r = run(self.root, "show", "--brief")
        self.assertLessEqual(len(r.stdout.strip().splitlines()), 5)

    def test_show_json(self):
        run(self.root, "feature", "add", "login")
        self.assertIn("login", json.loads(run(self.root, "show", "--json").stdout)["features"])

    def test_corrupt_state_json_one_line_error(self):
        (self.root / "docs/napoleon/state.json").write_text("{không phải json")
        r = run(self.root, "show")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)
        self.assertNotIn("Traceback", r.stderr)

    def test_task_files_are_stripped(self):
        run(self.root, "feature", "add", "login")
        run(self.root, "task", "add", "login", "t", "--files", " a.dart , b.dart ,")
        self.assertEqual(state_of(self.root)["features"]["login"]["tasks"][0]["files"], ["a.dart", "b.dart"])

    def test_atomic_write_no_tmp_left(self):
        run(self.root, "feature", "add", "login")
        self.assertFalse(list((self.root / "docs/napoleon").glob("*.tmp")))

    def test_v1_state_still_readable(self):
        old = {"version": 1, "features": {"login": {"step": "build", "tasks": [
            {"id": 1, "title": "t", "status": "done", "files": [], "blocker": ""}], "updated": "2026-01-01T00:00:00"}},
            "last_session": {"feature": "login", "note": "n", "at": ""}, "sources": {"commit": "", "manifest": {}, "at": ""}}
        (self.root / "docs/napoleon/state.json").write_text(json.dumps(old))
        r = run(self.root, "show", "--brief")
        self.assertEqual(r.returncode, 0, r.stderr)
        run(self.root, "feature", "step", "login", "verify")
        s = state_of(self.root)
        self.assertEqual(s["version"], 2)
        self.assertEqual(s["features"]["login"]["verify"], [])
        self.assertEqual(s["features"]["login"]["tasks"][0]["commit"], "")


class GateTest(unittest.TestCase):
    """task done chạy conform + test theo diff; feature step done đọc verify.md."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        run(self.root, "init")
        run(self.root, "feature", "add", "login")
        write(self.root, "pubspec.yaml", "name: app\n")
        write(self.root, "lib/a.dart", "class A {}\n")
        write(self.root, "test/a_test.dart", "import 'package:app/a.dart';\n")
        self.toolchain({"test": "exit 0", "test_one": "exit 0", "test_files": ["test/**"]})
        self.env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], capture_output=True, env=self.env)
        self.commit("i")

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, msg):
        for args in (["add", "-A"], ["commit", "-qm", msg]):
            subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, env=self.env)

    def head(self):
        r = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], capture_output=True, text=True)
        return r.stdout.strip()

    def test_task_add_routes(self):
        run(self.root, "task", "add", "login", "t", "--routes", " /login , /forgot ")
        self.assertEqual(self.status("1")["routes"], ["/login", "/forgot"])

    def test_start_records_base_and_restart_keeps_it_unless_done(self):
        tid = self.add_task()
        run(self.root, "task", "start", "login", tid)
        first = self.status(tid)["base"]
        self.assertEqual(first, self.head())
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n"); self.commit("giữa chừng")
        run(self.root, "task", "start", "login", tid)
        self.assertEqual(self.status(tid)["base"], first)
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform"); self.commit("t1")
        run(self.root, "task", "start", "login", tid)
        self.assertEqual(self.status(tid)["base"], self.head())
        self.assertNotEqual(self.head(), first)

    def test_reopened_task_does_not_take_later_tasks_work(self):
        self.commit("state")
        t1 = self.add_task(); run(self.root, "task", "start", "login", t1)
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        write(self.root, "lib/c.dart", "class C {}\n")
        run(self.root, "task", "done", "login", t1, "--skip-tests", "--skip-conform"); self.commit("t1")
        t2 = self.add_task(); run(self.root, "task", "start", "login", t2)
        write(self.root, "lib/t2.dart", "class T2 {}\n")
        run(self.root, "task", "done", "login", t2, "--skip-tests", "--skip-conform"); self.commit("t2")
        run(self.root, "task", "start", "login", t1)
        write(self.root, "lib/c.dart", "class C { int y = 1; }\n")
        write(self.root, "lib/new.dart", "class N {}\n")
        run(self.root, "task", "done", "login", t1, "--skip-tests", "--skip-conform"); self.commit("t1 lại")
        self.assertEqual(self.status(t1)["changed"], [{"path": "lib/a.dart", "kind": "sửa"},
                                                      {"path": "lib/c.dart", "kind": "sửa"},
                                                      {"path": "lib/new.dart", "kind": "thêm"}])
        subprocess.run([sys.executable, str(TOOL.parent / "implementation.py"), "--root", str(self.root)],
                       capture_output=True)       # sinh lại sau commit cuối để có sha đóng task
        row = next(l for l in (self.root / self.IMPL).read_text().splitlines() if l.startswith("| login#1 |"))
        self.assertTrue(row.endswith(f"| {self.head()[:7]} |"), row)

    def test_start_warns_when_tree_dirty(self):
        tid = self.add_task()
        write(self.root, "lib/a.dart", "class A { int y = 2; }\n")
        r = run(self.root, "task", "start", "login", tid)
        self.assertEqual(r.returncode, 0)
        self.assertIn("cảnh báo", r.stderr)

    def test_start_clean_tree_no_warning(self):
        self.commit("state")                       # state.json do setUp tạo ra chưa commit
        tid = self.add_task()                      # chỉ đổi docs/napoleon/ → không tính là bẩn
        r = run(self.root, "task", "start", "login", tid)
        self.assertNotIn("cảnh báo", r.stderr)

    def test_tests_diff_from_own_base_not_previous_task(self):
        # task 1 sửa lib/a.dart rồi commit; task 2 không đụng code → không được chạy lại test của task 1
        self.toolchain({"test": "touch ran.txt", "test_one": "touch ran.txt", "test_files": ["test/**"]})
        self.commit("toolchain")
        t1 = self.add_task(); run(self.root, "task", "start", "login", t1)
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        run(self.root, "task", "done", "login", t1)
        (self.root / "ran.txt").unlink(); self.commit("task 1")
        t2 = self.add_task(); run(self.root, "task", "start", "login", t2)
        run(self.root, "task", "done", "login", t2)
        self.assertFalse((self.root / "ran.txt").exists())

    def test_old_task_gets_new_field_defaults(self):
        tid = self.add_task()
        s = state_of(self.root)
        for k in ("routes", "base", "changed", "test"):
            s["features"]["login"]["tasks"][0].pop(k, None)
        (self.root / "docs/napoleon/state.json").write_text(json.dumps(s))
        run(self.root, "task", "start", "login", tid)
        t = self.status(tid)
        self.assertEqual((t["routes"], t["changed"], t["test"]), ([], [], {}))

    def toolchain(self, data):
        write(self.root, ".claude/instructions/toolchain.json", json.dumps(data))

    def rules(self, *rules):
        write(self.root, ".claude/instructions/rules.json", json.dumps({"rules": list(rules)}))

    def add_task(self, files="lib/a.dart"):
        return run(self.root, "task", "add", "login", "t", "--files", files).stdout.strip()

    IMPL = "docs/napoleon/implementation.md"

    def test_every_state_write_refreshes_report(self):
        tid = self.add_task()
        self.assertIn("| login#1 | t | todo |", (self.root / self.IMPL).read_text())
        run(self.root, "task", "start", "login", tid)
        self.assertIn("| login#1 | t | in_progress |", (self.root / self.IMPL).read_text())

    def test_report_is_in_task_commit(self):
        tid = self.add_task()
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        run(self.root, "task", "done", "login", tid)
        self.commit("task 1")
        shown = subprocess.run(["git", "-C", str(self.root), "show", f"HEAD:{self.IMPL}"], capture_output=True, text=True).stdout
        self.assertIn("| login#1 | t | done |", shown)

    def test_broken_report_tool_does_not_fail_state(self):
        tools = self.root / "t"
        shutil.copytree(TOOL.parent, tools)
        (tools / "implementation.py").write_text("raise RuntimeError('hỏng')\n")
        r = subprocess.run([sys.executable, str(tools / "state.py"), "--root", str(self.root), "task", "add", "login", "x"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "1")
        self.assertIn("cảnh báo", r.stderr)

    def test_report_tool_exit_does_not_change_exit_code(self):
        tools = self.root / "t"
        shutil.copytree(TOOL.parent, tools)
        (tools / "implementation.py").write_text("import sys\nsys.exit(3)\n")
        r = subprocess.run([sys.executable, str(tools / "state.py"), "--root", str(self.root), "task", "add", "login", "x"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "1")
        self.assertEqual(len([l for l in r.stderr.splitlines() if "cảnh báo" in l and "implementation" in l]), 1)

    def test_save_state_does_not_grow_sys_path(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("state_inproc", TOOL)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        s = mod.load_state(self.root)
        mod.save_state(self.root, s)
        before = list(sys.path)
        for _ in range(3):
            mod.save_state(self.root, s)
        self.assertEqual(sys.path, before)

    def status(self, tid="1"):
        return [t for t in state_of(self.root)["features"]["login"]["tasks"] if t["id"] == int(tid)][0]

    def test_conform_violation_blocks_done(self):
        self.rules({"id": "max-0", "type": "max-lines", "in": "lib/**", "max": 0})
        tid = self.add_task()
        r = run(self.root, "task", "done", "login", tid)
        self.assertEqual(r.returncode, 1)
        self.assertIn("conform", r.stderr)
        self.assertEqual(self.status(tid)["status"], "todo")

    def test_conform_violation_skips_tests(self):
        self.rules({"id": "max-0", "type": "max-lines", "in": "lib/**", "max": 0})
        self.toolchain({"test": "touch ran.txt", "test_one": "touch ran.txt", "test_files": ["test/**"]})
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        tid = self.add_task()
        r = run(self.root, "task", "done", "login", tid)
        self.assertEqual(r.returncode, 1)
        self.assertFalse((self.root / "ran.txt").exists())
        self.assertIn("test: chưa chạy", r.stdout)

    def test_failing_test_blocks_done(self):
        self.toolchain({"test": "exit 1", "test_one": "exit 1", "test_files": ["test/**"]})
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        tid = self.add_task()
        r = run(self.root, "task", "done", "login", tid)
        self.assertEqual(r.returncode, 1)
        self.assertIn("test", r.stderr)
        self.assertEqual(self.status(tid)["status"], "todo")

    def test_clean_task_done_records_checks_and_commit(self):
        self.rules({"id": "max-400", "type": "max-lines", "in": "lib/**", "max": 400})
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        tid = self.add_task()
        r = run(self.root, "task", "done", "login", tid)
        self.assertEqual(r.returncode, 0, r.stderr)
        t = self.status(tid)
        self.assertEqual(t["status"], "done")
        self.assertEqual(len(t["commit"]), 40)
        self.assertIn("conform", t["checks"])
        self.assertIn("test", t["checks"])

    def test_skip_flags_are_recorded(self):
        self.rules({"id": "max-0", "type": "max-lines", "in": "lib/**", "max": 0})
        tid = self.add_task()
        r = run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("bỏ qua", self.status(tid)["checks"]["conform"])
        self.assertIn("bỏ qua", self.status(tid)["checks"]["test"])

    def test_done_records_changed_with_kinds(self):
        self.commit("state")
        tid = self.add_task(); run(self.root, "task", "start", "login", tid)
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        write(self.root, "lib/màn hình mới.dart", "class B {}\n")
        (self.root / "test/a_test.dart").unlink()
        subprocess.run(["git", "-C", str(self.root), "mv", "pubspec.yaml", "pubspec2.yaml"], capture_output=True)
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        got = {c["path"]: c["kind"] for c in self.status(tid)["changed"]}
        self.assertEqual(got, {"lib/a.dart": "sửa", "lib/màn hình mới.dart": "thêm",
                               "test/a_test.dart": "xoá", "pubspec2.yaml": "đổi tên"})

    def test_changed_excludes_generated_files(self):
        tid = self.add_task(); run(self.root, "task", "start", "login", tid)
        write(self.root, "docs/napoleon/implementation.md", "x\n")
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        paths = [c["path"] for c in self.status(tid)["changed"]]
        self.assertNotIn("docs/napoleon/state.json", paths)
        self.assertNotIn("docs/napoleon/implementation.md", paths)

    def test_reopened_task_keeps_first_changes(self):
        self.commit("state")
        tid = self.add_task(); run(self.root, "task", "start", "login", tid)
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform"); self.commit("t1")
        run(self.root, "task", "start", "login", tid)
        write(self.root, "lib/b.dart", "class B {}\n")
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        self.assertEqual({c["path"] for c in self.status(tid)["changed"]} & {"lib/a.dart", "lib/b.dart"},
                         {"lib/a.dart", "lib/b.dart"})

    def test_done_records_test_detail(self):
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        tid = self.add_task()
        run(self.root, "task", "done", "login", tid)
        t = self.status(tid)["test"]
        self.assertEqual(set(t), {"mode", "files", "command", "result", "tail"})
        self.assertEqual(t["result"], "pass")
        self.assertTrue(t["command"])

    def test_failed_done_keeps_checks_and_test(self):
        self.toolchain({"test": "exit 1", "test_one": "exit 1", "test_files": ["test/**"]})
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        tid = self.add_task()
        self.assertEqual(run(self.root, "task", "done", "login", tid).returncode, 1)
        t = self.status(tid)
        self.assertEqual(t["status"], "todo")
        self.assertEqual(t["test"]["result"], "FAIL")
        self.assertIn("conform", t["checks"])

    def test_skip_tests_recorded_in_test_detail(self):
        tid = self.add_task()
        run(self.root, "task", "done", "login", tid, "--skip-tests")
        self.assertEqual(self.status(tid)["test"]["result"], "bỏ qua")

    def test_missing_rules_does_not_block(self):
        tid = self.add_task()
        r = run(self.root, "task", "done", "login", tid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("bỏ qua", self.status(tid)["checks"]["conform"])

    def test_step_done_needs_verify_md(self):
        r = run(self.root, "feature", "step", "login", "done")
        self.assertEqual(r.returncode, 1)
        self.assertIn("verify.md", r.stderr)
        self.assertNotEqual(state_of(self.root)["features"]["login"]["step"], "done")

    def test_step_done_blocked_by_unticked_machine_box(self):
        write(self.root, "docs/napoleon/features/login/verify.md",
              "# Verify\n## Máy\n- [ ] test — chưa chạy\n## Người\n- [ ] nhìn màn hình\n")
        r = run(self.root, "feature", "step", "login", "done")
        self.assertEqual(r.returncode, 1)
        self.assertIn("chưa tick", r.stderr)

    def test_step_done_allows_pending_human_boxes(self):
        write(self.root, "docs/napoleon/features/login/verify.md",
              "# Verify\n## Máy\n- [x] test — 10 pass\n## Verifier\n- [x] mọi yêu cầu\n"
              "## Người\n- [ ] nhìn màn hình\n- [ ] thử trên máy thật\n")
        r = run(self.root, "feature", "step", "login", "done")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(state_of(self.root)["features"]["login"]["step"], "done")
        self.assertNotIn("mục Người", r.stdout)                      # tuỳ chọn: không nhắc như nợ
        self.assertEqual(len(state_of(self.root)["features"]["login"]["human"]), 2)
        self.assertNotIn("Người", run(self.root, "show").stdout)

    def test_conform_unrunnable_blocks_done(self):
        """conform timeout/không chạy được (rc -1) không được tính là đạt."""
        import importlib.util
        from unittest import mock
        spec = importlib.util.spec_from_file_location("state_gate", TOOL)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with mock.patch.object(mod, "run_tool", return_value=(-1, "conform.py không chạy được (TimeoutExpired)")):
            ok, msg = mod.gate_conform(self.root, ["lib/a.dart"])
        self.assertFalse(ok)
        self.assertIn("TimeoutExpired", msg)

    def test_human_list_and_tick(self):
        write(self.root, "docs/napoleon/features/login/verify.md",
              "# Verify\n## Người\n- [ ] nhìn màn hình\n- [x] thử trên máy thật\n")
        r = run(self.root, "human", "login", "list")
        self.assertIn("1. [ ] nhìn màn hình", r.stdout)
        self.assertIn("2. [x] thử trên máy thật", r.stdout)
        run(self.root, "human", "login", "tick", "1")
        self.assertTrue(all(h["done"] for h in state_of(self.root)["features"]["login"]["human"]))
        self.assertEqual(run(self.root, "human", "login", "tick", "9").returncode, 1)

    def test_verify_rounds_and_repeat_warning(self):
        run(self.root, "feature", "add", "profile")
        r = run(self.root, "verify", "login", "fail", "--issue", "hardcode", "--issue", "thieu-test")
        self.assertIn("verify lần 1: fail", r.stdout)
        self.assertIn("build", r.stdout)
        r = run(self.root, "verify", "profile", "fail", "--issue", "hardcode")
        self.assertIn("/retro", r.stdout)
        self.assertEqual(len(state_of(self.root)["features"]["login"]["verify"]), 1)

    def test_followup_add_list_done(self):
        fid = run(self.root, "followup", "add", "login", "thêm chip B26", "--source", "ADR-020").stdout.strip()
        self.assertEqual(fid, "1")
        r = run(self.root, "followup", "list")
        self.assertIn("thêm chip B26", r.stdout)
        self.assertIn("ADR-020", r.stdout)
        self.assertIn("followup chờ: 1", run(self.root, "show", "--brief").stdout)
        run(self.root, "followup", "done", "1")
        self.assertNotIn("thêm chip B26", run(self.root, "followup", "list").stdout)
        self.assertIn("thêm chip B26", run(self.root, "followup", "list", "--all").stdout)
        self.assertEqual(run(self.root, "followup", "done", "9").returncode, 1)

    def test_verify_rejects_unknown_issue_tag(self):
        r = run(self.root, "verify", "login", "fail", "--issue", "privacy-erase-single-trigger")
        self.assertEqual(r.returncode, 1)
        self.assertIn("nuot-loi", r.stderr)                            # in danh sách nhãn hợp lệ
        self.assertIn("issue_tags", r.stderr)                          # và cách thêm nhãn riêng của dự án
        self.assertEqual(state_of(self.root)["features"]["login"]["verify"], [])

    def test_verify_accepts_project_issue_tags(self):
        self.toolchain({"test": "exit 0", "issue_tags": ["etag-thieu-khoa"]})
        r = run(self.root, "verify", "login", "fail", "--issue", "etag-thieu-khoa", "--issue", "nuot-loi")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(state_of(self.root)["features"]["login"]["verify"][0]["issues"], ["etag-thieu-khoa", "nuot-loi"])

    def test_followup_severity_recorded_and_listed_heaviest_first(self):
        run(self.root, "followup", "add", "login", "lệch 1px", "--source", "bug-hunter", "--severity", "nhe")
        run(self.root, "followup", "add", "login", "chạm đôi push hai lần", "--source", "bug-hunter", "--severity", "vua")
        self.assertEqual([x["severity"] for x in state_of(self.root)["followups"]], ["nhe", "vua"])
        out = run(self.root, "followup", "list").stdout
        self.assertLess(out.index("chạm đôi"), out.index("lệch 1px"))
        self.assertIn("vừa", out)

    def test_followup_from_bug_hunter_needs_severity(self):
        r = run(self.root, "followup", "add", "login", "x", "--source", "bug-hunter")
        self.assertEqual(r.returncode, 1)
        self.assertIn("--severity", r.stderr)
        self.assertEqual(state_of(self.root)["followups"], [])

    def test_followup_heavy_is_rejected(self):
        r = run(self.root, "followup", "add", "login", "mất dữ liệu", "--source", "bug-hunter", "--severity", "nang")
        self.assertEqual(r.returncode, 1)
        self.assertIn("build", r.stderr)
        self.assertEqual(state_of(self.root)["followups"], [])

    def test_followup_cap_per_feature(self):
        run(self.root, "feature", "add", "profile")
        for i in range(5):
            self.assertEqual(run(self.root, "followup", "add", "login", f"việc {i}").returncode, 0)
        r = run(self.root, "followup", "add", "login", "việc thứ sáu")
        self.assertEqual(r.returncode, 1)
        self.assertIn("5", r.stderr)
        self.assertEqual(run(self.root, "followup", "add", "profile", "feature khác vẫn thêm được").returncode, 0)
        run(self.root, "followup", "done", "1")
        self.assertEqual(run(self.root, "followup", "add", "login", "đóng một cái thì thêm được").returncode, 0)

    def test_followup_cap_from_toolchain(self):
        self.toolchain({"test": "exit 0", "followup_max": 1})
        run(self.root, "followup", "add", "login", "a")
        self.assertEqual(run(self.root, "followup", "add", "login", "b").returncode, 1)

    def test_old_followup_without_severity_still_lists(self):
        s = state_of(self.root)
        s["followups"] = [{"id": 1, "feature": "login", "text": "cũ", "source": "", "status": "open", "at": ""}]
        write(self.root, "docs/napoleon/state.json", json.dumps(s))
        r = run(self.root, "followup", "list")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("cũ", r.stdout)


class NoCommitTest(unittest.TestCase):
    def test_task_flow_without_any_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "-C", str(root), "init", "-q"], capture_output=True)
            run(root, "init")
            run(root, "feature", "add", "login")
            tid = run(root, "task", "add", "login", "t").stdout.strip()
            for args in (("start", "login", tid), ("done", "login", tid, "--skip-tests", "--skip-conform")):
                self.assertEqual(run(root, "task", *args).returncode, 0)
            t = state_of(root)["features"]["login"]["tasks"][0]
            self.assertEqual(t["base"], "")


if __name__ == "__main__":
    unittest.main()
