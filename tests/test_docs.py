"""Kiểm tra cấu trúc markdown của bộ: frontmatter, độ dài, dấu generated."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
C = ROOT / ".claude"
GEN = "<!-- napoleon:generated -->"


def frontmatter(path):
    """Frontmatter chỉ hợp lệ khi '---' ở dòng 1 (Claude Code không bỏ qua comment phía trước)."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return m.group(1) if m else None


def body_after_frontmatter(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n.*?\n---\n(.*)$", text, re.S)
    return m.group(1) if m else text


def fm_field(fm, key):
    """Giá trị field, gồm cả dòng tiếp theo thụt đầu dòng (multi-line)."""
    m = re.search(rf"^{key}:(.*(?:\n[ \t]+.*)*)", fm, re.M)
    return m.group(1).strip() if m else None


class DocsTest(unittest.TestCase):
    def test_claude_md_under_100_lines(self):
        n = len((C / "CLAUDE.md").read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(n, 100)
        self.assertGreater(n, 20, "CLAUDE.md còn là placeholder")

    def test_every_skill_has_frontmatter(self):
        skills = sorted(C.glob("skills/*/SKILL.md"))
        self.assertGreaterEqual(len(skills), 7)
        for s in skills:
            fm = frontmatter(s)
            self.assertIsNotNone(fm, s)
            self.assertEqual(fm_field(fm, "name"), s.parent.name, s)
            desc = fm_field(fm, "description")
            self.assertTrue(desc, s)
            self.assertLessEqual(len(desc.splitlines()), 3, s)

    def test_every_command_has_description(self):
        cmds = sorted(C.glob("commands/*.md"))
        self.assertEqual({c.stem for c in cmds},
                         {"map-codebase", "start-build", "setup-agents", "feature", "where", "report", "retro", "sync-docs",
                          "stack", "perf", "quick"})
        for c in cmds:
            fm = frontmatter(c)
            self.assertIsNotNone(fm, c)
            self.assertTrue(fm_field(fm, "description"), c)

    def test_agent_frontmatter(self):
        agents = sorted(C.glob("agents/*.md"))
        self.assertEqual([a.stem for a in agents], ["bug-hunter", "perf-hunter", "verifier"])
        for a in agents:
            fm = frontmatter(a)
            for k in ("name", "description", "tools"):
                self.assertTrue(fm_field(fm, k), (a, k))
            self.assertEqual(fm_field(fm, "name"), a.stem)
            self.assertLessEqual(len(fm_field(fm, "description").splitlines()), 3)
            self.assertNotRegex(fm_field(fm, "tools"), r"\b(Write|Edit)\b", f"{a}: agent kiểm tra phải chỉ đọc")

    def test_conventions_template_common_block_is_filled(self):
        """Khối 'Chung' phải điền sẵn (không placeholder), các khối khác được phép có placeholder."""
        text = (C / "templates" / "conventions.md").read_text(encoding="utf-8")
        for h in ("## Chung", "## Theo stack", "## Bổ sung của bạn", "## Không kiểm tự động"):
            self.assertIn(h, text)
        common = text.split("## Chung", 1)[1].split("## Theo stack", 1)[0]
        self.assertNotRegex(common, r"<[^>]*>", "khối Chung còn placeholder")
        self.assertGreaterEqual(common.count("[rule:"), 3)

    def test_every_convention_line_is_tagged(self):
        """Mỗi dòng quy ước có [rule: …] hoặc [tay]; dưới 'Không kiểm tự động' thì không cần."""
        text = (C / "templates" / "conventions.md").read_text(encoding="utf-8")
        manual = False
        for n, line in enumerate(text.splitlines(), 1):
            if line.startswith("#"):
                manual = "Không kiểm tự động" in line
                continue
            body = line.strip()
            if not body.startswith("- ") or manual or body[2:].lstrip().startswith("<"):
                continue
            self.assertRegex(body, r"\[rule: [^\]]+\]|\[tay\]", f"conventions.md:{n}")

    def test_agent_declares_mcp_tools_it_uses(self):
        for a in sorted(C.glob("agents/*.md")):
            tools = fm_field(frontmatter(a), "tools") or ""
            for mcp in set(re.findall(r"codegraph_\w+", body_after_frontmatter(a))):
                self.assertIn(mcp, tools, f"{a}: thân nhắc {mcp} nhưng frontmatter tools không khai")

    def test_settings_hooks_cover_guard(self):
        s = json.loads((C / "settings.json").read_text(encoding="utf-8"))
        pre = s["hooks"]["PreToolUse"][0]
        self.assertIn("Bash", pre["matcher"])
        self.assertIn("Write", pre["matcher"])
        self.assertIn("guard.py", pre["hooks"][0]["command"])
        post = " ".join(h["hooks"][0]["command"] for h in s["hooks"]["PostToolUse"])
        self.assertIn("check.sh", post)
        self.assertIn("guard.py --post", post)

    def test_tools_present(self):
        names = {p.name for p in (C / "tools").glob("*.py")}
        self.assertEqual({"state.py", "conform.py", "audit.py", "report.py", "sources.py", "imports.py",
                          "affected.py", "guard.py", "funcs.py", "globs.py", "cgdb.py", "stack.py", "perf.py",
                          "implementation.py", "usage.py", "plancheck.py"}, names)

    def test_brief_template_exists(self):
        text = (C / "templates" / "brief.md").read_text(encoding="utf-8")
        self.assertIn("nguyên văn", text)

    def test_feature_loop_names_spec_plan_paths(self):
        text = (C / "skills" / "auto" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("docs/napoleon/features/<tên>/spec.md", text)
        self.assertIn("docs/napoleon/features/<tên>/plan.md", text)
        self.assertIn("docs/superpowers", text)  # phải nói rõ KHÔNG dùng

    def test_generated_templates_marked_after_frontmatter(self):
        for name in ("feature-skill.md", "feature-agent.md", "path-rule.md", "project-command.md"):
            p = C / "templates" / name
            self.assertTrue(p.exists(), p)
            self.assertIsNotNone(frontmatter(p), f"{p}: frontmatter phải ở dòng 1")
            first_body = body_after_frontmatter(p).lstrip("\n").splitlines()[0]
            self.assertEqual(first_body, GEN, p)

    def test_frontmatter_descriptions_yaml_safe(self):
        """Giá trị description chứa ': ' phải được bọc trong ngoặc kép để parser YAML chặt không hỏng."""
        files = list(C.glob("skills/*/SKILL.md")) + list(C.glob("commands/*.md")) + list(C.glob("agents/*.md")) \
            + [C / "templates" / n for n in ("feature-skill.md", "feature-agent.md")]
        for f in files:
            fm = frontmatter(f)
            self.assertIsNotNone(fm, f)
            for key in ("description", "argument-hint"):
                v = fm_field(fm, key)
                if v and ": " in v:
                    self.assertTrue(v.startswith('"') and v.endswith('"'), f"{f}: {key} chứa ': ' mà không bọc ngoặc kép")

    def test_reference_files_under_80_lines(self):
        refs = sorted(C.glob("skills/architecture-interview/references/*.md"))
        self.assertGreaterEqual(len(refs), 7)
        for r in refs:
            self.assertLessEqual(len(r.read_text(encoding="utf-8").splitlines()), 80, r)

    def test_templates_json_valid(self):
        for name in ("rules.json", "toolchain.json"):
            data = json.loads((C / "templates" / name).read_text(encoding="utf-8"))
            self.assertTrue(data)

    def test_module_map_template_has_allowed_table(self):
        text = (C / "templates" / "module-map.md").read_text(encoding="utf-8")
        self.assertIn("## Phụ thuộc cho phép", text)
        self.assertRegex(text, r"\|\s*từ\s*\|\s*đến\s*\|")

    def test_verify_template_sections(self):
        text = (C / "templates" / "verify.md").read_text(encoding="utf-8")
        for h in ("## Máy", "## Verifier", "## Săn lỗi", "## Người"):
            self.assertIn(h, text)
        self.assertLess(text.index("## Săn lỗi"), text.index("## Người"), "ô Săn lỗi phải nằm ngoài mục Người để chặn done")

    def test_perf_hook_is_soft(self):
        """Spec khai ca, verify đo khi có máy; không đo được thì rơi xuống mục Người chứ không chặn done."""
        self.assertIn("## Ngân sách hiệu năng", (C / "templates" / "spec.md").read_text(encoding="utf-8"))
        verify = (C / "templates" / "verify.md").read_text(encoding="utf-8")
        self.assertLess(verify.index("perf.py"), verify.index("## Verifier"))
        skill = (C / "skills" / "verifying" / "SKILL.md").read_text(encoding="utf-8")
        hook = skill.split("### Đo trên máy thật", 1)[1].split("## Lớp 2", 1)[0]
        for k in ("perf.py <ca>", "Exit 1", "Exit 2", "## Người", "Không chặn"):
            self.assertIn(k, hook)

    def test_spec_template_has_second_time_scenarios(self):
        text = (C / "templates" / "spec.md").read_text(encoding="utf-8")
        self.assertIn("## Kịch bản lần hai", text)
        for k in ("Gọi lại", "Mất mạng", "Xung đột", "Rời màn hình", "dùng chung"):
            self.assertIn(k, text)

    def test_implementation_report_is_documented(self):
        claude = (C / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("implementation.py", claude)
        self.assertIn("docs/napoleon/implementation.md", claude)
        self.assertIn("routes.md", claude)
        for rel in ("commands/where.md", "commands/report.md"):
            self.assertIn("implementation.py", (C / rel).read_text(encoding="utf-8"), rel)
        loop = (C / "skills/auto/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("--routes", loop)
        self.assertIn("routes.md", loop)
        self.assertIn("routes.md", (C / "skills/architecture-interview/SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("implementation.md", (C / "skills/napoleon-core/SKILL.md").read_text(encoding="utf-8"))
        self.assertTrue((C / "templates/routes.md").exists())

    def test_least_code_ladder_has_a_gate(self):
        """Thang viết ít chỉ là chữ nếu verifier không soi: quy tắc, bước build và ô verify phải cùng có."""
        claude = (C / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("Viết ít nhất mà đủ", claude)
        self.assertIn("ngoài spec", claude)
        self.assertIn("Viết ít nhất mà đủ", (C / "skills/auto/SKILL.md").read_text(encoding="utf-8"))
        verifier = (C / "agents/verifier.md").read_text(encoding="utf-8")
        self.assertGreaterEqual(verifier.count("Code thừa"), 2, "verifier cần bước soi và dòng trả về")
        step = next(l for l in verifier.splitlines() if "Code thừa:" in l and l[0].isdigit())
        for required in ("architecture.md", "conventions.md"):
            self.assertIn(required, step, "thứ kiến trúc/quy ước đòi (vd XxxManager) không được tính là thừa")
        verify = (C / "templates/verify.md").read_text(encoding="utf-8")
        box = verify.index("code thừa")
        self.assertLess(verify.index("## Verifier"), box)
        self.assertLess(box, verify.index("## Săn lỗi"), "ô code thừa phải nằm ngoài mục Người để chặn done")

    def test_closing_line_rule(self):
        claude = (C / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("Báo xong kèm phần chưa làm", claude)
        self.assertIn("chưa kiểm", claude)

    def test_auto_loop_is_documented(self):
        """Auto là mặc định: quy tắc, skill, lệnh và template phải cùng nói một điều."""
        claude = (C / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertNotIn("mỗi lượt một bước", claude)
        self.assertNotIn("Không truyền bước → bước kế tiếp", claude)
        self.assertNotIn("làm bước kế tiếp", (ROOT / "README.md").read_text(encoding="utf-8"))
        conventions = (C / "templates/conventions.md").read_text(encoding="utf-8")
        self.assertNotIn("Không chọn hộ", conventions)      # khối này copy nguyên văn vào mọi dự án
        self.assertIn("tự quyết", conventions)
        for s in ("chạy liền tới `done`", "Tự quyết", "khó đảo ngược", "DỪNG"):
            self.assertIn(s, claude, s)
        loop = (C / "skills/auto/SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("dừng chờ người dùng", loop)
        self.assertNotIn("chưa duyệt bước này", loop)
        for s in ("## Khi nào dừng", "## Tự quyết hay hỏi", "plancheck.py", "--reqs", "--new", "task set",
                  "DỪNG", "session note"):
            self.assertIn(s, loop, s)
        cmd = (C / "commands/feature.md").read_text(encoding="utf-8")
        self.assertIn("tới `done`", cmd)
        self.assertIn("--reqs", cmd)
        self.assertIn("## Tự quyết", (C / "templates/spec.md").read_text(encoding="utf-8"))
        self.assertIn("--reqs", (C / "templates/plan.md").read_text(encoding="utf-8"))

    def test_quick_command_keeps_the_gate(self):
        quick = (C / "commands/quick.md").read_text(encoding="utf-8")
        for s in ("state.py quick", "task done _quick", "test đỏ", "/feature", "--skip-"):
            self.assertIn(s, quick, s)
        self.assertIn("/quick", (C / "CLAUDE.md").read_text(encoding="utf-8"))
        self.assertIn("/quick", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_spec_template_asks_for_boundaries(self):
        text = (C / "templates/spec.md").read_text(encoding="utf-8")
        section = text.split("## Lỗi, trạng thái rỗng & biên", 1)[1].split("\n## ", 1)[0]
        for k in ("Giới hạn", "Thứ tự", "Định dạng"):
            self.assertIn(k, section, k)

    def test_where_checks_staleness_and_start_build_chains(self):
        where = (C / "commands/where.md").read_text(encoding="utf-8")
        for s in ("stack.py --check", "codegraph status", "sources.py diff"):
            self.assertIn(s, where, s)
        start = (C / "commands/start-build.md").read_text(encoding="utf-8")
        self.assertIn("map-codebase", start)
        self.assertIn("setup-agents", start)
        self.assertNotIn('rồi: "Chạy `/setup-agents`', start)       # tự làm, không nhắc người dùng chạy

    def test_templates_allow_not_applicable(self):
        for rel in ("templates/architecture.md", "templates/project.md", "skills/architecture-interview/SKILL.md"):
            self.assertIn("không áp dụng", (C / rel).read_text(encoding="utf-8"), rel)
        self.assertIn("xoá bước đó", (C / "templates/feature-skill.md").read_text(encoding="utf-8"))

    def test_codegraph_init_always_indexes(self):
        # `codegraph init` trần tạo DB rỗng mà `status` vẫn báo "up to date": agent làm đúng chữ sẽ truy vấn ra rỗng
        files = [*C.rglob("*.md"), *C.glob("tools/*.py"), ROOT / "README.md", ROOT / "tests/smoke.md"]
        bad = [f"{f.relative_to(ROOT)}:{i}" for f in files
               for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
               if re.search(r"codegraph init(?! -i)", line) and "trần" not in line]
        self.assertEqual(bad, [])

    def test_feature_loop_skill_is_gone(self):
        self.assertFalse((C / "skills/feature-loop").exists())
        text = (C / "skills/auto/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: auto\n", text)
        for p in [*C.glob("commands/*.md"), *C.glob("skills/*/SKILL.md"), *C.glob("agents/*.md"),
                  *C.glob("templates/*.md"), C / "CLAUDE.md", ROOT / "README.md"]:
            self.assertNotIn("feature-loop", p.read_text(encoding="utf-8"), p.name)
        self.assertIn(".claude/skills/feature-loop", (ROOT / "install.sh").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
