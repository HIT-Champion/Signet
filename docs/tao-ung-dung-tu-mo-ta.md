# Giao diện tạo ứng dụng từ mô tả (#637, #661)

Trang `/ung-dung/tao-tu-mo-ta` dành cho **quản trị đơn vị**. Mở từ nút **Tạo ứng dụng** ở Danh mục ứng dụng.
Trang gọi API tư vấn của #638 (từ #661 là trợ lý hỏi từng bước) và các hàm nháp `sinh_tao.nhap_*` của #661; không
thêm quyền. Trang không có trên bản nộp `v1.5.0`. Muốn sử dụng phải có backend, trang này và mô hình tư vấn được cấu
hình. Công tắc tạo ứng dụng vẫn mặc định tắt; người vận hành quyết định bật, không phải trang tự bật.
Hợp đồng API và công cụ của trợ lý: [Thêm ứng dụng](them-ung-dung.md).

## Luồng sử dụng

1. Kể ngắn công việc cần theo dõi, ai nhập, ai xem. Không nhập thông tin cá nhân: nội dung có thể gửi mô hình ngoài,
   bộ che chưa che họ tên và địa chỉ. Mỗi lời nhắn 1–4.000 ký tự. Khi chờ mô hình có thể bấm **Dừng chờ**; kết quả
   đến muộn không thay bản hiện tại.
2. Trợ lý hỏi từng câu, kèm 2–4 lựa chọn bấm được và ô **Khác…** để tự gõ. Nếu đơn vị đã có ứng dụng giống yêu cầu,
   trang hiện **Đã có sẵn** kèm đường mở (chỉ đường nội bộ). Cần ai đó duyệt thì trợ lý đề xuất duyệt một hay hai bước
   (lãnh đạo phòng, lãnh đạo đơn vị, quản trị đơn vị); trợ lý cũng đề xuất giá trị điền sẵn, giới hạn số, ngày không
   trước ngày khác, chọn nhiều. Việc chưa hỗ trợ (ví dụ tệp đính kèm) được nói kèm cách làm tạm và hỏi **Có/Không**;
   chỉ hiện như lưu ý, không phải lỗi. Dòng mờ dưới lời trợ lý cho biết các bước trợ lý đã làm trong lượt.
3. Khi có đề xuất, khung **Xem trước ứng dụng** hiện: thẻ **Tóm tắt ứng dụng** bằng lời thường (mục đích, ai nhập,
   ai xem, thông tin cần ghi, báo cáo, mẫu in), **Đã thay đổi** so với lượt trước, **Biểu mẫu thử**, **Danh sách mẫu**
   và **Báo cáo mẫu** với số liệu giả. Biểu mẫu thử dùng đúng bộ đổi OpenAPI và bộ vẽ form của `/sinh`; giá trị nhập
   thử và số liệu mẫu không được lưu.
4. Muốn sửa thì nói tiếp với trợ lý. Phần **Nâng cao: đặc tả kỹ thuật** (gập sẵn) cho sửa đặc tả JSON rồi
   **Kiểm tra và xem trước lại**, xem các thao tác sẽ chạy và lệnh dự kiến (chỉ đọc). Mọi sửa đổi làm mất xác nhận cũ.
5. Nút **Tạo ứng dụng** chỉ bật khi đặc tả đã kiểm thử đạt và biểu mẫu thử hiện ra. Bấm thì trang hỏi lại một câu
   tóm tắt (tên, số ô, báo cáo, mẫu in); **Đồng ý, tạo ngay** mới gọi tạo thật, **Chưa, quay lại** để sửa tiếp.
   Thành công thì mở đúng đường `/sinh/#/<bảng>` của kết quả.
6. Sau mỗi lượt, cuộc trao đổi được lưu thành nháp ở máy chủ (tiêu đề là yêu cầu đầu tiên). Lần sau mở trang, mục
   **Làm tiếp cuộc trao đổi đã lưu** cho mở lại nháp (trang kiểm thử lại đặc tả, không dùng kết quả cũ) hoặc xóa nháp
   sau khi hỏi lại. Nháp đã tạo xong hiện thành đường mở ứng dụng.
7. Mục **Ứng dụng đơn vị đã tạo** và nháp đã tạo xong có nút **Sửa ứng dụng này** (#662). Trang đọc bản đang chạy,
   xem trước như bước 3, trợ lý biết đang sửa ứng dụng nào và nói rõ điều sửa được, điều không sửa được (đổi tên
   bảng, đổi kiểu ô, bỏ hay đổi tên lựa chọn đã có, bỏ ô đã có dữ liệu, đổi bước duyệt). **Đã thay đổi** so với bản
   đang chạy. Nút tạo thành **Lưu thay đổi**, cũng hỏi lại một câu trước khi lưu. Trao đổi khi sửa không lưu thành
   nháp; **Thôi sửa** để quay về tạo mới.
8. Trong lúc sửa, phần **Gỡ ứng dụng** (gập sẵn) gỡ hẳn ứng dụng sau khi gõ đúng tên ứng dụng. Gỡ xóa luôn dữ liệu
   của đơn vị trong ứng dụng và không lấy lại được; đơn vị khác đã có dữ liệu, hay ứng dụng khác đang liên kết tới,
   thì không gỡ được và trang nói lý do.

## Quyền, trạng thái và lỗi

- Chỉ `tenant_admin` thấy nút và khung thao tác. Máy chủ vẫn kiểm quyền thật; nháp chỉ đúng người, đúng đơn vị
  trong token thấy được.
- Tư vấn gọi `POST /api/sinh/tu-van`; kiểm thử gọi `POST /rest/v1/rpc/tao` với `thu: true`; tạo thật cùng endpoint,
  `thu: false`. Nháp gọi `rpc/nhap_luu`, `nhap_ds`, `nhap_doc`, `nhap_xoa`; danh sách đã tạo gọi `rpc/da_tao`. Chế
  độ sửa gửi thêm `bang` cho tư vấn, đọc bằng `rpc/dac_ta`, kiểm thử và lưu bằng `rpc/sua`, gỡ bằng `rpc/xoa`.
  Các lời gọi `rpc/` dùng header
  `Content-Profile: sinh_tao` và token của chính người dùng.
- Gửi và lưu tối đa 40 lượt: bỏ lượt cũ nhất nhưng giữ yêu cầu đầu tiên. Mỗi người tối đa 20 nháp; đủ 20 thì trang
  báo cần xóa bớt, cuộc trao đổi vẫn tiếp tục. Lỗi lưu nháp chỉ hiện một dòng nhắc, không chặn trao đổi.
- Trang chờ tối đa 110 giây, dài hơn ngân sách tư vấn 85 giây. Không gửi nhiều lượt song song.
- Hiện riêng các lỗi: tính năng tắt, hết hạn mức, tên trùng, đặc tả sai, mô hình chưa sẵn sàng, phiên hết hạn,
  cổng chặn và giới hạn tốc độ; khi sửa, gỡ thêm: thay đổi không làm được, không gỡ được, gõ sai tên, ứng dụng
  không còn hay không phải của đơn vị. Nội dung đang làm được giữ lại khi yêu cầu thất bại.
- Trong lúc tạo, lưu hay gỡ thật, khóa nút và không có nút hủy giả. Nếu mất phản hồi hoặc kết quả không xác định,
  trang không tự gửi lại, khóa thao tác và yêu cầu kiểm danh sách ứng dụng trước khi làm lại.
- Đổi người dùng/đơn vị/vai trò hoặc rời trang sẽ vô hiệu kết quả đang chờ. Không dùng URL ngoài do phản hồi trả về.
- Mọi nội dung mô hình hiện dưới dạng chữ, không HTML. Phản hồi chỉ có các khóa cũ của #638 vẫn hiện được.

## Giới hạn

Thời gian chờ upstream `svc-files` ở cổng có thể ngắn hơn ngân sách tư vấn 85 giây; cần kiểm riêng trên bản chạy thật.
Luật WAF đã nới cho 40 lượt, cho thân `rpc/nhap_luu` (#661) và `rpc/sua` (#662) nhưng vẫn có thể chặn nhầm nội dung tự
do trong hội thoại, đặc tả và mẫu in. Trang xử lý được lỗi cổng nhưng không thay cấu hình để khắc phục. Không coi kiểm
thử giao diện giả lập là bằng chứng đã chạy mô hình thật qua cổng thành công.

Một ứng dụng là một bảng, có thể kèm báo cáo, mẫu in, luật cột và duyệt một, hai bước theo app-spec v1 (duyệt chạy
trên quy trình Flowable, việc vào **Việc của tôi**, xem [them-ung-dung.md](them-ung-dung.md) mục 8.11). Chưa có duyệt
quá hai bước, quyền xem, sửa khác nhau theo vai trò, tệp đính kèm, trường tính toán; trợ lý chỉ đề xuất cách làm tạm.
Sửa ứng dụng đã tạo chỉ trong các thay đổi an toàn với dữ liệu đã có (bước 7). Cấu trúc dùng chung mọi đơn vị; mỗi đơn
vị chỉ xem, nhập dữ liệu của mình theo RLS. Trang này không thay thế Studio hoặc công cụ thiết kế một hệ thống nhiều
bảng.

## Kiểm thử

- Office `sinhBuilder.test.ts` 35: lựa chọn và trả lời khác, thẻ tóm tắt, thay đổi, số liệu mẫu, đường đã có chỉ
  nội bộ, phản hồi chỉ có khóa cũ, cắt lịch sử giữ yêu cầu đầu, lưu/mở/xóa nháp, yêu cầu xác nhận, vô hiệu bản xem
  trước cũ, hủy và phản hồi muộn, khóa tạo trùng, kết quả tạo không xác định, quyền; danh sách đã tạo, sửa chỉ qua
  `rpc/sua`, gỡ phải gõ đúng tên, lưu hay gỡ mất phản hồi. So từng byte bản chép
  `sinh-openapi.js` với `apps/sinh/public/openapi.js` để preview không lệch biểu mẫu thật.
- Playwright `sinh-builder.spec.ts` 4: hỏi từng bước, xem trước, sửa, xác nhận, quyền và bàn phím; tính năng tắt/hạn
  mức, hủy và mất kết quả tạo; mở lại nháp với kiểm thử mới và xóa nháp có hỏi lại; quét axe trong trạng thái có biểu
  mẫu; sửa một ứng dụng đã tạo qua `rpc/sua` rồi gỡ sau khi gõ tên. Endpoint tư vấn, tạo, sửa, gỡ và nháp được điều
  khiển trong các test này để không tạo bảng hay cần mô hình thật.
- Backend: `services/svc-files/tests/test_sinh_tu_van.py`, `test_sinh_tro_ly.py`; CSDL: `db/tests/test_sinh_tao.py`,
  `test_sinh_tro_ly.py`; tích hợp qua cổng với token thật: `scripts/kiem_sinh.py`.
