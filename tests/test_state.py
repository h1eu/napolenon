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
sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import force_step  # noqa: E402


def run(root, *args):
    return subprocess.run(
        [sys.executable, str(TOOL), "--root", str(root), *args],
        capture_output=True, text=True,
    )


def add_at_build(root, name):
    """Feature mới đặt sẵn ở build: các test dưới đây kiểm task và cổng task, không kiểm thứ tự bước."""
    r = run(root, "feature", "add", name)
    force_step(root, name, "build")
    return r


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
        force_step(self.root, "login", "verify")
        self.assertEqual(run(self.root, "feature", "step", "login", "build").returncode, 0)   # lùi thì được
        self.assertEqual(state_of(self.root)["features"]["login"]["step"], "build")
        self.assertEqual(run(self.root, "feature", "step", "login", "xyz").returncode, 1)

    def test_feature_name_with_spaces(self):
        r = run(self.root, "feature", "add", "my feature")
        self.assertEqual(r.returncode, 1)
        self.assertIn("a-z0-9-", r.stderr)

    def test_task_lifecycle(self):
        add_at_build(self.root, "login")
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
        add_at_build(self.root, "login")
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
        add_at_build(self.root, "login")
        add_at_build(self.root, "profile")
        t1 = run(self.root, "task", "add", "login", "a").stdout.strip()
        t2 = run(self.root, "task", "add", "profile", "b").stdout.strip()
        run(self.root, "task", "start", "login", t1)
        run(self.root, "task", "start", "profile", t2)
        feats = state_of(self.root)["features"]
        self.assertTrue(feats["login"]["tasks"][0]["spans"][0][1])
        self.assertEqual(feats["login"]["tasks"][0]["status"], "in_progress")   # chỉ đóng quãng, không đổi trạng thái
        self.assertEqual(feats["profile"]["tasks"][0]["spans"][0][1], "")

    def test_span_timestamps_carry_utc_offset(self):
        add_at_build(self.root, "login")
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()
        run(self.root, "task", "start", "login", tid)
        self.assertRegex(state_of(self.root)["features"]["login"]["tasks"][0]["spans"][0][0], r"[+-]\d\d:\d\d$")

    def test_task_done_without_start_has_no_span(self):
        add_at_build(self.root, "login")
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        self.assertEqual(state_of(self.root)["features"]["login"]["tasks"][0]["spans"], [])

    def test_old_state_without_spans_still_works(self):
        add_at_build(self.root, "login")
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()
        p = self.root / "docs/napoleon/state.json"
        st = json.loads(p.read_text())
        del st["features"]["login"]["tasks"][0]["spans"]
        p.write_text(json.dumps(st))
        self.assertEqual(run(self.root, "task", "start", "login", tid).returncode, 0)
        self.assertEqual(len(state_of(self.root)["features"]["login"]["tasks"][0]["spans"]), 1)

    def test_task_unknown_id(self):
        add_at_build(self.root, "login")
        self.assertEqual(run(self.root, "task", "start", "login", "9").returncode, 1)

    def test_session_note_updates_and_journals(self):
        add_at_build(self.root, "login")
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
        add_at_build(self.root, "login")
        self.assertIn("login", json.loads(run(self.root, "show", "--json").stdout)["features"])

    def test_corrupt_state_json_one_line_error(self):
        (self.root / "docs/napoleon/state.json").write_text("{không phải json")
        r = run(self.root, "show")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)
        self.assertNotIn("Traceback", r.stderr)

    def test_task_files_are_stripped(self):
        add_at_build(self.root, "login")
        run(self.root, "task", "add", "login", "t", "--files", " a.dart , b.dart ,")
        self.assertEqual(state_of(self.root)["features"]["login"]["tasks"][0]["files"], ["a.dart", "b.dart"])

    def test_atomic_write_no_tmp_left(self):
        add_at_build(self.root, "login")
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
        add_at_build(self.root, "login")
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

    def verified(self):
        """Feature ở bước verify với lần verify cuối đạt: chỉ còn cổng verify.md."""
        force_step(self.root, "login", "verify")
        self.assertEqual(run(self.root, "verify", "login", "pass").returncode, 0)

    def test_step_done_needs_verify_md(self):
        self.verified()
        r = run(self.root, "feature", "step", "login", "done")
        self.assertEqual(r.returncode, 1)
        self.assertIn("verify.md", r.stderr)
        self.assertNotEqual(state_of(self.root)["features"]["login"]["step"], "done")

    def test_step_done_blocked_by_unticked_machine_box(self):
        self.verified()
        write(self.root, "docs/napoleon/features/login/verify.md",
              "# Verify\n## Máy\n- [ ] test — chưa chạy\n## Người\n- [ ] nhìn màn hình\n")
        r = run(self.root, "feature", "step", "login", "done")
        self.assertEqual(r.returncode, 1)
        self.assertIn("chưa tick", r.stderr)

    def test_step_done_allows_pending_human_boxes(self):
        self.verified()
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
        add_at_build(self.root, "profile")
        for name in ("login", "profile"):
            force_step(self.root, name, "verify")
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
        force_step(self.root, "login", "verify")
        r = run(self.root, "verify", "login", "fail", "--issue", "privacy-erase-single-trigger")
        self.assertEqual(r.returncode, 1)
        self.assertIn("nuot-loi", r.stderr)                            # in danh sách nhãn hợp lệ
        self.assertIn("issue_tags", r.stderr)                          # và cách thêm nhãn riêng của dự án
        self.assertEqual(state_of(self.root)["features"]["login"]["verify"], [])

    def test_verify_accepts_project_issue_tags(self):
        self.toolchain({"test": "exit 0", "issue_tags": ["etag-thieu-khoa"]})
        force_step(self.root, "login", "verify")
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
        add_at_build(self.root, "profile")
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


TICKED = "## Máy\n- [x] test\n## Verifier\n- [x] ok\n## Săn lỗi\n- [x] ok\n## Người\n- [ ] ui\n"


class StepGateTest(unittest.TestCase):
    """Thứ tự bước do state.py ép, không phải do chữ trong skill."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        run(self.root, "init")
        run(self.root, "feature", "add", "login")

    def tearDown(self):
        self.tmp.cleanup()

    def step(self, to=None):
        if to is None:
            return state_of(self.root)["features"]["login"]["step"]
        return run(self.root, "feature", "step", "login", to)

    def doc(self, name, text):
        write(self.root, f"docs/napoleon/features/login/{name}", text)

    def to_plan(self):
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n1. Khi bấm đăng xuất thì không còn người dùng hiện tại\n")
        self.assertEqual(self.step("plan").returncode, 0)

    def to_build(self):
        self.to_plan()
        self.doc("plan.md", "# Plan\n\n### Task 1: a\n")
        tid = run(self.root, "task", "add", "login", "a", "--new", "lib/a.dart", "--reqs", "1").stdout.strip()
        self.assertEqual(self.step("build").returncode, 0)
        return tid

    def test_build_needs_plan_that_matches_spec(self):
        self.to_plan()
        self.doc("plan.md", "# Plan\n\n### Task 1: a\n")
        run(self.root, "task", "add", "login", "a", "--files", "lib/ghost.dart")
        r = self.step("build")
        self.assertEqual(r.returncode, 1)
        self.assertIn("plan chưa khớp", r.stderr)
        self.assertIn("file không tồn tại: lib/ghost.dart", r.stderr)
        self.assertIn("yêu cầu #1 chưa có task nào nhận", r.stderr)
        self.assertIn("task set login", r.stderr)
        self.assertEqual(self.step(), "plan")
        run(self.root, "task", "set", "login", "1", "--files", "", "--new", "lib/a.dart", "--reqs", "1")
        self.assertEqual(self.step("build").returncode, 0)

    def test_back_to_plan_and_forward_after_task_created_its_file(self):
        tid = self.to_build()
        run(self.root, "task", "start", "login", tid)
        write(self.root, "lib/a.dart", "x")
        self.assertEqual(self.step("plan").returncode, 0)
        r = self.step("build")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_plan_gate_does_not_ask_for_approval(self):
        r = self.step("plan")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("duyệt", r.stderr)                 # auto không có bước chờ duyệt spec

    def test_going_back_to_build_skips_plancheck(self):
        self.to_verify()
        write(self.root, "lib/a.dart", "x")            # --new giờ đã tồn tại: plancheck sẽ kêu nếu bị gọi
        self.assertEqual(self.step("build").returncode, 0)

    def to_verify(self):
        tid = self.to_build()
        run(self.root, "task", "start", "login", tid)
        self.assertEqual(run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform").returncode, 0)
        self.assertEqual(self.step("verify").returncode, 0)
        self.doc("verify.md", TICKED)

    def test_cannot_skip_ahead(self):
        for target in ("build", "verify", "done"):
            r = self.step(target)
            self.assertEqual(r.returncode, 1, target)
            self.assertIn("plan", r.stderr)                 # nói rõ bước kế là gì
        self.assertEqual(self.step(), "spec")

    def test_plan_needs_spec_with_real_numbered_requirements(self):
        self.assertEqual(self.step("plan").returncode, 1)                       # chưa có spec.md
        template = (ROOT / ".claude/templates/spec.md").read_text(encoding="utf-8")
        self.doc("spec.md", template)                                           # còn nguyên placeholder
        r = self.step("plan")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Yêu cầu", r.stderr)
        self.doc("spec.md", "# Spec\n\n## Mục đích\n1. dòng đánh số ngoài mục Yêu cầu\n\n## Yêu cầu\nchưa viết\n")
        self.assertEqual(self.step("plan").returncode, 1)
        self.to_plan()
        self.assertEqual(self.step(), "plan")

    def test_build_needs_plan_file_and_a_task(self):
        self.to_plan()
        self.assertEqual(self.step("build").returncode, 1)                      # chưa có plan.md
        self.doc("plan.md", "# Plan\n")
        r = self.step("build")
        self.assertEqual(r.returncode, 1)                                       # chưa có task
        self.assertIn("task add", r.stderr)
        run(self.root, "task", "add", "login", "a", "--new", "lib/a.dart", "--reqs", "1")
        self.assertEqual(self.step("build").returncode, 0)

    def test_verify_needs_every_task_done(self):
        tid = self.to_build()
        r = self.step("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"#{tid}", r.stderr)
        run(self.root, "task", "start", "login", tid)
        run(self.root, "task", "block", "login", tid, "chờ API")
        self.assertEqual(self.step("verify").returncode, 1)
        run(self.root, "task", "start", "login", tid)
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        self.assertEqual(self.step("verify").returncode, 0)

    def test_done_needs_last_verify_to_pass(self):
        self.to_verify()
        r = self.step("done")
        self.assertEqual(r.returncode, 1)                                       # chưa ghi kết quả verify nào
        self.assertIn("verify login pass", r.stderr)
        run(self.root, "verify", "login", "pass")
        run(self.root, "verify", "login", "fail", "--issue", "hardcode")
        self.assertEqual(self.step("done").returncode, 1)                       # lần cuối là fail
        self.step("build"); self.step("verify")
        run(self.root, "verify", "login", "pass")
        self.assertEqual(self.step("done").returncode, 0)
        self.assertEqual(self.step(), "done")

    def test_pass_right_after_fail_needs_a_trip_to_build(self):
        self.to_verify()
        run(self.root, "verify", "login", "fail", "--issue", "hardcode")
        r = run(self.root, "verify", "login", "pass")
        self.assertEqual(r.returncode, 1)                                       # fail mà chưa sửa gì thì pass là đổi lời
        self.assertIn("feature step login build", r.stderr)
        self.assertEqual([v["result"] for v in state_of(self.root)["features"]["login"]["verify"]], ["fail"])
        self.assertEqual(self.step("build").returncode, 0)
        self.assertEqual(self.step("verify").returncode, 0)
        self.assertEqual(run(self.root, "verify", "login", "pass").returncode, 0)
        self.assertEqual(self.step("done").returncode, 0)

    def test_drop_cannot_leave_a_requirement_without_a_task(self):
        tid = self.to_build()
        extra = run(self.root, "task", "add", "login", "b", "--new", "lib/b.dart", "--reqs", "1").stdout.strip()
        self.assertEqual(run(self.root, "task", "drop", "login", tid, "trùng với task b").returncode, 0)
        r = run(self.root, "task", "drop", "login", extra, "không cần")
        self.assertEqual(r.returncode, 1)                                       # yêu cầu #1 sẽ không còn ai làm
        self.assertIn("#1", r.stderr)
        self.assertIn("spec.md", r.stderr)
        self.assertEqual(self.task(1)["status"], "todo")
        journal = (self.root / "docs/napoleon/journal.md").read_text(encoding="utf-8")
        self.assertIn(f"task drop #{tid}", journal)                             # bỏ việc phải để lại dấu người đọc được
        self.assertIn("trùng với task b", journal)

    def test_verify_needs_every_requirement_still_taken(self):
        tid = self.to_build()
        run(self.root, "task", "start", "login", tid)
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n1. Khi bấm đăng xuất thì không còn người dùng\n"
                            "2. Khi đăng xuất thì xoá cache\n")
        r = self.step("verify")
        self.assertEqual(r.returncode, 1)                                       # spec thêm yêu cầu giữa chừng
        self.assertIn("yêu cầu #2", r.stderr)
        extra = run(self.root, "task", "add", "login", "c", "--new", "lib/c.dart", "--reqs", "2").stdout.strip()
        run(self.root, "task", "start", "login", extra)
        run(self.root, "task", "done", "login", extra, "--skip-tests", "--skip-conform")
        self.assertEqual(self.step("verify").returncode, 0)

    def test_block_only_during_build_and_never_on_finished_work(self):
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()
        r = run(self.root, "task", "block", "login", tid, "chờ API")
        self.assertEqual(r.returncode, 1)
        self.assertIn("build", r.stderr)
        self.tmp.cleanup(); self.setUp()
        self.to_verify()
        r = run(self.root, "task", "block", "login", "1", "chờ API")
        self.assertEqual(r.returncode, 1)
        self.assertIn("feature step login build", r.stderr)
        self.step("build")
        r = run(self.root, "task", "block", "login", "1", "chờ API")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.task()["status"], "done")

    def test_placeholder_requirements_block_plan(self):
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n1. Khi đăng nhập đúng thì vào Home\n"
                            "2. Khi <…> thì <…>\n3. TODO\n4. ...\n5. Khi … thì …\n6. TODO: viết sau\n"
                            "7. Khi <bấm nút> thì <hiện lỗi>\n8. [điền sau]\n9. N/A\n")
        r = self.step("plan")
        self.assertEqual(r.returncode, 1)
        for n in range(2, 10):
            self.assertIn(f"#{n}", r.stderr)
        self.assertNotIn("#1", r.stderr)

    def test_real_requirements_are_not_taken_for_placeholders(self):
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n1. Hiện chữ \"Đang tải…\" khi chờ\n"
                            "2. Trả `List<…>` rỗng khi lỗi\n3. <Banner> hiện khi mất mạng\n"
                            "4. Danh sách TODO hiện việc chưa xong\n")
        r = self.step("plan")
        self.assertEqual(r.returncode, 0, r.stderr)

    def two_requirements_built(self):
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n1. Khi bấm đăng xuất thì không còn người dùng\n"
                            "2. Khi mất mạng thì báo lỗi\n")
        self.step("plan")
        self.doc("plan.md", "# Plan\n")
        for title, f, n in (("a", "lib/a.dart", "1"), ("b", "lib/b.dart", "2")):
            run(self.root, "task", "add", "login", title, "--new", f, "--reqs", n)
        self.assertEqual(self.step("build").returncode, 0)
        for tid in ("1", "2"):
            run(self.root, "task", "start", "login", tid)
            run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")

    def test_spec_losing_a_requirement_during_build_goes_back_to_plan(self):
        self.two_requirements_built()
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n1. Khi bấm đăng xuất thì không còn người dùng\n"
                            "2. Khi mất mạng thì <…>\n")
        r = self.step("verify")
        self.assertEqual(r.returncode, 1)                                       # spec bị gọt trong lúc build
        self.assertIn("#2", r.stderr)
        self.assertIn("feature step login plan", r.stderr)
        self.assertEqual(self.step("plan").returncode, 0)
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n1. Khi bấm đăng xuất thì không còn người dùng\n")
        r = self.step("build")
        self.assertEqual(r.returncode, 1)                                       # task #2 còn khai yêu cầu đã bỏ
        self.assertIn("task set login", r.stderr)
        self.assertEqual(run(self.root, "task", "set", "login", "2", "--reqs", "").returncode, 0)
        self.assertEqual(self.step("build").returncode, 0)
        journal = (self.root / "docs/napoleon/journal.md").read_text(encoding="utf-8")
        self.assertIn("spec bỏ yêu cầu #2", journal)                            # đổi yêu cầu phải để lại dấu
        self.assertEqual(self.step("verify").returncode, 0)

    def test_renumbering_second_round_scenarios_counts_as_losing_them(self):
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n1. Khi đăng xuất thì xoá phiên\n\n"
                            "## Kịch bản lần hai\n- 2. Bấm hai lần → một request\n")
        self.step("plan")
        self.doc("plan.md", "# Plan\n")
        run(self.root, "task", "add", "login", "a", "--new", "lib/a.dart", "--reqs", "1,2")
        self.assertEqual(self.step("build").returncode, 0)
        run(self.root, "task", "start", "login", "1")
        run(self.root, "task", "done", "login", "1", "--skip-tests", "--skip-conform")
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n1. Khi đăng xuất thì xoá phiên\n\n"
                            "## Kịch bản lần hai\n- 1. Bấm hai lần → một request\n")
        r = self.step("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn("#2", r.stderr)

    def test_quick_is_refused_while_a_feature_is_in_verify(self):
        self.to_verify()
        r = run(self.root, "quick", "sửa lỗi nhẹ bug-hunter", "--files", "lib/a.dart")
        self.assertEqual(r.returncode, 1)                                       # code đổi dưới chân verify
        self.assertIn("feature step login build", r.stderr)
        self.assertNotIn("_quick", state_of(self.root)["features"])

    def test_spec_rejected_says_what_format_is_counted(self):
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n- [ ] 1. Khi đăng nhập thì vào Home\n")
        r = self.step("plan")
        self.assertEqual(r.returncode, 1)
        self.assertIn("1. Khi … thì …", r.stderr)

    def test_unknown_step_in_state_is_reported_not_crashed(self):
        force_step(self.root, "login", "review")
        for args in (("feature", "step", "login", "plan"), ("task", "start", "login", "1"), ("verify", "login", "pass")):
            r = run(self.root, *args)
            self.assertEqual(r.returncode, 1, args)
            self.assertNotIn("Traceback", r.stderr, args)
        r = self.step("plan")
        self.assertIn("feature step login spec", r.stderr)
        self.assertEqual(self.step("spec").returncode, 0)

    def test_feature_missing_keys_does_not_crash(self):
        p = self.root / "docs/napoleon/state.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        data["features"]["login"] = {"verify": [{"at": "x"}]}
        p.write_text(json.dumps(data), encoding="utf-8")
        for args in (("show",), ("show", "--brief"), ("feature", "step", "login", "plan"), ("task", "add", "login", "a")):
            r = run(self.root, *args)
            self.assertNotIn("Traceback", r.stderr, args)

    def test_done_still_needs_ticked_boxes(self):
        self.to_verify()
        run(self.root, "verify", "login", "pass")
        self.doc("verify.md", TICKED.replace("- [x] test", "- [ ] test"))
        r = self.step("done")
        self.assertEqual(r.returncode, 1)
        self.assertIn("verify.md", r.stderr)

    def test_pass_recorded_before_going_back_does_not_carry_over(self):
        self.to_verify()
        run(self.root, "verify", "login", "pass")
        self.assertEqual(self.step("build").returncode, 0)
        tid = run(self.root, "task", "add", "login", "b").stdout.strip()
        run(self.root, "task", "start", "login", tid)
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        self.assertEqual(self.step("verify").returncode, 0)
        r = self.step("done")
        self.assertEqual(r.returncode, 1)                                       # task b chưa từng được verify
        self.assertIn("verify login pass", r.stderr)
        run(self.root, "verify", "login", "pass")
        self.assertEqual(self.step("done").returncode, 0)

    def test_undone_task_past_build_points_back_to_build(self):
        self.to_verify()
        run(self.root, "verify", "login", "pass")
        tid = run(self.root, "task", "add", "login", "đồng bộ tài liệu").stdout.strip()
        for r in (self.step("done"), run(self.root, "task", "start", "login", tid)):
            self.assertEqual(r.returncode, 1)
            self.assertIn("feature step login build", r.stderr)

    def test_no_new_task_on_a_done_feature(self):
        self.to_verify()
        run(self.root, "verify", "login", "pass")
        self.assertEqual(self.step("done").returncode, 0)
        r = run(self.root, "task", "add", "login", "thêm sau")
        self.assertEqual(r.returncode, 1)
        self.assertIn("feature step login build", r.stderr)
        self.assertEqual(len(state_of(self.root)["features"]["login"]["tasks"]), 1)

    def task(self, n=0):
        return state_of(self.root)["features"]["login"]["tasks"][n]

    def test_dropped_task_does_not_block_verify(self):
        tid = self.to_build()
        extra = run(self.root, "task", "add", "login", "b").stdout.strip()
        run(self.root, "task", "start", "login", tid)
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        r = self.step("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn("task drop login", r.stderr)
        run(self.root, "task", "start", "login", extra)
        self.assertEqual(run(self.root, "task", "drop", "login", extra, "spec bỏ yêu cầu 2").returncode, 0)
        t = self.task(1)
        self.assertEqual((t["status"], t["dropped"]), ("dropped", "spec bỏ yêu cầu 2"))
        self.assertTrue(t["spans"][-1][1])                                      # quãng đang mở phải đóng
        self.assertIn("spec bỏ yêu cầu 2", run(self.root, "show").stdout)
        self.assertEqual(self.step("verify").returncode, 0)

    def test_drop_needs_a_reason_and_leaves_finished_work_alone(self):
        tid = self.to_build()
        self.assertEqual(run(self.root, "task", "drop", "login", tid, "  ").returncode, 1)
        self.assertEqual(self.task()["status"], "todo")
        run(self.root, "task", "start", "login", tid)
        run(self.root, "task", "done", "login", tid, "--skip-tests", "--skip-conform")
        self.assertEqual(run(self.root, "task", "drop", "login", tid, "đổi ý").returncode, 1)
        self.assertEqual(self.task()["status"], "done")

    def test_dropped_task_can_be_started_again(self):
        tid = self.to_build()
        run(self.root, "task", "drop", "login", tid, "tạm bỏ")
        self.assertEqual(run(self.root, "task", "start", "login", tid).returncode, 0)
        t = self.task()
        self.assertEqual((t["status"], t["dropped"]), ("in_progress", ""))

    def test_build_and_verify_need_a_task_that_is_not_dropped(self):
        self.to_plan()
        self.doc("plan.md", "# Plan\n")
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()
        run(self.root, "task", "drop", "login", tid, "không cần")
        self.assertEqual(self.step("build").returncode, 1)
        run(self.root, "task", "add", "login", "b", "--new", "lib/b.dart", "--reqs", "1")
        self.assertEqual(self.step("build").returncode, 0)
        self.doc("spec.md", "# Spec\n\n## Yêu cầu\n\n## Không làm trong feature này\n1. đăng xuất\n")
        run(self.root, "task", "drop", "login", "2", "spec chuyển yêu cầu 1 sang Không làm")
        r = self.step("verify")
        self.assertEqual(r.returncode, 1)                                       # bỏ hết task thì không có gì để verify
        self.assertIn("task add login", r.stderr)

    def test_spec_numbering_variants_count(self):
        for body in ("﻿## Yêu cầu\n1. Khi mở app thì thấy màn chính\n",
                     "# Spec\n\n## Yêu cầu\n1) Khi mở app thì thấy màn chính\n",
                     "# Spec\n\n## Yêu cầu\n   1. Khi mở app thì thấy màn chính\n",
                     "# Spec\n\n## Yêu cầu\n1. <Banner> hiện khi mất mạng\n",
                     "# Spec\n\n## Yêu cầu\n1. Khi mở app thì thấy màn chính\n"):
            run(self.root, "feature", "step", "login", "spec")
            self.doc("spec.md", body)
            self.assertEqual(self.step("plan").returncode, 0, repr(body))

    def test_going_back_and_staying_are_allowed(self):
        self.to_verify()
        self.assertEqual(self.step("verify").returncode, 0)
        self.assertEqual(self.step("build").returncode, 0)
        self.assertEqual(self.step("spec").returncode, 0)
        self.assertEqual(self.step(), "spec")

    def test_tasks_only_move_during_build(self):
        tid = run(self.root, "task", "add", "login", "a").stdout.strip()        # thêm task thì bước nào cũng được
        for action in (("start", "login", tid), ("done", "login", tid, "--skip-tests", "--skip-conform")):
            r = run(self.root, "task", *action)
            self.assertEqual(r.returncode, 1, action)
            self.assertIn("build", r.stderr)
        self.assertEqual(state_of(self.root)["features"]["login"]["tasks"][0]["status"], "todo")

    def test_verify_result_only_recorded_in_verify_step(self):
        self.to_build()
        r = run(self.root, "verify", "login", "pass")
        self.assertEqual(r.returncode, 1)
        self.assertIn("feature step login verify", r.stderr)
        self.assertEqual(state_of(self.root)["features"]["login"]["verify"], [])


class VerifyNeedsRealChangeTest(unittest.TestCase):
    """Có git thì pass phải đi với code thật: không đổi code trong lúc verify, và fail rồi thì phải có sửa."""
    tearDown, step, doc = StepGateTest.tearDown, StepGateTest.step, StepGateTest.doc
    to_plan, to_build, to_verify = StepGateTest.to_plan, StepGateTest.to_build, StepGateTest.to_verify

    def setUp(self):
        StepGateTest.setUp(self)
        self.git("init", "-q")
        self.commit("khởi tạo")

    def git(self, *args):
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, env=env)

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-qm", msg, "--allow-empty")

    def verified_tree(self):
        self.to_verify()
        write(self.root, "lib/a.dart", "class A {}\n")
        self.commit("task a")

    def test_code_changed_during_verify_blocks_pass(self):
        self.to_build()
        write(self.root, "lib/a.dart", "class A {}\n")
        self.commit("task a")
        run(self.root, "task", "start", "login", "1")
        run(self.root, "task", "done", "login", "1", "--skip-tests", "--skip-conform")
        self.assertEqual(self.step("verify").returncode, 0)
        self.doc("verify.md", TICKED)
        write(self.root, "lib/a.dart", "class A { int x = 1; }\n")
        self.commit("sửa trong lúc verify")
        r = run(self.root, "verify", "login", "pass")
        self.assertEqual(r.returncode, 1)
        self.assertIn("lib/a.dart", r.stderr)
        self.assertIn("feature step login build", r.stderr)
        self.step("build"); self.step("verify")
        self.assertEqual(run(self.root, "verify", "login", "pass").returncode, 0)

    def test_docs_written_during_verify_do_not_count(self):
        self.verified_tree()
        self.step("build"); self.step("verify")
        self.doc("verify.md", TICKED)
        self.commit("verify.md")
        self.assertEqual(run(self.root, "verify", "login", "pass").returncode, 0)

    def test_pass_after_fail_needs_code_to_change(self):
        self.verified_tree()
        self.step("build"); self.step("verify")
        run(self.root, "verify", "login", "fail", "--issue", "hoi-quy")
        self.step("build"); self.step("verify")
        r = run(self.root, "verify", "login", "pass")
        self.assertEqual(r.returncode, 1)                                       # đi build rồi về mà không sửa gì
        self.assertIn("--override", r.stderr)
        self.step("build")
        write(self.root, "lib/a.dart", "class A { int fixed = 1; }\n")
        self.commit("sửa hồi quy")
        self.step("verify")
        self.assertEqual(run(self.root, "verify", "login", "pass").returncode, 0)

    def test_override_records_who_said_the_fail_was_wrong(self):
        self.verified_tree()
        self.step("build"); self.step("verify")
        run(self.root, "verify", "login", "fail", "--issue", "hoi-quy")
        self.step("build"); self.step("verify")
        r = run(self.root, "verify", "login", "pass", "--override", "người dùng: fail ghi nhầm feature")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("fail ghi nhầm", state_of(self.root)["features"]["login"]["verify"][-1]["note"])
        self.assertIn("fail ghi nhầm", (self.root / "docs/napoleon/journal.md").read_text(encoding="utf-8"))


class NoCommitTest(unittest.TestCase):
    def test_task_flow_without_any_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "-C", str(root), "init", "-q"], capture_output=True)
            run(root, "init")
            add_at_build(root, "login")
            tid = run(root, "task", "add", "login", "t").stdout.strip()
            for args in (("start", "login", tid), ("done", "login", tid, "--skip-tests", "--skip-conform")):
                self.assertEqual(run(root, "task", *args).returncode, 0)
            t = state_of(root)["features"]["login"]["tasks"][0]
            self.assertEqual(t["base"], "")


class TaskFieldsTest(unittest.TestCase):
    """Task khai file mới, yêu cầu nhận, symbol sẽ sửa: dữ liệu cho plancheck.py."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        run(self.root, "init")
        run(self.root, "feature", "add", "login")

    def tearDown(self):
        self.tmp.cleanup()

    def task(self, tid=1):
        return next(t for t in state_of(self.root)["features"]["login"]["tasks"] if t["id"] == tid)

    def test_add_stores_new_reqs_symbols(self):
        r = run(self.root, "task", "add", "login", "a", "--files", "./lib/a.dart, lib/b.dart",
                "--new", "lib/c.dart", "--reqs", "3,1,3", "--symbols", "LoginCubit, AuthRepo")
        self.assertEqual(r.returncode, 0, r.stderr)
        t = self.task()
        self.assertEqual(t["files"], ["lib/a.dart", "lib/b.dart", "lib/c.dart"])   # --new nằm trong files
        self.assertEqual(t["new"], ["lib/c.dart"])
        self.assertEqual(t["reqs"], [1, 3])
        self.assertEqual(t["symbols"], ["LoginCubit", "AuthRepo"])
        self.assertEqual(t["gate_fail"], {"kinds": [], "n": 0})

    def test_paths_have_one_spelling(self):
        run(self.root, "task", "add", "login", "a", "--files", r"lib/./a.dart,.//lib/a.dart,lib\x\..\a.dart,lib/b.dart/,.")
        self.assertEqual(self.task()["files"], ["lib/a.dart", "lib/b.dart"])

    def test_replacing_new_drops_the_old_new_file_from_files(self):
        run(self.root, "task", "add", "login", "a", "--files", "lib/a.dart", "--new", "lib/old.dart")
        run(self.root, "task", "set", "login", "1", "--new", "lib/fresh.dart")
        t = self.task()
        self.assertEqual((t["files"], t["new"]), (["lib/a.dart", "lib/fresh.dart"], ["lib/fresh.dart"]))
        run(self.root, "task", "set", "login", "1", "--files", "lib/a.dart,lib/fresh.dart", "--new", "")
        t = self.task()
        self.assertEqual((t["files"], t["new"]), (["lib/a.dart", "lib/fresh.dart"], []))     # --files nói rõ thì giữ

    def test_show_says_so_when_there_is_nothing(self):
        d = tempfile.TemporaryDirectory()
        run(Path(d.name), "init")
        self.assertEqual(run(Path(d.name), "show").stdout.strip(), "chưa có feature nào")
        d.cleanup()

    def test_bad_reqs_is_one_line_and_changes_nothing(self):
        for bad in ("1,a", "0", "-2", "1.5"):
            r = run(self.root, "task", "add", "login", "a", f"--reqs={bad}")
            self.assertEqual(r.returncode, 1, bad)
            self.assertEqual(len(r.stderr.strip().splitlines()), 1, bad)
            self.assertIn("--reqs", r.stderr)
        self.assertEqual(state_of(self.root)["features"]["login"]["tasks"], [])

    def test_empty_parts_in_reqs_are_ignored(self):
        run(self.root, "task", "add", "login", "a", "--reqs", "1,,2,")
        self.assertEqual(self.task()["reqs"], [1, 2])

    def test_set_replaces_only_given_fields(self):
        run(self.root, "task", "add", "login", "a", "--files", "lib/a.dart", "--reqs", "1")
        r = run(self.root, "task", "set", "login", "1", "--reqs", "2,4", "--new", "lib/n.dart")
        self.assertEqual(r.returncode, 0, r.stderr)
        t = self.task()
        self.assertEqual(t["reqs"], [2, 4])
        self.assertEqual(t["new"], ["lib/n.dart"])
        self.assertEqual(t["files"], ["lib/a.dart", "lib/n.dart"])

    def test_set_files_keeps_new_inside_files(self):
        run(self.root, "task", "add", "login", "a", "--new", "lib/n.dart")
        run(self.root, "task", "set", "login", "1", "--files", "lib/a.dart")
        self.assertEqual(self.task()["files"], ["lib/a.dart", "lib/n.dart"])

    def test_set_without_flags_fails(self):
        run(self.root, "task", "add", "login", "a")
        r = run(self.root, "task", "set", "login", "1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ít nhất một cờ", r.stderr)

    def test_set_refused_on_done_feature(self):
        run(self.root, "task", "add", "login", "a")
        force_step(self.root, "login", "done")
        self.assertEqual(run(self.root, "task", "set", "login", "1", "--reqs", "1").returncode, 1)

    def test_old_state_gets_empty_defaults(self):
        run(self.root, "task", "add", "login", "a")
        p = self.root / "docs/napoleon/state.json"
        s = json.loads(p.read_text())
        for k in ("new", "reqs", "symbols", "gate_fail"):
            del s["features"]["login"]["tasks"][0][k]
        p.write_text(json.dumps(s))
        run(self.root, "task", "set", "login", "1", "--reqs", "1")
        t = self.task()
        self.assertEqual((t["new"], t["symbols"], t["gate_fail"]), ([], [], {"kinds": [], "n": 0}))


class QuickTest(unittest.TestCase):
    """/quick: việc nhỏ không spec/plan, vẫn qua cổng task done."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        run(self.root, "init")

    def tearDown(self):
        self.tmp.cleanup()

    def quick(self):
        return state_of(self.root)["features"]["_quick"]

    def test_quick_creates_started_task_without_a_feature(self):
        r = run(self.root, "quick", "sửa lỗi nút đăng xuất", "--files", "lib/a.dart", "--new", "test/a_test.dart")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "1")
        q = self.quick()
        self.assertEqual(q["step"], "build")
        t = q["tasks"][0]
        self.assertEqual((t["status"], t["title"]), ("in_progress", "sửa lỗi nút đăng xuất"))
        self.assertEqual(t["files"], ["lib/a.dart", "test/a_test.dart"])
        self.assertTrue(t["spans"] and not t["spans"][-1][1])            # usage.py đo được công sức

    def test_one_quick_task_at_a_time(self):
        run(self.root, "quick", "việc một")
        r = run(self.root, "quick", "việc hai")
        self.assertEqual(r.returncode, 1)
        for s in ("#1", "việc một", "task done _quick 1", "task block _quick 1"):
            self.assertIn(s, r.stderr, s)
        self.assertEqual(len(self.quick()["tasks"]), 1)
        run(self.root, "task", "block", "_quick", "1", "chờ design")       # việc bị chặn không giữ chỗ
        self.assertEqual(run(self.root, "quick", "việc hai").stdout.strip(), "2")
        run(self.root, "task", "done", "_quick", "2", "--skip-tests", "--skip-conform")
        self.assertEqual(run(self.root, "quick", "việc ba").stdout.strip(), "3")

    def test_quick_task_closes_through_the_same_gate(self):
        write(self.root, ".claude/instructions/rules.json", json.dumps({"rules": [
            {"id": "color", "type": "forbidden-pattern", "in": "lib/**", "regex": r"Color\(0x", "message": "màu từ theme"}]}))
        write(self.root, "lib/a.dart", "final c = Color(0xFF000000);\n")
        run(self.root, "quick", "đổi màu", "--files", "lib/a.dart")
        r = run(self.root, "task", "done", "_quick", "1", "--skip-tests")
        self.assertEqual(r.returncode, 1)
        self.assertIn("conform", r.stderr)
        write(self.root, "lib/a.dart", "final c = theme.primary;\n")
        self.assertEqual(run(self.root, "task", "done", "_quick", "1", "--skip-tests").returncode, 0)
        self.assertEqual(self.quick()["tasks"][0]["status"], "done")

    def test_quick_has_no_steps(self):
        run(self.root, "quick", "a")
        for step in ("spec", "plan", "verify", "done"):
            r = run(self.root, "feature", "step", "_quick", step)
            self.assertEqual(r.returncode, 1, step)
            self.assertIn("/quick", r.stderr)
        self.assertEqual(self.quick()["step"], "build")
        self.assertEqual(run(self.root, "feature", "add", "_quick").returncode, 1)

    def test_needs_a_title(self):
        r = run(self.root, "quick", "  ")
        self.assertEqual(r.returncode, 1)
        self.assertFalse("_quick" in state_of(self.root)["features"])

    def test_brief_and_show_only_mention_open_quick_work(self):
        run(self.root, "quick", "việc đang dở")
        self.assertIn("việc đang dở", run(self.root, "show", "--brief").stdout)
        run(self.root, "task", "done", "_quick", "1", "--skip-tests", "--skip-conform")
        self.assertNotIn("_quick", run(self.root, "show", "--brief").stdout)
        out = run(self.root, "show").stdout
        self.assertNotIn("việc đang dở", out)                            # việc nhỏ đã xong không dồn lại trong /where
        self.assertIn("1 việc nhỏ đã xong", out)

    def test_brief_counts_finished_quick_and_done_features(self):
        run(self.root, "quick", "a")
        run(self.root, "task", "done", "_quick", "1", "--skip-tests", "--skip-conform")
        out = run(self.root, "show", "--brief").stdout
        self.assertIn("1 việc nhỏ (/quick) đã xong", out)
        run(self.root, "feature", "add", "login")
        force_step(self.root, "login", "done")
        out = run(self.root, "show", "--brief").stdout
        self.assertNotIn("chưa có feature nào", out)                      # login đã done, không phải chưa có
        self.assertIn("1 feature đã done", out)

    def test_reports_survive_quick_tasks(self):
        run(self.root, "quick", "a", "--files", "lib/a.dart")
        for tool in ("implementation.py", "report.py", "usage.py"):
            r = subprocess.run([sys.executable, str(TOOL.parent / tool), "--root", str(self.root)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{tool}: {r.stderr[-300:]}")


class StopSignalTest(unittest.TestCase):
    """Vòng auto dừng theo dòng DỪNG của tool, không tự đếm."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        run(self.root, "init")
        add_at_build(self.root, "login")
        # rules.json hỏng thì conform thoát 2 và cổng coi là bỏ qua; cần một vi phạm thật để cổng trượt
        write(self.root, ".claude/instructions/rules.json", json.dumps({"rules": [
            {"id": "color", "type": "forbidden-pattern", "in": "lib/**", "regex": r"Color\(0x", "message": "màu từ theme"}]}))
        write(self.root, "lib/a.dart", "final c = Color(0xFF000000);\n")
        run(self.root, "task", "add", "login", "a", "--files", "lib/a.dart")
        run(self.root, "task", "start", "login", "1")

    def tearDown(self):
        self.tmp.cleanup()

    def fail_done(self):
        r = run(self.root, "task", "done", "login", "1", "--skip-tests")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        return r.stderr

    def gate_fail(self):
        return state_of(self.root)["features"]["login"]["tasks"][0]["gate_fail"]

    def test_third_same_failure_says_stop(self):
        self.assertNotIn("DỪNG", self.fail_done())
        self.assertNotIn("DỪNG", self.fail_done())
        err = self.fail_done()
        self.assertIn("DỪNG: task #1 trượt cổng 3 lần liên tiếp (conform)", err)
        self.assertIn("state.py task block login 1", err)
        self.assertEqual(self.gate_fail(), {"kinds": ["conform"], "n": 3})
        # người dùng bảo làm tiếp: không nhắc lại mỗi lần, tới bội số kế mới dừng nữa
        self.assertNotIn("DỪNG", self.fail_done())
        self.assertNotIn("DỪNG", self.fail_done())
        self.assertIn("trượt cổng 6 lần liên tiếp", self.fail_done())

    def test_restart_resets_counter(self):
        self.fail_done()
        self.fail_done()
        run(self.root, "task", "start", "login", "1")
        self.assertEqual(self.gate_fail(), {"kinds": [], "n": 0})
        self.assertNotIn("DỪNG", self.fail_done())

    def test_success_resets_counter(self):
        self.fail_done()
        self.assertEqual(run(self.root, "task", "done", "login", "1", "--skip-tests", "--skip-conform").returncode, 0)
        self.assertEqual(self.gate_fail(), {"kinds": [], "n": 0})

    def test_different_failure_kind_restarts_the_count(self):
        self.fail_done()
        self.fail_done()
        write(self.root, ".claude/instructions/toolchain.json", json.dumps({"test": "false"}))
        r = run(self.root, "task", "done", "login", "1", "--skip-conform")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)    # hết lỗi conform, giờ trượt test: đang tiến
        self.assertNotIn("DỪNG", r.stderr)
        self.assertEqual(self.gate_fail(), {"kinds": ["test"], "n": 1})

    def test_third_verify_fail_says_stop(self):
        force_step(self.root, "login", "verify")
        rs = [run(self.root, "verify", "login", "fail", "--issue", "lech-spec") for _ in range(4)]
        self.assertIn("về bước build", rs[0].stdout)
        self.assertNotIn("DỪNG", rs[1].stdout + rs[1].stderr)
        self.assertIn("DỪNG: verify fail 3 lần liên tiếp", rs[2].stderr)      # cùng luồng với DỪNG của task done
        self.assertNotIn("về bước build", rs[2].stdout)
        self.assertEqual(rs[2].returncode, 0)                                 # kết quả verify vẫn ghi được
        self.assertNotIn("DỪNG", rs[3].stdout + rs[3].stderr)
        self.assertIn("về bước build", rs[3].stdout)

    def test_pass_breaks_the_streak(self):
        force_step(self.root, "login", "verify")
        for result in ("fail", "fail", "pass", "fail"):
            if result == "pass":                       # pass ngay sau fail chỉ ghi được sau một vòng về build
                force_step(self.root, "login", "build"); force_step(self.root, "login", "verify")
            out = run(self.root, "verify", "login", result).stdout
        self.assertNotIn("DỪNG", out)
        self.assertIn("về bước build", out)


if __name__ == "__main__":
    unittest.main()
