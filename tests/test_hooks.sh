#!/usr/bin/env bash
# Test 3 hook script + settings.json
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TOOLS="$ROOT/.claude/tools"
FAIL=0
fail() { FAIL=$((FAIL+1)); echo "  FAIL: $1"; }
tmp() { mktemp -d 2>/dev/null || mktemp -d -t nap; }
hook_in() { printf '{"tool_name":"Edit","tool_input":{"file_path":"%s"}}' "$1"; }

echo "test_check_no_toolchain_silent"
T=$(tmp)
OUT=$(hook_in "$T/a.dart" | CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/check.sh"); RC=$?
[ "$RC" -eq 0 ] || fail "exit $RC"
[ -z "$OUT" ] || fail "stdout phải rỗng, nhận: $OUT"

# stdout của check.sh phải là JSON hookSpecificOutput.additionalContext → lấy nội dung text ra
ctx() { python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["hookSpecificOutput"]["additionalContext"]); assert d["hookSpecificOutput"]["hookEventName"]=="PostToolUse"' 2>/dev/null; }

echo "test_check_runs_format_and_analyze_as_json"
T=$(tmp); mkdir -p "$T/.claude/instructions"; cp "$ROOT/tests/fixtures/toolchain.json" "$T/.claude/instructions/"
touch "$T/a.dart"
OUT=$(hook_in "$T/a.dart" | CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/check.sh"); RC=$?
[ "$RC" -eq 0 ] || fail "exit $RC"
CTX=$(echo "$OUT" | ctx) || fail "stdout không phải JSON additionalContext: $OUT"
echo "$CTX" | grep -q "FMT $T/a.dart" || fail "không chạy format: $CTX"
echo "$CTX" | grep -q "ANA $T/a.dart" || fail "không chạy analyze: $CTX"

echo "test_check_format_fails_still_exit0"
touch "$T/B.kt"
OUT=$(hook_in "$T/B.kt" | CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/check.sh"); RC=$?
[ "$RC" -eq 0 ] || fail "exit $RC"
echo "$OUT" | ctx | grep -q "LOI" || fail "không in lỗi format: $OUT"

echo "test_check_path_with_spaces"
mkdir -p "$T/my dir"; touch "$T/my dir/a b.dart"
OUT=$(hook_in "$T/my dir/a b.dart" | CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/check.sh")
echo "$OUT" | ctx | grep -qF "FMT $T/my dir/a b.dart" || fail "đường dẫn có khoảng trắng bị vỡ: $OUT"

echo "test_check_stdin_reading_formatter"
T2=$(tmp); mkdir -p "$T2/.claude/instructions"
echo '{"by_ext":{".dart":{"format":"cat >/dev/null; echo FMT","analyze":"echo ANA"}}}' > "$T2/.claude/instructions/toolchain.json"
OUT=$(hook_in "$T2/a.dart" | CLAUDE_PROJECT_DIR="$T2" bash "$TOOLS/check.sh")
echo "$OUT" | ctx | grep -q "ANA" || fail "formatter đọc stdin nuốt lệnh sau: $OUT"

echo "test_check_unknown_ext_silent"
OUT=$(hook_in "$T/x.xyz" | CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/check.sh")
[ -z "$OUT" ] || fail "stdout phải rỗng: $OUT"

echo "test_sync_without_codegraph"
T=$(tmp); (cd "$T" && git init -q && echo x > f && git add f && git -c user.email=a@b -c user.name=t commit -qm i && echo y > f)
OUT=$(cd "$T" && PATH=/usr/bin:/bin CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/codegraph-sync.sh"); RC=$?
[ "$RC" -eq 0 ] || fail "exit $RC"
[ -z "$OUT" ] || fail "stdout phải rỗng: $OUT"

echo "test_session_start_without_state"
T=$(tmp)
OUT=$(CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/session-start.sh"); RC=$?
[ "$RC" -eq 0 ] || fail "exit $RC"
[ -z "$OUT" ] || fail "stdout phải rỗng: $OUT"

echo "test_session_start_with_state"
T=$(tmp); mkdir -p "$T/.claude"; cp -R "$TOOLS" "$T/.claude/tools"
python3 "$TOOLS/state.py" --root "$T" init >/dev/null
python3 "$TOOLS/state.py" --root "$T" feature add login >/dev/null
OUT=$(CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/session-start.sh"); RC=$?
[ "$RC" -eq 0 ] || fail "exit $RC"
echo "$OUT" | grep -q "login" || fail "không in feature: $OUT"
[ "$(echo "$OUT" | wc -l | tr -d ' ')" -le 5 ] || fail "quá 5 dòng"

# ---- guard.py (PreToolUse: chặn ghi file nguồn bằng Bash, chặn sửa tay state.json) ----
G="$TOOLS/guard.py"
T=$(tmp); mkdir -p "$T/lib"
json_cmd() { python3 -c 'import json,sys; print(json.dumps({"command": sys.argv[1]}))' "$1"; }
pre() { printf '{"tool_name":"%s","tool_input":%s}' "$1" "$2" | CLAUDE_PROJECT_DIR="$T" python3 "$G"; }
decision() { python3 -c 'import json,sys
d = sys.stdin.read().strip()
print(json.loads(d)["hookSpecificOutput"]["permissionDecision"] if d else "allow")' 2>/dev/null; }

echo "test_guard_blocks_bash_write_to_source"
while IFS= read -r CMD; do
  [ -n "$CMD" ] || continue
  OUT=$(pre Bash "$(json_cmd "$CMD")")
  [ "$(echo "$OUT" | decision)" = "deny" ] || fail "không chặn: $CMD → $OUT"
done <<'CASES'
cat > lib/a.dart <<EOF
sed -i "" s/a/b/ lib/a.dart
echo x | tee lib/a.dart
cp /other/x.dart lib/a.dart
CASES

echo "test_guard_blocks_python_write_in_heredoc"
OUT=$(pre Bash "$(printf '{"command": "python3 - <<PY\\nopen(\\"lib/a.dart\\", \\"w\\").write(1)\\nPY"}')")
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "không chặn python ghi file nguồn: $OUT"

echo "test_guard_blocks_python_write_through_variable"
OUT=$(pre Bash "$(json_cmd "$(printf 'python3 - lib/a.dart <<PY\nimport sys\np = sys.argv[1]\nopen(p, \"w\").write(\"x\")\nPY')")")
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "không chặn python ghi qua biến: $OUT"
OUT=$(pre Bash "$(json_cmd "$(printf 'python3 - /tmp/x.dart <<PY\nimport sys\np = sys.argv[1]\nopen(p, \"w\").write(\"x\")\nPY')")")
[ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn nhầm ghi qua biến ra thư mục tạm: $OUT"
OUT=$(pre Bash "$(json_cmd "$(printf 'python3 - lib/a.dart <<PY\nimport sys\nprint(open(sys.argv[1]).read())\nPY')")")
[ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn nhầm python chỉ đọc file: $OUT"

echo "test_guard_blocks_piped_task_done"
for CMD in "python3 .claude/tools/state.py task done login 1 | tail -5 && git commit -am x" \
           "python3 .claude/tools/state.py task done _quick 3 2>&1 | head" \
           "python3 .claude/tools/state.py task done login 1 --timeout 60 | grep 'pass' && git commit -m 'x'" \
           "python3 .claude/tools/state.py task done login 1 || true"; do
  OUT=$(pre Bash "$(json_cmd "$CMD")")
  [ "$(echo "$OUT" | decision)" = "deny" ] || fail "không chặn pipe task done: $CMD → $OUT"
done
for CMD in "python3 .claude/tools/state.py task done login 1 && git commit -am x" \
           "python3 .claude/tools/state.py task done login 1; git log | head -3" \
           "python3 .claude/tools/state.py task list login | tail" \
           "echo 'python3 .claude/tools/state.py task done login 1 | tail' >> notes.txt" \
           "git commit -m \"docs: cấm state.py task done | tail\"" \
           "$(printf 'cat > /tmp/x.md <<EOF\nstate.py task done login 1 | tail\nEOF')"; do
  OUT=$(pre Bash "$(json_cmd "$CMD")")
  [ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn nhầm: $CMD → $OUT"
done

echo "test_guard_allows_normal_commands"
while IFS= read -r CMD; do
  [ -n "$CMD" ] || continue
  OUT=$(pre Bash "$(json_cmd "$CMD")")
  [ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn nhầm: $CMD → $OUT"
done <<'CASES'
flutter test 2>&1 | tail -5
dart format lib/
git show HEAD:lib/a.dart > /tmp/old.dart
echo "cat > lib/a.dart" >> docs/note.md
python3 .claude/tools/conform.py
CASES

echo "test_guard_escape_hatch"
OUT=$(printf '{"tool_name":"Bash","tool_input":%s}' "$(json_cmd 'cat > lib/a.dart <<EOF')" \
  | CLAUDE_PROJECT_DIR="$T" NAPOLEON_ALLOW_BASH_WRITES=1 python3 "$G")
[ -z "$OUT" ] || fail "cờ NAPOLEON_ALLOW_BASH_WRITES không mở lối: $OUT"

echo "test_guard_blocks_manual_state_edit"
OUT=$(pre Write '{"file_path":"docs/napoleon/state.json"}')
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "không chặn sửa tay state.json: $OUT"
echo "$OUT" | grep -q "state.py" || fail "thông báo không chỉ sang state.py"
OUT=$(pre Edit '{"file_path":"lib/a.dart"}')
[ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn nhầm Edit file nguồn: $OUT"

echo "test_guard_blocks_manual_implementation_edit"
OUT=$(pre Write '{"file_path":"docs/napoleon/implementation.md"}')
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "không chặn sửa tay implementation.md: $OUT"
echo "$OUT" | grep -q "implementation.py" || fail "thông báo không chỉ sang implementation.py"

echo "test_guard_code_edit_needs_a_task_in_progress"
TK=$(tmp); (cd "$TK" && git init -q)
python3 "$TOOLS/state.py" --root "$TK" init >/dev/null
python3 "$TOOLS/state.py" --root "$TK" feature add login >/dev/null
pre_tk() { printf '{"tool_name":"%s","tool_input":%s}' "$1" "$2" | CLAUDE_PROJECT_DIR="$TK" python3 "$G"; }
for P in "lib/a.dart" "$TK/lib/b.dart"; do
  OUT=$(pre_tk Edit "{\"file_path\":\"$P\"}")
  [ "$(echo "$OUT" | decision)" = "deny" ] || fail "sửa code khi không có task đang làm mà không chặn: $P → $OUT"
done
echo "$OUT" | grep -q "state.py quick" || fail "lời chặn không chỉ lối /quick: $OUT"
OUT=$(pre_tk Write '{"file_path":"docs/site/src/App.tsx"}')
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "code thật trong docs/ (monorepo) lọt: $OUT"
if [ "$(uname)" = "Darwin" ]; then
  UP=$(echo "$TK" | tr '[:lower:]' '[:upper:]')
  OUT=$(pre_tk Edit "{\"file_path\":\"$UP/lib/c.dart\"}")
  [ "$(echo "$OUT" | decision)" = "deny" ] || fail "đường dẫn viết hoa trên macOS lọt: $OUT"
fi
for P in "docs/napoleon/features/login/spec.md" ".claude/tools/x.py" "pubspec.yaml" "/tmp/elsewhere/a.dart" "lib/.gitkeep" \
         "android/app/build.gradle.kts" "vite.config.js"; do
  OUT=$(pre_tk Write "{\"file_path\":\"$P\"}")
  [ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn nhầm file không phải code dự án: $P → $OUT"
done
OUT=$(printf '{"tool_name":"Edit","tool_input":{"file_path":"lib/a.dart"}}' \
  | CLAUDE_PROJECT_DIR="$TK" NAPOLEON_ALLOW_UNTRACKED_EDITS=1 python3 "$G")
[ -z "$OUT" ] || fail "cờ NAPOLEON_ALLOW_UNTRACKED_EDITS không mở lối: $OUT"
python3 - "$TK/docs/napoleon/state.json" <<'PY'
import json, sys
p = sys.argv[1]; s = json.load(open(p))
s["features"]["login"]["tasks"] = [{"id": 1, "title": "a", "status": "in_progress"}]   # task bỏ dở rồi lùi về spec
s["features"]["login"]["step"] = "spec"
json.dump(s, open(p, "w"))
PY
OUT=$(pre_tk Edit '{"file_path":"lib/a.dart"}')
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "task in_progress của feature đang ở spec mà vẫn cho sửa code: $OUT"
python3 "$TOOLS/state.py" --root "$TK" quick "sửa nhỏ" --new lib/a.dart >/dev/null 2>&1
OUT=$(pre_tk Edit '{"file_path":"lib/a.dart"}')
[ "$(echo "$OUT" | decision)" = "allow" ] || fail "có task đang làm mà vẫn chặn: $OUT"
echo "{bad" > "$TK/docs/napoleon/state.json"
OUT=$(pre_tk Edit '{"file_path":"lib/a.dart"}')
[ "$(echo "$OUT" | decision)" = "allow" ] || fail "state.json hỏng thì phải cho qua (state.py sẽ báo): $OUT"
grep -q '"kind": "untracked-edit"' "$TK/reports/guard.jsonl" 2>/dev/null || fail "chặn sửa code ngoài task mà không ghi log"

echo "test_guard_blocks_recursive_symbol_grep"
CG=$(tmp); mkdir -p "$CG/.codegraph" "$CG/lib" "$CG/test" "$CG/bin"; printf '#!/bin/sh\n' > "$CG/bin/codegraph"; chmod +x "$CG/bin/codegraph"
printf '// khay so sánh\n\nclass CompareTray {}\n' > "$CG/lib/compare_tray.dart"
printf "import 'compare_tray.dart';\n\nclass HomePage {\n  final tray = CompareTray();\n  // CompareTray dùng lại ở đây\n}\n" > "$CG/lib/home.dart"
printf 'void main() { CompareTrayX(); }\n' > "$CG/test/other_test.dart"
python3 - "$CG/.codegraph/codegraph.db" <<'EOF'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
con.execute("CREATE TABLE nodes (id TEXT, kind TEXT, name TEXT, file_path TEXT, start_line INTEGER)")
con.execute("CREATE TABLE edges (source TEXT, target TEXT, kind TEXT, line INTEGER)")
con.executemany("INSERT INTO nodes VALUES (?, ?, ?, ?, ?)",
                [("c:" + n, "class", n, f, 3) for n, f in (("CompareTray", "lib/compare_tray.dart"), ("HomePage", "lib/home.dart"),
                                                       ("ImageCompressor", "lib/img.dart"), ("MeRepository", "lib/me.dart"),
                                                       ("MarketSource", "lib/market.dart"))]
                + [("f:criterionLabel", "function", "criterionLabel", "lib/c.dart", 9),
                   ("i:1", "import", "showModalBottomSheet", "lib/home.dart", 1)])
con.execute("INSERT INTO edges VALUES ('c:HomePage', 'c:CompareTray', 'instantiates', 4)")
con.commit()
EOF
cg_pre() { printf '{"tool_name":"%s","tool_input":%s}' "$1" "$2" | CLAUDE_PROJECT_DIR="$CG" PATH="$CG/bin:$PATH" python3 "$G"; }
while IFS= read -r CMD; do
  [ -n "$CMD" ] || continue
  OUT=$(cg_pre Bash "$(json_cmd "$CMD")")
  [ "$(echo "$OUT" | decision)" = "deny" ] || fail "không chặn: $CMD → $OUT"
  echo "$OUT" | grep -q "Định nghĩa" || fail "lời chặn thiếu đáp án: $CMD"
  echo "$OUT" | grep -q "NAPOLEON_ALLOW_GREP" && fail "lời chặn còn quảng cáo lối thoát: $CMD"
done <<'CASES'
grep -rn CompareTray lib
NAPOLEON_ALLOW_GREP=1 grep -rn CompareTray lib
FOO=1 BAR=2 grep -rn CompareTray lib
grep -rn "criterionLabel" lib test
grep -rIl "ImageCompressor" .
rg MeRepository
cd app && grep -rn --include="*.dart" MarketSource lib
CASES
OUT=$(cg_pre Grep '{"pattern":"CompareTray"}')
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "không chặn tool Grep tìm symbol: $OUT"
OUT=$(cg_pre Grep '{"pattern":"CompareTray","path":"lib"}')
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "không chặn tool Grep tìm symbol trong lib: $OUT"

echo "test_guard_allows_non_symbol_grep"
while IFS= read -r CMD; do
  [ -n "$CMD" ] || continue
  OUT=$(cg_pre Bash "$(json_cmd "$CMD")")
  [ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn nhầm: $CMD → $OUT"
done <<'CASES'
grep -n "bootApp" -B3 -A15 test/app_test.dart
grep -rn "Đăng nhập thất bại" lib
grep -rn "class .*Repository" lib
grep -rn CompareTray docs
grep -rni compareTray lib
grep -rn Future lib
grep -rn showModalBottomSheet lib
grep -rn matchesGoldenFile test
flutter test | grep CompareTray
git log --oneline | grep -c FoodRepository
ARG=1 grep -n CompareTray lib/home.dart
grep -rn "CompareTray\|FoodTray" lib
CASES
OUT=$(cg_pre Grep '{"pattern":"CompareTray","path":"lib/a.dart"}')
[ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn nhầm tool Grep trong một file: $OUT"
OUT=$(cg_pre Grep '{"pattern":"TODO: sửa sau"}')
[ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn nhầm tool Grep tìm văn bản: $OUT"

reason() { python3 -c 'import json,sys; print(json.load(sys.stdin)["hookSpecificOutput"]["permissionDecisionReason"])'; }

echo "test_guard_deny_carries_the_answer"
MSG=$(cg_pre Bash "$(json_cmd 'grep -rn CompareTray lib test')" | reason)
echo "$MSG" | grep -q "class CompareTray — lib/compare_tray.dart:3" || fail "thiếu nơi định nghĩa: $MSG"
echo "$MSG" | grep -q "instantiates ← HomePage lib/home.dart:4" || fail "thiếu quan hệ trong graph: $MSG"
echo "$MSG" | grep -q "lib/home.dart: 4, 5" || fail "thiếu chỗ xuất hiện theo dòng: $MSG"
echo "$MSG" | grep -q "other_test.dart" && fail "khớp nhầm tên dài hơn (CompareTrayX): $MSG"
MSG=$(cg_pre Grep '{"pattern":"CompareTray","path":"lib"}' | reason)
echo "$MSG" | grep -q "lib/home.dart: 4, 5" || fail "tool Grep bị chặn không kèm đáp án: $MSG"

echo "test_guard_env_hatch_no_longer_opens_symbol_grep"
OUT=$(printf '{"tool_name":"Bash","tool_input":%s}' "$(json_cmd 'grep -rn CompareTray lib')" \
  | CLAUDE_PROJECT_DIR="$CG" PATH="$CG/bin:$PATH" NAPOLEON_ALLOW_GREP=1 python3 "$G")
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "biến NAPOLEON_ALLOW_GREP vẫn mở lối: $OUT"

echo "test_guard_deny_survives_minimal_schema"
OLD=$(tmp); mkdir -p "$OLD/.codegraph" "$OLD/lib"
python3 -c 'import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute("CREATE TABLE nodes (name TEXT, kind TEXT)"); c.execute("INSERT INTO nodes VALUES (?, ?)", ("CompareTray", "class")); c.commit()' "$OLD/.codegraph/codegraph.db"
OUT=$(printf '{"tool_name":"Bash","tool_input":%s}' "$(json_cmd 'grep -rn CompareTray lib')" | CLAUDE_PROJECT_DIR="$OLD" PATH="$CG/bin:$PATH" python3 "$G")
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "schema tối giản làm guard thôi chặn: $OUT"

echo "test_guard_logs_decisions_and_stats"
LOG="$CG/reports/guard.jsonl"
[ -f "$LOG" ] || fail "không ghi log: $LOG"
grep -q '"kind": "grep-symbol"' "$LOG" || fail "log thiếu lần chặn grep symbol"
grep -q '"kind": "grep-allow-prefix"' "$LOG" || fail "log thiếu lần gắn tiền tố lối thoát cũ"
grep -q '"detail": "CompareTray"' "$LOG" || fail "log thiếu tên symbol"
printf '{"tool_name":"Bash","tool_input":%s}' "$(json_cmd 'cat > lib/a.dart <<EOF')" | CLAUDE_PROJECT_DIR="$CG" python3 "$G" >/dev/null
printf '{"tool_name":"Bash","tool_input":%s}' "$(json_cmd 'cat > lib/a.dart <<EOF')" | CLAUDE_PROJECT_DIR="$CG" NAPOLEON_ALLOW_BASH_WRITES=1 python3 "$G" >/dev/null
grep -q '"kind": "bash-write"' "$LOG" || fail "log thiếu lần chặn ghi bằng Bash"
grep -q '"kind": "bash-write-allowed"' "$LOG" || fail "log thiếu lần mở lối ghi bằng Bash"
STATS=$(python3 "$G" --stats --root "$CG")
echo "$STATS" | grep -q "grep-symbol" || fail "--stats thiếu grep-symbol: $STATS"
echo "$STATS" | grep -q "CompareTray" || fail "--stats thiếu symbol hay bị grep: $STATS"
N=$(python3 "$G" --stats --json --root "$CG" | python3 -c 'import json,sys; print(json.load(sys.stdin)["kinds"]["bash-write"])')
[ "$N" = "1" ] || fail "--stats --json đếm sai bash-write: $N"
RO=$(tmp); mkdir -p "$RO/.codegraph"; cp "$CG/.codegraph/codegraph.db" "$RO/.codegraph/"; touch "$RO/reports"
OUT=$(printf '{"tool_name":"Bash","tool_input":%s}' "$(json_cmd 'grep -rn CompareTray lib')" | CLAUDE_PROJECT_DIR="$RO" PATH="$CG/bin:$PATH" python3 "$G")
[ "$(echo "$OUT" | decision)" = "deny" ] || fail "không ghi được log làm hỏng quyết định: $OUT"
[ -n "$(python3 "$G" --stats --root "$(tmp)")" ] || fail "--stats không có log phải in một dòng báo trống"

echo "test_guard_crash_lets_the_call_through_and_logs_it"
CR=$(tmp)
OUT=$(printf '{"tool_name":"Bash","tool_input":"x"}' | CLAUDE_PROJECT_DIR="$CR" python3 "$G" 2>"$CR/err"); RC=$?
[ "$RC" = "0" ] || fail "guard lỗi phải thoát 0, được $RC"
[ -z "$OUT" ] || fail "guard lỗi không được in quyết định: $OUT"
grep -q '"kind": "crash"' "$CR/reports/guard.jsonl" 2>/dev/null || fail "guard lỗi mà không ghi log crash"
grep -q "guard.py lỗi" "$CR/err" || fail "guard lỗi mà không báo ra stderr: $(cat "$CR/err")"
python3 "$G" --stats --root "$CR" | grep -q "crash" || fail "--stats không đếm crash"

echo "test_guard_symbol_grep_allowed_without_index"
OUT=$(pre Bash "$(json_cmd 'grep -rn CompareTray lib')")
[ "$(echo "$OUT" | decision)" = "allow" ] || fail "chặn khi dự án chưa có .codegraph: $OUT"

echo "test_guard_post_nudges_codegraph_only_for_symbol_search"
OUT=$(printf '{"tool_name":"Bash","tool_input":%s}' "$(json_cmd 'grep -rn CompareTray lib')" | python3 "$G" --post)
echo "$OUT" | grep -q "codegraph" || fail "không nhắc codegraph: $OUT"
OUT=$(printf '{"tool_name":"Bash","tool_input":%s}' "$(json_cmd 'flutter test | grep -c passed')" | python3 "$G" --post)
[ -z "$OUT" ] || fail "nhắc nhầm khi lọc output lệnh: $OUT"

echo "test_guard_bad_stdin_is_silent"
OUT=$(echo 'không phải json' | python3 "$G"); RC=$?
{ [ "$RC" -eq 0 ] && [ -z "$OUT" ]; } || fail "stdin hỏng phải im lặng, exit 0 (rc=$RC, out=$OUT)"

echo "test_session_start_warns_when_stack_stale"
T=$(tmp); mkdir -p "$T/.claude"; cp -R "$TOOLS" "$T/.claude/tools"
python3 "$TOOLS/state.py" --root "$T" init >/dev/null
printf 'name: a\ndependencies:\n  dio: ^5.0.0\n' > "$T/pubspec.yaml"
python3 "$TOOLS/stack.py" --root "$T" --no-probe >/dev/null
OUT=$(CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/session-start.sh")
echo "$OUT" | grep -q "stack.md cũ" && fail "báo cũ khi chưa đổi gì: $OUT"
printf 'name: a\ndependencies:\n  dio: ^5.9.0\n' > "$T/pubspec.yaml"
OUT=$(CLAUDE_PROJECT_DIR="$T" bash "$TOOLS/session-start.sh")
echo "$OUT" | grep -q "stack.md cũ" || fail "không báo stack.md cũ: $OUT"
[ "$(echo "$OUT" | wc -l | tr -d ' ')" -le 5 ] || fail "quá 5 dòng"

echo "test_settings_json_valid"
python3 - "$ROOT/.claude/settings.json" <<'EOF' || fail "settings.json không hợp lệ"
import json, sys
s = json.load(open(sys.argv[1]))
h = s["hooks"]
assert {"PreToolUse", "PostToolUse", "Stop", "SessionStart"} <= set(h), h.keys()
assert h["PostToolUse"][0]["matcher"] == "Edit|Write"
assert "check.sh" in h["PostToolUse"][0]["hooks"][0]["command"]
assert "guard.py" in h["PreToolUse"][0]["hooks"][0]["command"]
assert {"Bash", "Grep", "Write"} <= set(h["PreToolUse"][0]["matcher"].split("|"))
assert any("guard.py --post" in x["hooks"][0]["command"] for x in h["PostToolUse"])
assert "codegraph-sync.sh" in h["Stop"][0]["hooks"][0]["command"]
assert "session-start.sh" in h["SessionStart"][0]["hooks"][0]["command"]
EOF

echo "hooks: $FAIL lỗi"
[ "$FAIL" -eq 0 ]
