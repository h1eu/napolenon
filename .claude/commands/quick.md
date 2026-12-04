---
description: "Việc nhỏ không cần spec/plan (sửa bug, chỉnh nhỏ): một task, vẫn qua cổng conform + test của state.py."
argument-hint: <mô tả việc>
---
Đối số: $ARGUMENTS.

1. **Có đúng là việc nhỏ không.** Thêm màn/route mới, đổi schema lưu trữ hay API, thêm thư viện, hoặc đụng quá ~3 file nguồn → dừng, nói một dòng vì sao và gợi ý `/feature <tên>`. Không chắc → hỏi một câu.
2. Tìm chỗ sửa bằng `codegraph_search`/`codegraph_impact` (không grep symbol). Rồi `python3 .claude/tools/state.py quick "<việc>" --files <file sẽ sửa> [--new <file sẽ tạo>]` → in id task, task đã start (có mốc diff).
3. **Bug → test đỏ trước.** Viết test tái hiện, chạy cho thấy nó trượt, rồi mới sửa (skill `systematic-debugging`, `test-driven-development`). Chỉnh nhỏ không phải bug → thang "Viết ít nhất mà đủ" trong `CLAUDE.md`.
4. Đóng bằng `python3 .claude/tools/state.py task done _quick <id>` (tự chạy conform + test theo diff). Trượt → sửa rồi chạy lại; tool in `DỪNG:` → dừng, hỏi người dùng. Không `--skip-tests`/`--skip-conform` khi người dùng chưa đồng ý.
5. Commit ngay việc đó kèm `docs/napoleon/implementation.md`.
6. In 2 dòng: đã sửa gì (file:dòng), test nào chứng minh. Sửa lộ ra việc lớn hơn → không làm tiếp ở đây, gợi ý `/feature`.
