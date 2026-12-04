---
description: "Đang ở đâu và thứ gì đã cũ: state.json, 20 dòng journal cuối, stack.md, index codegraph, docs/sources. Không suy luận thêm."
---
1. `python3 .claude/tools/state.py show` (có cả followup đang mở, mức vừa trước)
2. `python3 .claude/tools/implementation.py` (làm mới `docs/napoleon/implementation.md`), in đường dẫn file.
3. `tail -n 20 docs/napoleon/journal.md` (không có → bỏ qua).
4. Thứ đã cũ — chạy cả ba, mỗi thứ in đúng một dòng và chỉ khi lệch; cả ba khớp → in "không có gì cũ":
   - `python3 .claude/tools/stack.py --check` → thoát 1 thì in nguyên dòng của tool (nó đã kèm "chạy /stack").
   - `codegraph status` → index cũ hoặc chưa có thì in "index codegraph cũ → `codegraph sync`" (chưa có → `codegraph init`). Không có lệnh `codegraph` → in một dòng kèm lệnh cài.
   - `python3 .claude/tools/sources.py diff --max-diff-lines 0` → có file mới/đổi/xoá thì in "docs/sources đổi <N> file → `/sync-docs`", N lấy từ output tool. Chưa có `.claude/instructions/project.md` → bỏ qua dòng này.
5. In nguyên output, thêm đúng một dòng gợi ý lệnh tiếp theo (`/feature <tên>` của feature đang dở, việc `/quick` đang dở, hoặc `/start-build` nếu chưa có state).
