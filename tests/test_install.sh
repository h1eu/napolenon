#!/usr/bin/env bash
# Test install.sh — bash thuần, không dependency.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
INSTALL="$ROOT/install.sh"
FAIL=0
PASS=0

ok()   { PASS=$((PASS+1)); }
fail() { FAIL=$((FAIL+1)); echo "  FAIL: $1"; }
assert_file()     { [ -f "$1" ] || fail "thiếu file $1"; }
assert_contains() { grep -q -- "$2" "$1" 2>/dev/null || fail "$1 không chứa '$2'"; }
assert_eq()       { [ "$1" = "$2" ] || fail "mong '$2' nhận '$1'"; }
tmp() { mktemp -d 2>/dev/null || mktemp -d -t nap; }

echo "test_fresh_install"
T=$(tmp)
bash "$INSTALL" "$T" >/dev/null
assert_file "$T/.claude/CLAUDE.md"
assert_file "$T/.mcp.json"
assert_contains "$T/.gitignore" ".codegraph/"
assert_contains "$T/.gitignore" "reports/"
for d in prd api design; do [ -f "$T/docs/sources/$d/.gitkeep" ] || fail "thiếu docs/sources/$d/.gitkeep"; done
ok

echo "test_sources_existing_files_untouched"
T=$(tmp); mkdir -p "$T/docs/sources/prd"; echo PRD > "$T/docs/sources/prd/a.md"
bash "$INSTALL" "$T" >/dev/null
assert_eq "$(cat "$T/docs/sources/prd/a.md")" "PRD"
assert_file "$T/docs/sources/api/.gitkeep"
ok

echo "test_no_overwrite"
T=$(tmp); mkdir -p "$T/.claude"; echo USER > "$T/.claude/CLAUDE.md"
OUT=$(bash "$INSTALL" "$T")
assert_eq "$(cat "$T/.claude/CLAUDE.md")" "USER"
echo "$OUT" | grep -q "bỏ qua.*CLAUDE.md" || fail "stdout không báo bỏ qua CLAUDE.md"
ok

echo "test_update_overwrites_bundle_keeps_user_files"
T=$(tmp); mkdir -p "$T/.claude/rules"
echo B > "$T/.claude/rules/b.md"
echo USER > "$T/.claude/CLAUDE.md"
bash "$INSTALL" "$T" --update >/dev/null
[ "$(cat "$T/.claude/CLAUDE.md")" != "USER" ] || fail "--update không đè CLAUDE.md"
assert_eq "$(cat "$T/.claude/rules/b.md")" "B"
ok

echo "test_update_keeps_settings_json"
T=$(tmp); mkdir -p "$T/.claude"
echo '{"permissions":{"allow":["Bash(ls)"]}}' > "$T/.claude/settings.json"
OUT=$(bash "$INSTALL" "$T" --update)
assert_eq "$(cat "$T/.claude/settings.json")" '{"permissions":{"allow":["Bash(ls)"]}}'
echo "$OUT" | grep -q "hooks" || fail "không hướng dẫn gộp hooks"
ok

echo "test_fresh_install_existing_settings_hint"
T=$(tmp); mkdir -p "$T/.claude"; echo '{}' > "$T/.claude/settings.json"
OUT=$(bash "$INSTALL" "$T")
assert_eq "$(cat "$T/.claude/settings.json")" '{}'
echo "$OUT" | grep -q "hooks" || fail "không hướng dẫn gộp hooks"
ok

echo "test_flag_first_order"
T=$(tmp)
bash "$INSTALL" --update "$T" >/dev/null 2>&1; RC=$?
assert_eq "$RC" "0"
assert_file "$T/.claude/CLAUDE.md"
ok

echo "test_existing_mcp_json_kept"
T=$(tmp); echo '{"x":1}' > "$T/.mcp.json"
OUT=$(bash "$INSTALL" "$T")
assert_eq "$(cat "$T/.mcp.json")" '{"x":1}'
echo "$OUT" | grep -q "context7" || fail "không hướng dẫn gộp context7"
echo "$OUT" | grep -q "codegraph" || fail "không hướng dẫn gộp codegraph"
ok

echo "test_missing_codegraph_warns"
T=$(tmp)
OUT=$(PATH=/usr/bin:/bin bash "$INSTALL" "$T"); RC=$?
assert_eq "$RC" "0"
echo "$OUT" | grep -q "install.sh | sh" || fail "không gợi ý lệnh cài codegraph"
ok

echo "test_update_backs_up_bundle_files_changed_in_the_project"
T=$(tmp); bash "$INSTALL" "$T" >/dev/null
echo "# sửa riêng của dự án" >> "$T/.claude/tools/state.py"
OUT=$(bash "$INSTALL" "$T" --update)
cmp -s "$T/.claude/tools/state.py" "$ROOT/.claude/tools/state.py" || fail "--update không đè state.py"
BK=$(find "$T/.claude/.napoleon-backup" -type f 2>/dev/null)
[ "$(echo "$BK" | grep -c .)" = "1" ] || fail "phải lưu đúng một file khác bộ, được: $BK"
# đuôi .bak: bản cũ của CLAUDE.md hay SKILL.md mà giữ tên thật thì Claude Code có thể nạp lại nó
echo "$BK" | grep -q "tools/state.py.bak$" && grep -q "sửa riêng của dự án" "$BK" || fail "bản cũ không được lưu: $BK"
echo "$OUT" | grep -q "sửa riêng.*state.py" || fail "không báo file dự án sửa riêng đã được lưu: $OUT"
grep -qxF ".claude/.napoleon-backup/" "$T/.gitignore" || fail ".gitignore thiếu .claude/.napoleon-backup/"
OUT=$(bash "$INSTALL" "$T" --update)
echo "$OUT" | grep -q "sửa riêng" && fail "file giống bộ mà vẫn báo lưu: $OUT"
ok

echo "test_update_does_not_flag_files_only_the_bundle_changed"
S=$(tmp); cp -R "$ROOT/install.sh" "$ROOT/.claude" "$ROOT/.mcp.json" "$S/"
T=$(tmp); bash "$S/install.sh" "$T" >/dev/null
echo "# bộ nâng bản" >> "$S/.claude/tools/state.py"                  # napoleon đổi, dự án không đụng
OUT=$(bash "$S/install.sh" "$T" --update)
echo "$OUT" | grep -q "sửa riêng" && fail "bản cũ của bộ bị báo là dự án sửa riêng: $OUT"
[ -d "$T/.claude/.napoleon-backup" ] && fail "không có gì của dự án mà vẫn tạo backup"
cmp -s "$S/.claude/tools/state.py" "$T/.claude/tools/state.py" || fail "--update không đưa bản mới vào"
echo "# dự án sửa" >> "$T/.claude/tools/guard.py"
echo "# bộ nâng lần nữa" >> "$S/.claude/tools/guard.py"
OUT=$(bash "$S/install.sh" "$T" --update)
echo "$OUT" | grep -q "sửa riêng.*guard.py" || fail "dự án sửa guard.py mà không được lưu: $OUT"
echo "$OUT" | grep -q "state.py" && fail "state.py không ai sửa mà vẫn bị nhắc: $OUT"
ok

echo "test_update_removes_retired_skill"
T=$(tmp); mkdir -p "$T/.claude/skills/feature-loop"; echo OLD > "$T/.claude/skills/feature-loop/SKILL.md"
OUT=$(bash "$INSTALL" "$T" --update)
[ ! -e "$T/.claude/skills/feature-loop" ] || fail "--update không gỡ skill feature-loop cũ"
find "$T/.claude/.napoleon-backup" -name "SKILL.md.bak" -exec grep -qx OLD {} \; -print 2>/dev/null | grep -q . \
  || fail "gỡ skill cũ mà không lưu bản cũ (đuôi .bak)"
[ -f "$T/.claude/skills/auto/SKILL.md" ] || fail "thiếu skill auto sau khi cài"
echo "$OUT" | grep -q "đã gỡ: .claude/skills/feature-loop" || fail "không báo đã gỡ skill cũ"
ok

echo "test_plain_install_keeps_retired_skill_and_warns"
T=$(tmp); mkdir -p "$T/.claude/skills/feature-loop"; echo OLD > "$T/.claude/skills/feature-loop/SKILL.md"
OUT=$(bash "$INSTALL" "$T")
assert_eq "$(cat "$T/.claude/skills/feature-loop/SKILL.md")" "OLD"
echo "$OUT" | grep -q "còn bản cũ: .claude/skills/feature-loop" || fail "không nhắc còn skill cũ"
ok

echo "test_fresh_install_says_nothing_about_retired_skill"
T=$(tmp)
OUT=$(bash "$INSTALL" "$T")
echo "$OUT" | grep -q "feature-loop" && fail "cài mới mà nhắc tới skill cũ"
ok

echo "test_codegraph_json_keeps_harness_out_of_the_index"
T=$(tmp)
bash "$INSTALL" "$T" >/dev/null
python3 -c 'import json,sys; assert ".claude/" in json.load(open(sys.argv[1]))["exclude"]' "$T/codegraph.json" 2>/dev/null \
  || fail "codegraph.json thiếu exclude .claude/"
bash "$INSTALL" "$T" --update >/dev/null
assert_eq "$(grep -c '"exclude"' "$T/codegraph.json")" "1"
ok

echo "test_existing_codegraph_json_kept"
T=$(tmp); echo '{"exclude":["static/"]}' > "$T/codegraph.json"
OUT=$(bash "$INSTALL" "$T")
assert_eq "$(cat "$T/codegraph.json")" '{"exclude":["static/"]}'
echo "$OUT" | grep -q '\.claude/' || fail "không hướng dẫn thêm .claude/ vào exclude"
T=$(tmp); echo '{"exclude":[".claude/"]}' > "$T/codegraph.json"
bash "$INSTALL" "$T" | grep -q "codegraph.json" && fail "đã có exclude .claude/ mà vẫn nhắc"
ok

echo "install: $PASS nhóm, $FAIL lỗi"
[ "$FAIL" -eq 0 ]
