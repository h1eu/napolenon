---
name: feature-loop
description: Vòng đời một feature spec → plan → build → verify → done, với state.py và skill superpowers ở mỗi bước. Dùng trong /feature, hoặc khi tiếp tục một feature dở ở phiên mới.
---

# Vòng đời feature

Trạng thái thật nằm ở `state.py`. Đọc trước, ghi sau mỗi bước. Không nhảy bước.

```bash
python3 .claude/tools/state.py feature show <tên>     # đang ở bước nào
python3 .claude/tools/state.py feature step <tên> <bước>
```

## Bước

| Bước | Vào khi | Làm | Skill superpowers | Ra khi |
|---|---|---|---|---|
| **spec** | feature mới (`feature add`) | Đọc `features/<tên>/brief.md` (chưa có → tạo từ template, dán nguyên văn lời người dùng), `docs/sources/{prd,api,design}/` liên quan, `instructions/project.md`. Hỏi phần chưa rõ, một câu một lần. Viết spec từ template napoleon. Route/màn mới → thêm dòng vào `.claude/instructions/routes.md`. | `brainstorming` — đường **bounded**. **Spec lưu tại `docs/napoleon/features/<tên>/spec.md`**, không dùng đường mặc định `docs/superpowers/specs/`. | spec có mục "Yêu cầu" đánh số và mục "Kịch bản lần hai" và "Ngân sách hiệu năng" đã điền (hoặc ghi "không áp dụng"), phủ hết ý trong brief, người dùng duyệt |
| **plan** | spec duyệt | `codegraph status` → sync nếu cũ. Mỗi task: file sẽ đụng (`codegraph_impact` cho symbol sửa), test chứng minh. `state.py task add` cho từng task kèm `--files` (cổng `task done` dùng danh sách này); task làm route thêm `--routes <route>`. | `writing-plans`. **Plan lưu tại `docs/napoleon/features/<tên>/plan.md`**, không dùng `docs/superpowers/plans/`. | mọi task có trong `state.json` |
| **build** | plan xong | Bước 0 một lần: đọc `architecture.md#Nguồn sự thật dùng chung` + `codegraph_explore` `core/`. Rồi từng task: `task start` → `codegraph_search` tên gần giống trước khi tạo mới → thang "Viết ít nhất mà đủ" trong `CLAUDE.md` (không thêm gì ngoài spec; muốn bỏ một yêu cầu → hỏi) → TDD → `task done` (tự chạy cổng) → commit. API thư viện mới → context7 trước. Mơ hồ → hỏi. Kẹt → `task block` kèm lý do. | `test-driven-development`, `systematic-debugging` khi lỗi | mọi task `done` |
| **verify** | build xong | Theo skill `verifying`: máy (toàn bộ test, không theo diff) → verifier + bug-hunter song song → người. `state.py verify <tên> pass\|fail --issue <nhãn>`. Ghi `verify.md`. | `verification-before-completion` | mọi mục Máy và Verifier `[x]`; mục Người đã liệt kê |
| **done** | verify đạt | `codegraph sync`. `feature step <tên> done` (cổng kiểm `verify.md`). Việc ADR hẹn lại → `followup add`. `session note`. Commit. Gợi ý `/report` và phiên mới cho feature kế. | `finishing-a-development-branch` nếu có branch | — |

## Chuyển bước: cổng chạy bằng code
Mỗi lượt làm đúng một bước, xong thì dừng chờ người dùng. `state.py feature step` chỉ cho tiến một bước và in ra còn thiếu gì:
- → plan: `spec.md` có yêu cầu đánh số dưới `## Yêu cầu` (dòng `<…>` của template không tính).
- → build: có `plan.md` và ít nhất một task.
- → verify: mọi task `done`. Task không còn cần → hỏi người dùng, được đồng ý thì `state.py task drop <tên> <id> "<ai quyết, vì sao>"`; không tự bỏ, không dùng `task done --skip-*` thay cho bỏ. Task đã bỏ `task start` lại được.
- → done: mọi task `done`, lần `state.py verify` gần nhất là `pass`, `verify.md` hết ô trống ngoài mục Người. Kết quả `pass` ghi trước khi lùi về build không tính: quay lại verify thì verify lại.
- Feature đã `done` không nhận `task add`; cần làm thêm → `feature step <tên> build` trước.
- `task start`/`task done` chỉ chạy ở bước build; `state.py verify` chỉ ghi ở bước verify. Lùi bước thì luôn được.

## Đóng task: cổng chạy bằng code
```bash
python3 .claude/tools/state.py task done <feature> <id>
```
Lệnh tự làm, không tin lời ai: `conform.py` trên `--files` của task, rồi test theo diff (`affected.py` → `toolchain.json`; file router/DI khai ở `affected_hubs` để sửa một màn không kéo theo mọi test).
- Trượt → in lý do, task vẫn `in_progress`. Sửa rồi chạy lại.
- `--skip-tests` / `--skip-conform` chỉ khi người dùng đồng ý; lý do bị ghi vào `state.json` và hiện trong `/report`.
- `task start` trước khi sửa code để có mốc diff; sau `task done` commit ngay, kèm `docs/napoleon/implementation.md`.
- Sau khi done thì commit một commit cho task đó (`state.py` lưu sha làm mốc diff cho task sau). Chưa commit → task sau chạy test trên diff gộp, rộng hơn mức cần.

## Quay lui
- verify fail → `state.py verify <tên> fail --issue <nhãn>` (nhãn trong danh sách cố định, xem skill `verifying`; nhãn lạ bị từ chối) → `feature step <tên> build` → mở lại task liên quan hoặc `task add` task sửa.
- Nhãn lỗi lặp ở ≥ 2 feature → `state.py` nhắc chạy `/retro` để chặn bằng máy. Làm, đừng bỏ qua.
- plan sai khi build → sửa `plan.md`, `task add`/cập nhật, ghi một dòng "đổi plan vì …" vào `plan.md`.

## Mục Người là tuỳ chọn
`feature step … done` chặn khi còn ô trống ngoài mục `## Người`; ô trong mục Người không chặn, không đếm, không nhắc — người dùng muốn thì kiểm bằng `state.py human <tên> list` / `tick <n>`. Không tự tick hộ. Không coi feature là chưa xong chỉ vì mục Người còn trống.

## Phiên mới giữa chừng
1. `state.py show --brief` (hook SessionStart đã in).
2. Đọc `features/<tên>/plan.md`, mục task đang `in_progress`.
3. Tiếp tục ở đúng task. Không làm lại từ đầu.

## Cuối mỗi phiên (dù chưa xong bước)
```bash
python3 .claude/tools/state.py session note <tên> "dừng ở task N, còn X"
```

## Cấm
- Không viết code ở spec/plan.
- Không đặt hai bước trong một lệnh, không sang bước kế khi người dùng chưa duyệt bước này.
- Không đánh task `done` bằng cách sửa state.json tay (hook chặn) hoặc bằng `--skip-*` không có người duyệt.
- Không chạy toàn bộ test sau mỗi task; đó là việc của bước verify.
