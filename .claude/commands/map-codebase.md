---
description: "Map dự án có sẵn: check codegraph → full scan → dependency audit → docs/napoleon/codebase-report.md + stack.md"
---
Dùng skill `using-codegraph`.

1. `codegraph status`. Chưa có index hoặc `Files: 0` → `codegraph init -i` (`init` trần chỉ tạo DB rỗng; đã init rồi thì `codegraph index`). Cũ → `codegraph sync`. Không có codegraph → báo một dòng kèm lệnh cài, tiếp tục với `--source scan`.
2. Liệt kê thư mục gốc chứa code (bỏ `build/`, `.dart_tool/`, `node_modules/`). Với mỗi thư mục: `codegraph_files` lấy file và symbol, rồi `codegraph_explore` theo tên symbol chính (explore nhận câu hỏi hoặc tên symbol, không nhận đường dẫn thư mục; không có tool MCP → `codegraph files`, `codegraph explore <tên>`) → ghi 2–4 dòng: vai trò, entry point, pattern đang dùng.
3. `python3 .claude/tools/audit.py` (markdown) và `python3 .claude/tools/audit.py --json`.
4. Ghi `docs/napoleon/codebase-report.md`:
   - Dán nguyên output markdown của audit.py (nó tự có dòng `source:` và heading `## Số liệu`, không thêm heading lần nữa). Không sửa, không thêm số.
   - `## Cấu trúc` — kết quả bước 2.
   - `## Nhận xét` — ≤ 10 dòng: pattern nhất quán hay lẫn lộn, cycles đáng ngại, module phình, chỗ không ai gọi.
   - `## Câu hỏi cho bạn` — 3–5 câu, chỗ agent không chắc (vd: "lib/legacy/ còn dùng không?").
5. `python3 .claude/tools/stack.py` → `docs/napoleon/stack.md` (tech stack + phiên bản thư viện). Thêm một dòng vào report: "Tech stack: xem `docs/napoleon/stack.md`".
6. In đường dẫn report. Chưa có `.claude/instructions/project.md` → thêm câu: "Dự án chưa có `.claude/instructions/` → chạy `/start-build`, mình sẽ đọc report này thay vì hỏi từ đầu."
