import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import force_step  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".claude/tools/state.py"
TOOL = ROOT / ".claude/tools/plancheck.py"
SPEC = ("# Spec\n\n## Yêu cầu\n1. Khi A thì B\n2. Khi C thì D\n\n"
        "## Kịch bản lần hai\n- 3. Bấm hai lần → một request\n- Mất mạng → <…>\n")


def sh(tool, root, *args):
    return subprocess.run([sys.executable, str(tool), "--root", str(root), *args], capture_output=True, text=True)


class PlanCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        sh(STATE, self.root, "init")
        sh(STATE, self.root, "feature", "add", "login")
        self.put("docs/napoleon/features/login/spec.md", SPEC)
        self.put("lib/a.dart", "class A {}\n")

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def add(self, *flags):
        return sh(STATE, self.root, "task", "add", "login", "t", *flags)

    def check(self):
        return sh(TOOL, self.root, "login")

    def index(self, *names, table=True):
        db = self.root / ".codegraph/codegraph.db"
        db.parent.mkdir(exist_ok=True)
        con = sqlite3.connect(db)
        if table:
            con.execute("CREATE TABLE nodes (id TEXT, kind TEXT, name TEXT, file_path TEXT, start_line INTEGER)")
            con.executemany("INSERT INTO nodes VALUES (?, 'class', ?, 'lib/a.dart', 1)", [(n, n) for n in names])
        else:
            con.execute("CREATE TABLE other (x TEXT)")
        con.commit()
        con.close()

    def test_clean_plan_passes(self):
        self.add("--files", "lib/a.dart", "--new", "lib/b.dart", "--reqs", "1,2,3")
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("plancheck: 1 task, 3 yêu cầu — đạt", r.stdout)

    def test_task_without_files(self):
        self.add("--reqs", "1,2,3")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("task #1: chưa khai --files", r.stdout)
        self.assertIn("plancheck: 1 vi phạm", r.stdout)

    def test_missing_file_and_existing_new(self):
        self.add("--files", "lib/ghost.dart", "--new", "lib/a.dart", "--reqs", "1,2,3")
        out = self.check().stdout
        self.assertIn("task #1: file không tồn tại: lib/ghost.dart (file sẽ tạo → khai --new)", out)
        self.assertIn("task #1: --new lib/a.dart đã tồn tại", out)

    def test_path_outside_project(self):
        self.add("--files", "../x.dart,/etc/hosts", "--reqs", "1,2,3")
        out = self.check().stdout
        self.assertIn("task #1: đường dẫn ngoài dự án: ../x.dart", out)
        self.assertIn("task #1: đường dẫn ngoài dự án: /etc/hosts", out)

    def test_uncovered_and_unknown_requirement(self):
        self.add("--files", "lib/a.dart", "--reqs", "1,9")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("task #1: --reqs #9 không có trong spec.md", r.stdout)
        self.assertIn("yêu cầu #2 chưa có task nào nhận (--reqs)", r.stdout)
        self.assertIn("yêu cầu #3 chưa có task nào nhận (--reqs)", r.stdout)   # dòng `- 3.` ở Kịch bản lần hai

    def test_indented_numbered_lines_are_detail_not_requirements(self):
        self.put("docs/napoleon/features/login/spec.md",
                 "## Yêu cầu\n1. Khi A thì B\n   1. bước con\n   2) bước con nữa\n  - 7. ghi chú thụt lề\n2. Khi C thì D\n")
        self.add("--files", "lib/a.dart", "--reqs", "1,2")
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("2 yêu cầu", r.stdout)

    def test_dropped_task_does_not_cover(self):
        self.add("--files", "lib/a.dart", "--reqs", "1,2")
        self.add("--files", "lib/a.dart", "--reqs", "3")
        self.put("docs/napoleon/features/login/spec.md", SPEC.split("## Kịch bản")[0])   # lúc bỏ, spec chưa có #3
        self.assertEqual(sh(STATE, self.root, "task", "drop", "login", "2", "người dùng bỏ").returncode, 0)
        self.put("docs/napoleon/features/login/spec.md", SPEC)                           # rồi spec thêm lại #3
        self.assertIn("yêu cầu #3 chưa có task nào nhận", self.check().stdout)

    def test_dropped_task_is_not_checked(self):
        self.add("--files", "lib/a.dart", "--reqs", "1,2,3")
        self.add()
        sh(STATE, self.root, "task", "drop", "login", "2", "người dùng bỏ")
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("1 task", r.stdout)

    def test_duplicate_and_gapped_numbers(self):
        self.put("docs/napoleon/features/login/spec.md", "## Yêu cầu\n1. a\n2. b\n2. c\n5. d\n")
        self.add("--files", "lib/a.dart", "--reqs", "1,2,5")
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("3 yêu cầu", r.stdout)

    def test_symbol_checked_against_index(self):
        self.index("LoginCubit")
        self.add("--files", "lib/a.dart", "--reqs", "1,2,3", "--symbols", "LoginCubit,Ghost")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("task #1: symbol 'Ghost' không có trong index codegraph", r.stdout)
        self.assertNotIn("'LoginCubit'", r.stdout)

    def test_runs_from_project_root_without_root_flag(self):
        self.index("A")
        self.add("--files", "lib/a.dart", "--reqs", "1,2,3", "--symbols", "A")
        r = subprocess.run([sys.executable, str(TOOL), "login"], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_no_index_or_broken_index_skips_symbols_only(self):
        self.add("--files", "lib/ghost.dart", "--reqs", "1,2,3", "--symbols", "Ghost")
        for broken in (False, True):
            if broken:
                self.index(table=False)
            r = self.check()
            self.assertEqual(r.returncode, 1, broken)                       # file ma vẫn bị bắt
            self.assertIn("symbol: bỏ qua, không đọc được index codegraph", r.stdout)
            self.assertNotIn("symbol 'Ghost'", r.stdout)

    def test_no_symbols_declared_means_no_skip_note(self):
        self.add("--files", "lib/a.dart", "--reqs", "1,2,3")
        self.assertNotIn("symbol:", self.check().stdout)

    def test_missing_spec_is_a_violation(self):
        (self.root / "docs/napoleon/features/login/spec.md").unlink()
        self.add("--files", "lib/a.dart")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("chưa có docs/napoleon/features/login/spec.md", r.stdout)

    def test_new_file_is_only_required_absent_before_the_task_starts(self):
        """Lùi về plan rồi tiến lại: file do chính task tạo ra không được chặn cổng."""
        self.add("--new", "lib/b.dart", "--reqs", "1,2,3")
        self.put("lib/b.dart", "class B {}\n")
        self.assertIn("--new lib/b.dart đã tồn tại", self.check().stdout)      # task còn todo: trùng file có sẵn
        force_step(self.root, "login", "build")
        sh(STATE, self.root, "task", "start", "login", "1")
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_file_removed_by_a_started_task_is_not_missing(self):
        """Task gỡ code cũ khai file nó xoá; sau khi task chạy, file vắng không phải lỗi plan."""
        self.put("lib/old.dart", "class Old {}\n")
        self.add("--files", "lib/a.dart,lib/old.dart", "--reqs", "1,2,3")
        self.add("--files", "lib/ghost.dart", "--reqs", "1")
        (self.root / "lib/old.dart").unlink()
        out = self.check().stdout
        self.assertIn("task #1: file không tồn tại: lib/old.dart", out)        # còn todo: vẫn báo
        force_step(self.root, "login", "build")
        sh(STATE, self.root, "task", "start", "login", "1")
        out = self.check().stdout
        self.assertNotIn("lib/old.dart", out)
        self.assertIn("task #2: file không tồn tại: lib/ghost.dart", out)

    def test_number_reused_across_sections_is_a_violation(self):
        """Kịch bản lần hai đánh số lại từ 1 thì trộn vào Yêu cầu và không ai kiểm nó có task nhận."""
        self.put("docs/napoleon/features/login/spec.md",
                 "## Yêu cầu\n1. a\n2. b\n\n## Kịch bản lần hai\n- 1. bấm hai lần → một request\n")
        self.add("--files", "lib/a.dart", "--reqs", "1,2")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("số #1 dùng ở cả mục \"Yêu cầu\" lẫn \"Kịch bản lần hai\"", r.stdout)

    def test_unknown_feature_is_one_line(self):
        r = sh(TOOL, self.root, "nope")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
