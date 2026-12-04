# Vòng feature tự chạy (auto) — thiết kế

Ngày: 2026-12-05 · Trạng thái: duyệt trong phiên (auto là mặc định, không dừng duyệt spec)

## Mục đích
`/feature <tên>` chạy liền từ bước hiện tại tới `done`. Người dùng chỉ bị hỏi khi câu trả lời của họ đổi kết quả. Cổng bằng code giữ nguyên và thêm hai cổng thay cho việc người đọc plan.

Nguồn tham khảo: `--auto`, `--chain` và phân loại câu hỏi của `/gsd-autonomous` trong gsd-core (nhánh `next`, `docs/COMMANDS.md`, `docs/explanation/autonomous-decision-classification.md`).

## Yêu cầu
1. `/feature <tên>` không kèm bước → làm lần lượt mọi bước còn lại tới `done` trong một lượt. `/feature <tên> <bước>` → chỉ làm bước đó rồi dừng.
2. `state.py feature step` vẫn chỉ tiến một bước mỗi lần gọi; auto gọi nó nhiều lần. Không có đường nhảy cóc.
3. Mỗi câu hỏi nảy ra được xếp vào một trong ba loại:
   - kỹ thuật, đảo ngược được (bố cục file, đặt tên, dạng dữ liệu nội bộ, cách xử lý lỗi, cách test) → tự quyết, ghi một dòng vào mục `## Tự quyết` của `spec.md`: câu hỏi → chọn gì · vì sao rẻ để đảo;
   - kỹ thuật, khó đảo ngược (schema lưu trữ, route hoặc API công khai, auth, thư viện mới, lệch `architecture.md` hay design) → hỏi, kèm một khuyến nghị;
   - sản phẩm/UX → hỏi, 2–3 phương án có đánh đổi, không khuyến nghị.
   Không chắc loại nào → hỏi.
4. Không có bước xác nhận sau spec. Mục `## Tự quyết` được in ra màn hình khi viết xong spec, rồi chạy tiếp.
5. Auto dừng và hỏi người dùng đúng trong các trường hợp:
   - câu hỏi loại hai hoặc ba ở yêu cầu 3;
   - một task trượt cổng `task done` 3 lần liên tiếp với cùng loại lỗi → `task block`, dừng;
   - verify fail 3 lần liên tiếp → dừng;
   - mọi việc vốn cần người đồng ý: `--skip-tests`, `--skip-conform`, `task drop`, hẹn lại lỗi, sửa test để xanh, thêm thư viện.
6. Verify fail lần 1 và 2 → tự về build, sửa, verify lại.
7. Cổng sang `build` chạy `plancheck.py`; trượt thì không sang được. Tool kiểm:
   - mọi task chưa bỏ có `--files`;
   - file trong `--files` phải tồn tại, trừ file khai ở `--new`; file khai `--new` mà đã tồn tại là lỗi;
   - mọi số yêu cầu trong `spec.md` (mục "Yêu cầu" và "Kịch bản lần hai") có ít nhất một task nhận qua `--reqs`; số trong `--reqs` không có trong spec là lỗi;
   - symbol khai ở `--symbols` phải có trong index codegraph; không có index thì bỏ qua phần này và in một dòng.
8. `state.py task set <feature> <id>` sửa `--files`, `--new`, `--reqs`, `--symbols` của task đã có, để sửa plan mà không phải bỏ task.
9. Ở mỗi ranh giới bước, auto ghi `state.py session note` để phiên mới hoặc sau compact nối tiếp đúng chỗ.
10. Skill `feature-loop` đổi tên thành `auto`. `install.sh --update` gỡ thư mục `.claude/skills/feature-loop` cũ ở dự án đích.

## Không làm trong đợt này
- Executor chạy subagent với context riêng, chạy song song theo wave.
- Lệnh `/quick`, kiểm sức khoẻ trong `/where`, `/start-build` tự dẫn, việc trong `stack.py` và `guard.py` (plan riêng).
- Chạy nhiều feature liên tiếp.

## Tương thích
- `state.json` cũ đọc được: task thiếu `new`, `reqs`, `symbols`, `gate_fail` nhận giá trị rỗng.
- Feature đã ở `build` trở đi không bị cổng mới chạm tới. Feature đang ở `plan` phải bổ sung `--reqs` bằng `task set` trước khi sang `build`.
