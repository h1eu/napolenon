# Verify: <tên feature>

Ngày: <YYYY-MM-DD>

## Máy
- [ ] format — `<lệnh>` → <kết quả>
- [ ] analyze — `<lệnh>` → <kết quả>
- [ ] test (toàn bộ) — `<lệnh>` → <N pass>
- [ ] build — `<lệnh>` → <ok>
- [ ] conform.py → <0 vi phạm>
- [ ] audit.py → <cycles: n, vi phạm ranh giới: n>
- [ ] stack.py --check → <khớp / đã chạy /stack>
- [ ] perf.py <ca> → <dòng kết quả của tool> (mỗi ca trong spec một dòng; spec ghi "không áp dụng" → xoá dòng này; không đo được → chuyển xuống mục Người)

## Verifier
| # | Yêu cầu | Đạt | Bằng chứng |
|---|---|---|---|
| 1 | | | |

- [ ] Mọi yêu cầu ✅
- [ ] Quy ước không tự động: đạt
- [ ] API ngoài đã tra doc
- [ ] Không có code thừa so với spec

## Săn lỗi
| # | Mức | Lỗi | file:dòng | Kịch bản hỏng | Xử lý |
|---|---|---|---|---|---|
| 1 | | | | | <test tái hiện + sửa / followup #n> |

- [ ] Không còn lỗi nặng chưa có test tái hiện

## Người
Tuỳ chọn: không chặn `done`, không ai đếm. Muốn thì tick bằng `state.py human <tên> tick <n>`. Tối đa 5 dòng.
- [ ] <việc cụ thể 1, vd: màn hình login hiển thị đúng trên iPhone SE>
- [ ] <việc cụ thể 2>
