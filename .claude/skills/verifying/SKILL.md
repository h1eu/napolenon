---
name: verifying
description: "Verify cho một feature: máy (toolchain, conform, audit) → agent verifier đối chiếu spec → agent bug-hunter săn lỗi vận hành → người. Dùng ở bước verify của /feature, hoặc trước khi tuyên bố bất kỳ việc gì \"xong\"."
---

# Verify ba lớp

Máy làm được thì máy làm. Verifier không nhận lời giải thích. Người chỉ kiểm phần còn lại, và được phép kiểm sau.

## Lớp 1 — Máy, theo thứ tự, dừng ở lỗi đầu tiên
```bash
# từ toolchain.json: format → analyze → test (TOÀN BỘ, không theo diff) → build
python3 -c "import json;t=json.load(open('.claude/instructions/toolchain.json'));print(t.get('test',''));print(t.get('build',''))"
python3 .claude/tools/conform.py          # phải 0 vi phạm
python3 .claude/tools/audit.py            # không thêm cycle, không vi phạm ranh giới so với codebase-report.md
python3 .claude/tools/stack.py --check    # feature thêm/nâng thư viện → stack.md phải được sinh lại (/stack)
```
Bước verify là chỗ duy nhất chạy toàn bộ test. Trong lúc build, `state.py task done` đã chạy test theo diff.
Mỗi lệnh → một dòng `- [x]`/`- [ ]` trong `verify.md` mục `## Máy`, kèm kết quả tóm tắt (vd: `1811 test pass`, `0 vi phạm`).

### Đo trên máy thật — chỉ khi spec có ca
Spec mục "Ngân sách hiệu năng" liệt kê ca → mỗi ca chạy `python3 .claude/tools/perf.py <ca>`. Mục ghi "không áp dụng" hoặc spec cũ không có mục này → bỏ qua, không thêm dòng nào.
- Exit 0, không có cảnh báo `debuggable` → `- [x] perf.py <ca> → <dán nguyên dòng kết quả>` trong `## Máy`.
- Exit 1 (vượt ngân sách) → verify fail với `--issue giat`, về build; tìm nguyên nhân bằng `/perf <ca>`.
- Exit 2 hoặc bản debuggable (không cắm máy, app chưa mở, chưa có bản release) → **không** ghi vào `## Máy`. Thêm vào `## Người`: `- [ ] chạy perf.py <ca> trên máy thật, bản release`. Không chặn `done`.

Không tự build và cài bản release ở bước này; việc đó thuộc `/perf`.

## Lớp 2 — Agent `verifier`
Gọi `.claude/agents/verifier.md` qua Agent tool với prompt đúng 6 dòng:
```
Spec: docs/napoleon/features/<tên>/spec.md
Diff: git diff <base>..HEAD -- <paths>   (hoặc danh sách file nếu không có git)
Quy ước: .claude/instructions/conventions.md mục "Không kiểm tự động"
Kiểm từng yêu cầu trong spec. Đạt/chưa + bằng chứng file:dòng hoặc output lệnh.
Kiểm API thư viện ngoài có trong doc context7 đã tra không.
Không nhận giải thích từ người build. Không sửa file.
```
Kết quả → bảng vào `verify.md` mục `## Verifier`. Verifier không chạy lại toàn bộ test; nó đọc kết quả lớp Máy.

## Lớp 2b — Agent `bug-hunter`
Verifier chỉ trả lời "spec có đủ chưa". Lỗi vận hành (gọi lần hai, mất mạng rồi có lại, xung đột rồi thử lại, hai feature chung một singleton) nằm ngoài câu hỏi đó và ngoài tầm unit test từng lớp. Gọi `.claude/agents/bug-hunter.md` **song song** với verifier, prompt đúng 3 dòng:
```
Diff: git diff <base>..HEAD -- <paths>
Spec: docs/napoleon/features/<tên>/spec.md (để hiểu ý định, không chấm điểm)
Săn kịch bản hỏng theo thứ tự trong agent. Không sửa file.
```
Kết quả → bảng vào `verify.md` mục `## Săn lỗi`.
- Lỗi "nặng" → về build: viết test tái hiện trước, sửa sau. Không tranh luận bằng lời; phản bác thì phản bác bằng test xanh.
- Lỗi "nặng" không hẹn lại được: `followup add --severity nang` bị từ chối.
- Lỗi "vừa" không sửa ngay → `state.py followup add <tên> "<lỗi>" --source bug-hunter --severity vua`.
- Lỗi "nhẹ" → sửa nếu rẻ, nhưng sửa là về build (`state.py feature step <tên> build`, `task add`/`start`, rồi verify lại): `verify pass` từ chối khi code đổi từ lúc vào verify, `/quick` từ chối khi có feature đang verify; không thì để nguyên trong bảng `## Săn lỗi`. Chỉ hẹn lại (`--severity nhe`) khi người dùng muốn.
- Mỗi feature tối đa 5 followup mở (`toolchain.json` → `followup_max`). Chạm trần → tool chặn và in danh sách: sửa bớt trong feature này hoặc `followup done <id>` việc đã xong. Không gộp nhiều lỗi vào một followup để lách.
- "Khuôn lặp" agent nêu → dùng làm nhãn `--issue` khi ghi `state.py verify`.

## Lớp 3 — Người
Mục `## Người`: liệt kê những gì máy và verifier không kiểm được: UI nhìn đúng không, cảm giác dùng, hành vi trên thiết bị thật. Mỗi dòng một việc cụ thể để người dùng tick. Không ghi "kiểm tra tổng thể". Không tự tick.
Mục này **tuỳ chọn**: không chặn `done`, không tool nào đếm hay nhắc. Người dùng muốn thì tick bằng `state.py human <tên> list` / `tick <n>`. Tối đa 5 dòng; không có gì máy không kiểm được → ghi "Không có".

## Ghi kết quả vòng verify
```bash
python3 .claude/tools/state.py verify <tên> pass
python3 .claude/tools/state.py verify <tên> fail --issue hardcode --issue thieu-test --note "lần 1"
```
Nhãn `--issue` lấy từ danh sách cố định: `hardcode`, `ham-dai`, `nhieu-tham-so`, `thieu-test`, `lech-spec`, `lech-design`, `chua-tra-doc`, `trung-code`, `hoi-quy`, `co-khong-danh-tinh`, `nuot-loi`, `ban-sao-state`, `giat`. Nhãn lạ → tool từ chối. Chọn nhãn gần nhất, chi tiết ghi vào `--note`. Loại lỗi mới thật sự → hỏi người dùng rồi thêm vào `toolchain.json` khoá `issue_tags`. Nhãn lặp ở ≥ 2 feature → tool nhắc `/retro`; chặn nó bằng rule/test thay vì nhắc nhau lần nữa.

## Format `verify.md`
Từ `templates/verify.md`. Bốn heading cố định `## Máy`, `## Verifier`, `## Săn lỗi`, `## Người`.
- `report.py` đếm ô ngoài mục Người là "máy + verifier"; ô trong mục Người không đếm.
- `state.py feature step <tên> done` chặn nếu còn ô trống ngoài mục Người.

## Cấm
- Không ghi `[x]` cho lệnh chưa chạy trong phiên này.
- Không bỏ lớp 2 hay 2b vì "feature nhỏ".
- Không tick ô "Săn lỗi" khi còn lỗi nặng chưa có test tái hiện.
- Không sửa test để xanh.
- Không tick ô "Không có code thừa" khi verifier còn ghi `file:dòng` ở dòng "Code thừa": xoá phần thừa, hoặc hỏi người dùng nếu cho là verifier bắt nhầm.
- Không tick ô `perf.py` khi tool chưa thoát 0 trên bản release, và không nới ngưỡng của ca để qua.
