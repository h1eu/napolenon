---
description: "Sinh/cập nhật docs/napoleon/stack.md: nền tảng, SDK, thư viện và phiên bản đang dùng, đọc từ manifest + lockfile. Chạy khi thêm/nâng thư viện."
---
1. `python3 .claude/tools/stack.py` → ghi `docs/napoleon/stack.md`. Chỉ khối giữa hai dấu `napoleon:stack` được sinh lại; mục "Ghi chú" bên dưới giữ nguyên.
2. In dòng kết quả của tool. Không sửa tay số liệu trong khối sinh; muốn thêm thông tin → sửa `stack.py`.
3. Tool in dòng `trùng vai trò: <vai trò> (<gói>, <gói>)` → với mỗi dòng hỏi người dùng giữ cái nào (một câu trắc nghiệm, có lựa chọn "giữ cả hai"); quyết định ghi vào mục "Ghi chú" hoặc ADR. Không tự gỡ thư viện. Tool chỉ biết thư viện có trong bảng `ROLES` của `stack.py`; gói lạ cùng việc thì tự so và báo như trên.
4. Flutter chưa ghim phiên bản (nguồn ghi "chưa ghim bằng .fvmrc") → gợi ý một dòng: ghim bằng `.fvmrc` để cả nhóm và agent dùng cùng một SDK.
