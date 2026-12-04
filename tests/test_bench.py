import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "bench" / "bench.py"

# Agent giả: có napoleon thì viết gọn và đúng chỗ, không có thì viết dài và đặt repository sai thư mục.
STUB = '''
import json, os, sys
from pathlib import Path
import subprocess
mode = os.environ.get("STUB_MODE", "")
if mode == "fail":
    sys.exit(3)
if mode == "login":
    print(json.dumps({"is_error": True, "result": "Not logged in", "junk": "x" * 2000})); sys.exit(1)
if mode == "list":
    print("[]"); sys.exit(0)
assert "-p" in sys.argv and "--output-format" in sys.argv, sys.argv
if mode == "noop":
    pass
elif mode == "dup":
    with open("lib/features/login/bloc/login_bloc.dart", "a") as f:
        f.write("class OtherCubit {}\\n")
    cost = 0.1
elif Path(".claude/CLAUDE.md").exists():
    Path("lib/data/session_repository.dart").write_text("class SessionRepository {}\\n" * 3)
    cost = 0.5
else:
    Path("lib/features/login/session_repository.dart").write_text("class SessionRepository {}\\n" * 8)
    Path("notes.md").write_text("ghi chú\\n" * 50)
    cost = 0.2
if mode == "commit":
    subprocess.run(["git", "add", "-A"], check=True)
    subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-q", "-m", "xong"], check=True)
print(json.dumps({"total_cost_usd": 0.0 if mode == "noop" else cost, "duration_ms": 4000, "num_turns": 3, "is_error": False,
                  "usage": {"output_tokens": 120}}))
'''


class BenchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.stub = self.dir / "stub.py"
        self.stub.write_text(STUB, encoding="utf-8")
        self.out = self.dir / "bench.json"

    def tearDown(self):
        self.tmp.cleanup()

    def bench(self, *args, **env):
        return subprocess.run(
            [sys.executable, str(BENCH), "--out", str(self.out), *args], capture_output=True, text=True,
            env={**os.environ, "NAPOLEON_BENCH_CMD": f"{sys.executable} {self.stub}", **env})

    def test_both_arms_measured_with_the_same_yardstick(self):
        r = self.bench("--task", "logout", "--runs", "2")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(len(data["runs"]), 4)                       # 1 đề × 2 nhánh × 2 lần
        s = {x["arm"]: x for x in data["summary"]}
        self.assertEqual((s["tran"]["ok"], s["napoleon"]["ok"]), (2, 2))
        self.assertEqual(s["napoleon"]["added"], 3)
        self.assertEqual(s["tran"]["added"], 8, "chỉ đếm lib/ và test/, không đếm notes.md")
        self.assertEqual(s["napoleon"]["violations"], 0, "file của bộ napoleon cài vào không được tính là vi phạm mới")
        self.assertEqual(s["tran"]["violations"], 1)                 # repository ngoài lib/data
        self.assertEqual(s["napoleon"]["cost"], 0.5)
        self.assertEqual(s["tran"]["out_tokens"], 120)
        self.assertIn("napoleon", r.stdout)
        self.assertIn("logout", r.stdout)

    def one(self, mode, arm="tran"):
        r = self.bench("--task", "logout", "--runs", "1", "--arm", arm, STUB_MODE=mode)
        return r, json.loads(self.out.read_text(encoding="utf-8"))

    def test_agent_committing_its_work_is_still_measured(self):
        r, data = self.one("commit")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(data["summary"][0]["added"], 8)

    def test_non_object_output_is_an_error_and_results_are_kept(self):
        r, data = self.one("list")
        self.assertEqual(r.returncode, 1)
        self.assertTrue(data["runs"][0]["error"])

    def test_prepare_then_measure_for_sessions_run_by_hand(self):
        """Không có `claude -p` đã đăng nhập: dựng sẵn hai nhánh, chạy agent bằng tay, rồi đo cùng một thước."""
        work = self.dir / "tay"
        r = subprocess.run([sys.executable, str(BENCH), "--prepare", str(work)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((work / "tran" / ".claude").exists())
        self.assertTrue((work / "napoleon" / ".claude" / "CLAUDE.md").exists())
        for arm in ("tran", "napoleon"):
            self.assertIn(str(work / arm), r.stdout)
        bad = work / "tran" / "lib" / "features" / "login" / "session_repository.dart"
        bad.write_text("class SessionRepository {}\n" * 8)
        subprocess.run(["git", "add", "-A"], cwd=work / "tran", check=True)
        subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-q", "-m", "xong"],
                       cwd=work / "tran", check=True)
        (work / "napoleon" / "lib" / "data" / "session_repository.dart").write_text("class SessionRepository {}\n" * 3)
        r = subprocess.run([sys.executable, str(BENCH), "--measure", str(work), "--out", str(self.out)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = {x["arm"]: x for x in json.loads(self.out.read_text(encoding="utf-8"))["summary"]}
        self.assertEqual((s["tran"]["added"], s["tran"]["violations"]), (8, 1))
        self.assertEqual((s["napoleon"]["added"], s["napoleon"]["violations"]), (3, 0))
        self.assertIsNone(s["tran"]["cost"], "chạy tay không có số chi phí: để trống, không ghi 0")

    def test_prepare_refuses_existing_dir(self):
        (self.dir / "tay").mkdir()
        (self.dir / "tay" / "x").write_text("giữ")
        r = subprocess.run([sys.executable, str(BENCH), "--prepare", str(self.dir / "tay")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertTrue((self.dir / "tay" / "x").exists())

    def test_agent_error_shows_its_own_message(self):
        """Claude Code báo lỗi trong trường result của JSON, kể cả khi thoát khác 0."""
        r, data = self.one("login")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Not logged in", data["runs"][0]["error"])
        self.assertIn("Not logged in", r.stderr)

    def test_run_that_changes_nothing_is_not_a_zero(self):
        """Agent dừng lại hỏi hoặc không làm gì: 0 dòng thêm không phải là 'viết gọn'."""
        r, data = self.one("noop")
        self.assertEqual(r.returncode, 1)
        self.assertIn("không đổi file", data["runs"][0]["error"])
        self.assertIsNone(data["summary"][0]["added"])

    def test_second_violation_of_same_rule_in_same_file_counts(self):
        r, data = self.one("dup")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(data["summary"][0]["violations"], 1)

    def test_prompt_tells_headless_agent_not_to_wait_for_answers(self):
        sys.path.insert(0, str(ROOT / "bench"))
        import bench
        self.assertIn("Không hỏi lại", bench.HEADLESS)

    def test_failed_run_is_reported_not_averaged(self):
        r = self.bench("--task", "logout", "--runs", "1", "--arm", "tran", STUB_MODE="fail")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertTrue(data["runs"][0]["error"])
        s = data["summary"][0]
        self.assertEqual(s["ok"], 0)
        self.assertIsNone(s["added"])

    def test_unknown_task_lists_known_ones(self):
        r = self.bench("--task", "không-có")
        self.assertEqual(r.returncode, 2)
        self.assertIn("logout", r.stderr)

    def test_tasks_file_is_valid(self):
        tasks = json.loads((ROOT / "bench" / "tasks.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(tasks), 3)
        for t in tasks:
            self.assertRegex(t["id"], r"^[a-z0-9-]+$")
            self.assertTrue(t["prompt"].strip())


if __name__ == "__main__":
    unittest.main()
