---
name: auto
description: "Vòng feature tự chạy spec → plan → build → verify → done: khi nào tự quyết, khi nào dừng hỏi, cổng state.py ở mỗi bước. Dùng trong /feature, hoặc khi tiếp tục một feature dở ở phiên mới."
---

# Vòng feature tự chạy

Không truyền bước → chạy liền từ bước hiện tại tới `done`. Truyền bước → chỉ làm bước đó.
Trạng thái thật nằm ở `state.py`. Đọc trước, ghi sau mỗi bước. Không nhảy bước.

```bash
python3 .claude/tools/state.py feature show <tên>     # đang ở bước nào
python3 .claude/tools/state.py feature step <tên> <bước>
```

## Bước

| Bước | Vào khi | Làm | Skill superpowers | Ra khi |
|---|---|---|---|---|
| **spec** | feature mới (`feature add`) | Đọc `features/<tên>/brief.md` (chưa có → tạo từ template, dán nguyên văn lời người dùng), `docs/sources/{prd,api,design}/` liên quan, `instructions/project.md`. Câu hỏi nảy ra → mục "Tự quyết hay hỏi". Viết spec từ template napoleon. Route/màn mới → thêm dòng vào `.claude/instructions/routes.md`. | `brainstorming` — đường **bounded**. **Spec lưu tại `docs/napoleon/features/<tên>/spec.md`**, không dùng đường mặc định `docs/superpowers/specs/`. | spec có mục "Yêu cầu" đánh số và mục "Kịch bản lần hai" và "Ngân sách hiệu năng" đã điền (hoặc ghi "không áp dụng"), phủ hết ý trong brief; mục `## Tự quyết` đã in ra màn hình |
| **plan** | spec xong | `codegraph status` → sync nếu cũ. Mỗi task: file sẽ đụng (`codegraph_impact` cho symbol sửa), test chứng minh. `state.py task add` cho từng task kèm `--files`, `--new <file sẽ tạo>`, `--reqs <số yêu cầu task nhận>`, `--symbols <symbol đã có sẽ sửa>`; task làm route thêm `--routes <route>`. | `writing-plans`. **Plan lưu tại `docs/napoleon/features/<tên>/plan.md`**, không dùng `docs/superpowers/plans/`. | mọi task có trong `state.json`; `python3 .claude/tools/plancheck.py <tên>` đạt |
| **build** | plan xong | Bước 0 một lần: đọc `architecture.md#Nguồn sự thật dùng chung` + `codegraph_explore` `core/`. Rồi từng task: `task start` → `codegraph_search` tên gần giống trước khi tạo mới → thang "Viết ít nhất mà đủ" trong `CLAUDE.md` (không thêm gì ngoài spec; muốn bỏ một yêu cầu → hỏi) → TDD → `task done` (tự chạy cổng) → commit. API thư viện mới → context7 trước. Kẹt → `task block` kèm lý do. | `test-driven-development`, `systematic-debugging` khi lỗi | mọi task `done` |
| **verify** | build xong | Theo skill `verifying`: máy (toàn bộ test, không theo diff) → verifier + bug-hunter song song → người. `state.py verify <tên> pass\|fail --issue <nhãn>`. Ghi `verify.md`. | `verification-before-completion` | mọi mục Máy và Verifier `[x]`; mục Người đã liệt kê |
| **done** | verify đạt | `codegraph sync`. `feature step <tên> done` (cổng kiểm `verify.md`). Việc ADR hẹn lại → `followup add`. `session note`. Commit. Gợi ý `/report` và phiên mới cho feature kế. | `finishing-a-development-branch` nếu có branch | — |

## Tự quyết hay hỏi
Xếp mỗi câu hỏi vào một loại trước khi trả lời:
- **Kỹ thuật, đảo ngược được** (bố cục file, đặt tên, dạng dữ liệu nội bộ, cách xử lý lỗi, cách test) → tự quyết. Ghi một dòng vào mục `## Tự quyết` của `spec.md`: `- <câu hỏi> → <chọn> · đảo lại: <vì sao rẻ>`.
- **Kỹ thuật, khó đảo ngược** (schema lưu trữ, route hoặc API công khai, auth, thư viện mới, lệch `architecture.md` hay design) → hỏi, kèm một khuyến nghị.
- **Sản phẩm/UX** → hỏi, 2–3 phương án có đánh đổi, không khuyến nghị.
- Không chắc loại nào → hỏi.

Viết xong spec thì in nguyên mục `## Tự quyết` ra màn hình rồi làm tiếp, không chờ duyệt. Điều đã tự quyết mà tới bước plan lộ ra là khó đảo ngược → hỏi trước khi làm.

## Khi nào dừng
Vòng chỉ dừng giữa chừng trong bốn trường hợp:
- Câu hỏi khó đảo ngược hoặc sản phẩm/UX (mục trên).
- `state.py task done` in `DỪNG:` (trượt cổng 3 lần liên tiếp cùng loại lỗi) → `task block` kèm lý do, dừng.
- `state.py verify … fail` in `DỪNG:` (fail 3 lần liên tiếp) → dừng. Chưa in `DỪNG:` → tự về build, sửa, verify lại.
- Việc cần người đồng ý: `--skip-tests`, `--skip-conform`, `task drop`, hẹn lại lỗi, sửa test để xanh, thêm thư viện.

Không tự đếm số lần; làm theo dòng `DỪNG:` của tool. Dừng thì nói rõ đang ở bước nào, vì sao, cần người dùng quyết gì.

## Chuyển bước: cổng chạy bằng code
`state.py feature step` chỉ cho tiến một bước mỗi lần gọi và in ra còn thiếu gì; vòng auto gọi nó sau mỗi bước:
- → plan: `spec.md` có yêu cầu đánh số dưới `## Yêu cầu`, không còn dòng giữ chỗ (`<…>`, `Khi <…> thì <…>`, `TODO`, `...`).
- → build: có `plan.md`, ít nhất một task, và `plancheck.py` đạt: task nào cũng có `--files`; file phải có thật trừ file khai `--new` (chỉ xét task chưa bắt đầu); mọi số yêu cầu (mục "Yêu cầu" và dòng đánh số ở "Kịch bản lần hai") có task nhận qua `--reqs`; symbol ở `--symbols` có trong index. Trượt → sửa bằng `state.py task set <tên> <id> --files/--new/--reqs/--symbols`, hoặc sửa spec.
- → verify: mọi task `done`, và mọi yêu cầu trong spec còn task (chưa bỏ) nhận qua `--reqs`. Task không còn cần → hỏi người dùng, được đồng ý thì `state.py task drop <tên> <id> "<ai quyết, vì sao>"`; không tự bỏ, không dùng `task done --skip-*` thay cho bỏ. Task duy nhất nhận một yêu cầu thì drop bị từ chối: bỏ cả yêu cầu cần người dùng đồng ý và sửa spec. Mỗi lần drop ghi một dòng vào `journal.md`. Task đã bỏ `task start` lại được.
- → done: mọi task `done`, lần `state.py verify` gần nhất là `pass`, `verify.md` hết ô trống ngoài mục Người. Kết quả `pass` ghi trước khi lùi về build không tính: quay lại verify thì verify lại. Đã ghi `fail` thì không ghi `pass` được trong cùng lượt: về build sửa trước. Có git thì `pass` còn bị từ chối khi code đổi từ lúc vào verify, hoặc khi lần trước là `fail` mà code chưa đổi gì từ đó; fail ghi nhầm → hỏi người dùng rồi `verify <tên> pass --override "<ai xác nhận, vì sao>"` (ghi vào journal).
- Spec bị bỏ, đổi thành chữ giữ chỗ hay đánh số lại yêu cầu so với lúc vào build → cổng verify chặn: đổi yêu cầu là việc của bước plan (`feature step <tên> plan`), cần người dùng đồng ý; lần vào build sau ghi vào journal yêu cầu nào đã bỏ.
- Feature đã `done` không nhận `task add`; cần làm thêm → `feature step <tên> build` trước.
- `task start`/`task done`/`task block` chỉ chạy ở bước build; `state.py verify` chỉ ghi ở bước verify. Lùi bước thì luôn được.
- Hook chặn Write/Edit file code khi không task nào `in_progress` ở một feature đang ở bước build (hoặc `_quick`): viết code ở spec/plan, hay trước `task start`, đều bị từ chối. `/quick` bị từ chối khi có feature đang ở verify.

## Đóng task: cổng chạy bằng code
```bash
python3 .claude/tools/state.py task done <feature> <id>
```
Lệnh tự làm, không tin lời ai: `conform.py` trên `--files` của task, rồi test theo diff (`affected.py` → `toolchain.json`; file router/DI khai ở `affected_hubs` để sửa một màn không kéo theo mọi test).
- Trượt → in lý do, task vẫn `in_progress`. Sửa rồi chạy lại.
- `--skip-tests` / `--skip-conform` chỉ khi người dùng đồng ý; lý do bị ghi vào `state.json` và hiện trong `/report`.
- `task start` trước khi sửa code để có mốc diff; sau `task done` commit ngay, kèm `docs/napoleon/state.json` và `docs/napoleon/implementation.md`.
- Sau khi done thì commit một commit cho task đó (`state.py` lưu sha làm mốc diff cho task sau). Chưa commit → task sau chạy test trên diff gộp, rộng hơn mức cần.

## Quay lui
- verify fail → `state.py verify <tên> fail --issue <nhãn>` (nhãn trong danh sách cố định, xem skill `verifying`; nhãn lạ bị từ chối) → `feature step <tên> build` → mở lại task liên quan hoặc `task add` task sửa.
- Nhãn lỗi lặp ở ≥ 2 feature → `state.py` nhắc chạy `/retro` để chặn bằng máy. Làm, đừng bỏ qua.
- plan sai khi build → sửa `plan.md`, `task add` hoặc `task set`, ghi một dòng "đổi plan vì …" vào `plan.md`.

## Mục Người là tuỳ chọn
`feature step … done` chặn khi còn ô trống ngoài mục `## Người`; ô trong mục Người không chặn, không đếm, không nhắc — người dùng muốn thì kiểm bằng `state.py human <tên> list` / `tick <n>`. Không tự tick hộ. Không coi feature là chưa xong chỉ vì mục Người còn trống.

## Phiên mới giữa chừng
1. `state.py show --brief` (hook SessionStart đã in).
2. Đọc `features/<tên>/plan.md`, mục task đang `in_progress`.
3. Tiếp tục ở đúng task. Không làm lại từ đầu.

## Ở mỗi ranh giới bước và khi dừng
```bash
python3 .claude/tools/state.py session note <tên> "xong <bước>, tiếp <bước kế>"   # hoặc "dừng ở task N, chờ người dùng quyết X"
```
Vòng auto dài hơn một context: ghi chú này là thứ phiên sau hoặc lượt sau compact đọc để nối đúng chỗ.

## Cấm
- Không viết code ở spec/plan.
- Không tự quyết câu hỏi khó đảo ngược hoặc sản phẩm/UX; không tự quyết mà không ghi vào `## Tự quyết`.
- Không lách `plancheck.py` bằng cách khai `--reqs` cho task không làm yêu cầu đó, hay khai `--new` cho file định sửa.
- Không đánh task `done` bằng cách sửa state.json tay (hook chặn) hoặc bằng `--skip-*` không có người duyệt.
- Không chạy toàn bộ test sau mỗi task; đó là việc của bước verify.
- Không chạy tiếp sau dòng `DỪNG:`.
