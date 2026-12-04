# Spec: <tên feature>

Ngày: <YYYY-MM-DD> · Brief: `brief.md` · Nguồn: <docs/sources/prd/<file> trang/mục> · Trạng thái: <nháp / duyệt>

## Mục đích
<1–2 câu: người dùng làm được gì sau feature này.>

## Yêu cầu
Mỗi dòng một yêu cầu kiểm được. Verifier đối chiếu từng số.
1. <Khi … thì …>
2. <…>
3. <…>

## Không làm trong feature này
- <…>

## Design nguồn
- <docs/sources/design/<file> màn hình X / link Figma / "không có — UI theo component sẵn trong core/">
- Thành phần: <liệt kê component dùng lại từ core/, component mới phải tạo (kèm lý do không dùng lại được)>

## Màn hình / luồng
<mô tả ngắn hoặc trỏ tới ảnh/tài liệu>

## Dữ liệu & API
- Endpoint / bảng: <… — nguồn docs/sources/api/<file>>
- Thư viện ngoài dùng: <tên@version — đã tra context7: có/chưa>

## Lỗi, trạng thái rỗng & biên
Dòng nào không áp dụng thì ghi "không áp dụng — vì …"; không xoá dòng.
- <mạng lỗi → …>
- <không có dữ liệu → …>
- Giới hạn (0, một, rất nhiều; độ dài tối đa; số âm) → <…>
- Thứ tự (sắp xếp khi trùng giá trị; hai phản hồi về ngược thứ tự) → <…>
- Định dạng (tiếng Việt có dấu, emoji, khoảng trắng đầu cuối; số thập phân; múi giờ) → <…>

## Kịch bản lần hai
Mỗi dòng áp dụng là một yêu cầu có test: viết dạng `- <số>. …`, đánh số nối tiếp mục "Yêu cầu" (cổng sang build đòi có task nhận số đó). Không áp dụng thì bỏ số, ghi "không áp dụng — vì …".
- Gọi lại khi lần trước chưa về (bấm hai lần, kéo làm mới khi đang tải) → <…>
- Mất mạng rồi có lại → <màn hình tự hồi phục hay cần bấm gì>
- Xung đột / lỗi rồi thử lại → <thay đổi chưa gửi của người dùng đi đâu>
- Rời màn hình khi request còn bay → <…>
- Tài nguyên dùng chung với feature khác (singleton, cache, khoá) → <feature nào, ai thắng>

## Ngân sách hiệu năng
Chỉ ghi tên ca; thao tác và ngưỡng nằm ở `toolchain.json` mục `perf.cases` (một nguồn). Feature không có cuộn, vuốt hay animation → ghi "không áp dụng — vì …".
- `<tên-ca>` — <màn nào, thao tác gì>

## Tự quyết
Câu hỏi kỹ thuật, đảo ngược được, đã chọn không hỏi. Muốn đổi: sửa dòng đó rồi chạy lại `/feature <tên> plan`. Không có thì ghi "không".
- <câu hỏi> → <chọn> · đảo lại: <vì sao rẻ>

## Câu hỏi đã chốt
- <câu hỏi> → <trả lời của người dùng>
