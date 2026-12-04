---
description: "Làm một feature: không truyền bước → chạy liền spec → plan → build → verify tới `done`; truyền bước → chỉ làm bước đó."
argument-hint: <tên> [spec|plan|build|verify|done]
---
Dùng skill `auto`. Đối số: $ARGUMENTS (tên, bước tuỳ chọn).

1. `python3 .claude/tools/state.py feature show <tên>`. Chưa có → `feature add <tên>` (tên phải `[a-z0-9-]`, không thì hỏi tên khác).
2. Có đối số thứ hai → chỉ làm bước đó rồi dừng (không được nhảy quá bước kế tiếp; lùi verify → build thì được). Không có → làm lần lượt từ bước hiện tại trong state tới `done`.
3. `mkdir -p docs/napoleon/features/<tên>`. Bước spec mà chưa có `brief.md` → tạo từ `.claude/templates/brief.md`, dán nguyên văn phần mô tả trong $ARGUMENTS hoặc hỏi người dùng đề bài.
4. Làm bước theo bảng trong skill `auto`, gọi skill superpowers tương ứng. Khi gọi brainstorming/writing-plans: nói rõ "lưu tại `docs/napoleon/features/<tên>/spec.md`" (hoặc `plan.md`), theo template napoleon. Câu hỏi nảy ra → mục "Tự quyết hay hỏi" của skill. Bước verify → dùng skill `verifying`.
5. Bước spec: route/màn mới → thêm dòng vào `.claude/instructions/routes.md`; viết xong in mục `## Tự quyết`. Bước plan: `task add … --files … --new … --reqs … --symbols …`, task làm route thêm `--routes <route>`. Bước build: `task start` trước khi sửa code (lấy mốc), đóng bằng `state.py task done <tên> <id>` (tự chạy conform + test theo diff), rồi commit ngay task đó kèm `docs/napoleon/state.json` và `docs/napoleon/implementation.md`. Bước verify: ghi kết quả bằng `state.py verify <tên> pass|fail [--issue <nhãn>]`.
6. Xong bước → `state.py feature step <tên> <bước-kế>`, rồi `state.py session note <tên> "<xong gì, tiếp gì>"`. Lệnh `feature step` chỉ cho tiến một bước và chặn khi bước hiện tại chưa có sản phẩm (spec có yêu cầu đánh số, plan qua `plancheck.py`, mọi task done, verify gần nhất pass); bị chặn thì làm phần còn thiếu, không tìm đường vòng. Bước `done` còn có cổng đọc `verify.md`; việc ADR hẹn lại → `state.py followup add`.
7. Chạy liền: lặp bước 4–6 cho tới `done`, hoặc tới một trường hợp trong mục "Khi nào dừng" của skill (câu hỏi phải hỏi, tool in `DỪNG:`, việc cần người đồng ý). Verify fail mà tool chưa in `DỪNG:` → tự về build sửa rồi verify lại.
8. Kết thúc lượt (xong hay dừng) → in 3 dòng: làm gì, còn gì, lệnh tiếp theo. Dừng giữa chừng → `state.py session note <tên> "<dừng ở đâu, chờ gì>"` trước.
