#!/usr/bin/env bash
# Cài napoleon vào một dự án: install.sh <đường-dẫn-dự-án> [--update]   (thứ tự tuỳ ý)
#  - Không ghi đè file đã có (in "bỏ qua: ...").
#  - --update: ghi đè file thuộc bộ napoleon (commands, skills lõi, agents lõi, tools, templates, CLAUDE.md),
#    và gỡ skill lõi đã đổi tên (danh sách RETIRED). Không --update thì chỉ nhắc.
#    File bị đè hay bị gỡ mà khác bộ (dự án đã sửa riêng) được lưu trước vào .claude/.napoleon-backup/<giờ>/.
#  - Không bao giờ đè: .claude/settings.json, .mcp.json (in hướng dẫn gộp), .claude/instructions/, .claude/rules/, docs/napoleon/.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
TARGET=""; UPDATE=0
for arg in "$@"; do
  case "$arg" in
    --update) UPDATE=1 ;;
    --*) echo "cờ không biết: $arg" >&2; exit 1 ;;
    *) TARGET="$arg" ;;
  esac
done
[ -n "$TARGET" ] || { echo "cách dùng: install.sh <đường-dẫn-dự-án> [--update]" >&2; exit 1; }
mkdir -p "$TARGET"
TARGET="$(cd "$TARGET" && pwd)"

copied=0; skipped=0; backed=0
BACKUP="$TARGET/.claude/.napoleon-backup/$(date +%Y%m%d-%H%M%S)"
# checksum từng file lúc cài: --update nhờ nó phân biệt "dự án sửa riêng" với "chỉ là bản cũ của bộ"
MANIFEST="$TARGET/.claude/.napoleon-manifest"; NEWMAN="$(mktemp)"
sum_of() { cksum < "$1" | awk '{print $1 "-" $2}'; }
recorded() { [ -f "$MANIFEST" ] && awk -F'\t' -v r="$1" '$2 == r {print $1}' "$MANIFEST" || true; }
backup() {   # $1 = file tương đối trong dự án, $2 = lời báo. Đuôi .bak: CLAUDE.md/SKILL.md cũ không bị nạp lại
  mkdir -p "$(dirname "$BACKUP/$1")"; cp "$TARGET/$1" "$BACKUP/$1.bak"; backed=$((backed+1))
  echo "$2: $1 → ${BACKUP#"$TARGET/"}/$1.bak"
}

# 1. Copy .claude/ (trừ instructions/, rules/ chỉ copy .gitkeep; settings.json xử lý riêng)
while IFS= read -r -d '' f; do
  rel="${f#"$SRC/"}"
  case "$rel" in
    .claude/instructions/*|.claude/rules/*) [ "$(basename "$f")" = ".gitkeep" ] || continue ;;
    .claude/settings.json) continue ;;
  esac
  dst="$TARGET/$rel"
  if [ -e "$dst" ] && [ "$UPDATE" -eq 0 ]; then
    echo "bỏ qua: $rel"; skipped=$((skipped+1)); continue
  fi
  if [ -e "$dst" ] && ! cmp -s "$f" "$dst"; then
    old="$(recorded "$rel")"
    if [ -z "$old" ]; then
      backup "$rel" "khác bộ mới (cài trước khi có manifest, có thể là sửa riêng), đã lưu bản cũ"
    elif [ "$old" != "$(sum_of "$dst")" ]; then
      backup "$rel" "dự án sửa riêng, đã lưu bản cũ"
    fi
  fi
  mkdir -p "$(dirname "$dst")"
  cp "$f" "$dst"; copied=$((copied+1))
  printf '%s\t%s\n' "$(sum_of "$dst")" "$rel" >> "$NEWMAN"
done < <(find "$SRC/.claude" -type f -not -path "*/__pycache__/*" -not -path "*/.napoleon-backup/*" \
  -not -name ".napoleon-manifest" -not -name "*.pyc" -not -name ".DS_Store" -print0)
# file không chép lần này (đã có, không --update) giữ dòng cũ
[ -f "$MANIFEST" ] && awk -F'\t' 'NR == FNR {seen[$2] = 1; next} !($2 in seen)' "$NEWMAN" "$MANIFEST" >> "$NEWMAN"
mv "$NEWMAN" "$MANIFEST"

# 1b. Skill lõi đã đổi tên: bản cũ nằm cạnh bản mới thì Claude Code nạp cả hai và hai bên nói khác nhau
RETIRED=(".claude/skills/feature-loop")
for rel in "${RETIRED[@]}"; do
  [ -e "$TARGET/$rel" ] || continue
  if [ "$UPDATE" -eq 1 ]; then
    while IFS= read -r -d '' old; do
      backup "${old#"$TARGET/"}" "skill cũ sắp gỡ, đã lưu bản cũ"
    done < <(find "$TARGET/$rel" -type f -print0)
    rm -rf "${TARGET:?}/$rel"; echo "đã gỡ: $rel (đã đổi tên)"
  else
    echo "còn bản cũ: $rel — chạy lại với --update để gỡ"
  fi
done

# 2. settings.json: không bao giờ đè
if [ -e "$TARGET/.claude/settings.json" ]; then
  echo "bỏ qua: .claude/settings.json đã có. Hãy gộp khoá 'hooks' từ $SRC/.claude/settings.json vào file của bạn."
else
  cp "$SRC/.claude/settings.json" "$TARGET/.claude/settings.json"; copied=$((copied+1))
fi

# 3. .mcp.json: không bao giờ đè
if [ -e "$TARGET/.mcp.json" ]; then
  echo "bỏ qua: .mcp.json đã có. Hãy gộp hai khoá 'codegraph' và 'context7' từ $SRC/.mcp.json vào mcpServers."
else
  cp "$SRC/.mcp.json" "$TARGET/.mcp.json"; copied=$((copied+1))
fi

# 3b. codegraph.json: tool của harness trong .claude/ không phải code dự án, vào index thì làm nhiễu kết quả tìm symbol
CGJ="$TARGET/codegraph.json"
if [ ! -e "$CGJ" ]; then
  printf '{\n  "exclude": [".claude/"]\n}\n' > "$CGJ"; copied=$((copied+1))
elif ! grep -q '"\.claude/"' "$CGJ"; then
  echo "bỏ qua: codegraph.json đã có. Hãy thêm \".claude/\" vào khoá 'exclude' rồi chạy 'codegraph index'."
fi

# 4. docs/sources/ — tài liệu người dùng đưa; chỉ tạo thư mục, không đụng file có sẵn
for d in prd api design; do
  mkdir -p "$TARGET/docs/sources/$d"
  [ -e "$TARGET/docs/sources/$d/.gitkeep" ] || touch "$TARGET/docs/sources/$d/.gitkeep"
done

# 5. .gitignore
GI="$TARGET/.gitignore"; touch "$GI"
for line in ".codegraph/" "reports/" ".claude/.napoleon-backup/"; do
  grep -qxF "$line" "$GI" || echo "$line" >> "$GI"
done

# 6. Kiểm tra công cụ
command -v python3 >/dev/null 2>&1 || echo "thiếu python3: cài qua https://www.python.org/downloads/ hoặc 'brew install python'"
command -v codegraph >/dev/null 2>&1 || echo "thiếu codegraph: curl -fsSL https://raw.githubusercontent.com/colbymchenry/codegraph/main/install.sh | sh  (rồi chạy 'codegraph install')"

echo "napoleon: đã copy $copied file, bỏ qua $skipped vào $TARGET"
[ "$backed" -eq 0 ] || echo "napoleon: $backed file đã lưu bản cũ ở ${BACKUP#"$TARGET/"}/ (đuôi .bak) — chỉ gộp lại phần dự án tự thêm, đừng chép đè cả file lên bản mới"
echo "tiếp theo: mở Claude Code trong dự án → /map-codebase (dự án có sẵn) hoặc /start-build (dự án mới)"
