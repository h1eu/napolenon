---
description: "Việc nhỏ không cần spec/plan (sửa bug, chỉnh nhỏ): một task, vẫn qua cổng conform + test của state.py."
argument-hint: <mô tả việc>
---
Đối số: $ARGUMENTS.

1. **Có đúng là việc nhỏ không.** Thêm màn/route mới, đổi schema lưu trữ hay API, thêm thư viện → dừng ngay, chưa cần đọc code: nói vì sao, gợi ý `/feature <tên-kebab-case> <nguyên văn mô tả của người dùng>`, không tự chạy `/feature`. Còn lại → đi tiếp; tới bước 2 mà thấy phải đụng quá ~3 file nguồn (không tính file test) thì cũng dừng như trên. Không chắc → hỏi một câu.
2. Tìm chỗ sửa: `codegraph_search`, `codegraph_impact` (không có tool MCP → Bash `codegraph query <tên>` với tên class/hàm đoán từ mô tả, viết như trong code, rồi `codegraph impact <symbol>`; codegraph cũ chưa có lệnh `impact` → đọc file mà kết quả chỉ ra; không grep symbol). Truy vấn nào cũng rỗng → `codegraph status`, `Files: 0` thì `codegraph index` rồi hỏi lại. Rồi:
   `python3 .claude/tools/state.py quick "<việc>" --files <file sẽ sửa, kể cả file test, ngăn bằng dấu phẩy> [--new <file sẽ tạo>]`
   → in đúng một số là id task; task đã start và có mốc diff. Tool từ chối vì còn việc nhỏ dở, hay vì có feature đang ở bước verify → làm theo dòng `→` nó in, không tạo việc thứ hai.
3. **Bug → test đỏ trước.** Thêm ca tái hiện vào file test sẵn có của chỗ đó (chưa có thì tạo, khai ở `--new`), chạy bằng lệnh `test_one`/`test` trong `.claude/instructions/toolchain.json` cho thấy nó trượt, rồi mới sửa. Có skill `systematic-debugging`, `test-driven-development` thì dùng. Chỉnh nhỏ không phải bug → thang "Viết ít nhất mà đủ" trong `CLAUDE.md`.
4. Đóng bằng `python3 .claude/tools/state.py task done _quick <id>` (tự chạy conform + test theo diff). Trượt → sửa rồi chạy lại; tool in `DỪNG:` → dừng, hỏi người dùng. Không `--skip-tests`/`--skip-conform` khi người dùng chưa đồng ý.
5. Commit ngay việc đó: file đã sửa, `docs/napoleon/state.json`, `docs/napoleon/implementation.md`. Thông điệp theo kiểu của `git log` trong dự án. Cột Commit của việc này trong `implementation.md` ghi "commit kế tiếp" là đúng (file sinh trước commit, sha hiện ở lần sinh sau); không sinh lại, không commit thêm.
6. In 2 dòng: đã sửa gì (file:dòng), test nào chứng minh; rồi dòng "phần chưa làm" theo `CLAUDE.md`. Sửa lộ ra việc lớn hơn → không làm tiếp ở đây, gợi ý `/feature`.
