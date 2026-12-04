---
description: "Đang ở đâu và thứ gì đã cũ: state.json, implementation.md, 20 dòng journal cuối, stack.md, index codegraph, docs/sources. Không suy luận thêm."
---
Lệnh này chỉ báo trạng thái: không sửa gì, không thêm dòng "phần chưa làm".

1. `python3 .claude/tools/state.py show` → in nguyên output (feature, task, followup đang mở, ghi chú phiên trước).
2. `python3 .claude/tools/implementation.py` (làm mới `docs/napoleon/implementation.md`) → in nguyên dòng của tool.
3. `tail -n 20 docs/napoleon/journal.md` → in nguyên output; chưa có file → bỏ qua, không in gì.
4. Dưới tiêu đề "Thứ đã cũ:", chạy cả ba, mỗi thứ đúng một dòng và chỉ khi lệch (không dán output của ba lệnh này); cả ba khớp → một dòng "không có gì cũ":
   - `python3 .claude/tools/stack.py --check` → thoát 1 thì in nguyên dòng của tool (nó đã kèm "chạy /stack").
   - `codegraph status` (luôn thoát 0, phải đọc chữ):
     - báo chưa khởi tạo, hoặc `Files: 0` → "chưa có index codegraph → `codegraph init -i`";
     - có mục `Pending Changes` → "index codegraph cũ → `codegraph sync`";
     - không có lệnh `codegraph` → "chưa cài codegraph → chạy lại `install.sh` của napoleon, nó in lệnh cài".
   - `python3 .claude/tools/sources.py diff --max-diff-lines 0` (luôn thoát 0) → đọc dòng `== docs/sources: N file · mới A · đổi B · xoá C`; A + B + C > 0 thì in "docs/sources đổi <A+B+C> file → `/sync-docs`". Chưa có `.claude/instructions/project.md` → bỏ qua dòng này.
5. Thêm đúng một dòng gợi ý lệnh tiếp theo, lấy nhánh đầu tiên khớp:
   - chưa có `docs/napoleon/state.json` → `/start-build`;
   - output bước 1 có dòng `việc nhỏ (/quick)` kèm task `in_progress` → đóng nó: `state.py task done _quick <id>`;
   - có feature chưa `done` → `/feature <tên>` của feature cập nhật gần nhất;
   - không có gì dở → `/feature <tên>` cho feature kế trong `docs/napoleon/features.md`; chưa có file đó hoặc đã hết feature → in `/feature <tên>` để nguyên chỗ trống.
