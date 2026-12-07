# Giao diện tạo ứng dụng từ mô tả (#637)

Trang `/ung-dung/tao-tu-mo-ta` dành cho **quản trị đơn vị**. Mở từ nút **Tạo ứng dụng** ở Danh mục ứng dụng.
Trang dùng API đã có ở #638, không thêm quyền, endpoint hoặc migration. Chưa phát hành; không có trên bản nộp
`v1.5.0`. Muốn sử dụng trên một bản cài thử phải có backend #638, trang này và mô hình tư vấn được cấu hình.
Công tắc tạo ứng dụng vẫn mặc định tắt; người vận hành quyết định bật, không phải trang tự bật.

## Luồng sử dụng

1. Mô tả công việc, thông tin cần nhập và báo cáo mong muốn. Không nhập thông tin cá nhân: nội dung có thể gửi
   mô hình ngoài, bộ che chưa che họ tên và địa chỉ. Hội thoại chỉ giữ trong bộ nhớ trang, không lưu trình duyệt.
2. Trợ lý đưa giải thích, câu hỏi, gợi ý và phần chưa hỗ trợ. Có thể tiếp tục điều chỉnh tối đa 10 lượt trao đổi,
   mỗi lời nhắn 1–4.000 ký tự. Khi chờ mô hình có thể bấm **Dừng chờ**; kết quả đến muộn không thay bản hiện tại.
3. Thử biểu mẫu ở khung **Biểu mẫu dự kiến**. Đây là đúng bộ đổi OpenAPI và bộ vẽ form của `/sinh`, không phải
   một bản vẽ gần giống. Giá trị nhập thử không được gửi để tạo bản ghi.
4. Có thể mở phần nâng cao để sửa đặc tả JSON, rồi **Kiểm tra và xem trước lại**. Mọi sửa đổi làm mất xác nhận cũ.
5. Bấm **Đúng ý rồi**, đọc danh sách thay đổi, đặc tính dùng chung cấu trúc/riêng dữ liệu theo đơn vị và yêu cầu
   gần nhất. SQL chỉ xem, không thực thi từ chữ do trình duyệt tạo.
6. Bấm **Xác nhận tạo ứng dụng** mới gọi tạo thật. Thành công thì mở đúng đường `/sinh/#/<bảng>` của kết quả.

## Quyền, trạng thái và lỗi

- Chỉ `tenant_admin` thấy nút và khung thao tác. Máy chủ vẫn kiểm quyền thật.
- Tư vấn gọi `POST /api/sinh/tu-van`; kiểm lại gọi `POST /rest/v1/rpc/tao` với `thu: true`;
  tạo thật cùng endpoint, `thu: false`, header `Content-Profile: sinh_tao`. Dùng token của chính người dùng.
- Trang chờ tối đa 110 giây, dài hơn ngân sách tư vấn 85 giây. Không gửi nhiều lượt song song.
- Hiện riêng các lỗi: tính năng tắt, hết hạn mức, tên trùng, đặc tả sai, mô hình chưa sẵn sàng, phiên hết hạn,
  cổng chặn và giới hạn tốc độ. Nội dung đang làm được giữ lại khi yêu cầu thất bại.
- Trong lúc tạo thật, khóa nút tạo và không có nút hủy giả. Nếu mất phản hồi hoặc kết quả không xác định,
  trang không tự gửi lại, khóa thao tác và yêu cầu kiểm danh sách ứng dụng trước khi làm lại.
- Đổi người dùng/đơn vị/vai trò hoặc rời trang sẽ vô hiệu kết quả đang chờ. Không dùng URL ngoài do phản hồi trả về.
- Mọi nội dung mô hình hiện dưới dạng chữ, không HTML. SQL nằm trong vùng chi tiết gập sẵn.

## Giới hạn

Review kỹ thuật ghi nhận hai rủi ro tích hợp cần phía BE/vận hành xác minh riêng: thời gian chờ upstream
`svc-files` ở cổng có thể ngắn hơn ngân sách tư vấn 85 giây; WAF có thể chặn nhầm nội dung tự do trong hội thoại,
đặc tả và mẫu in. Trang xử lý được lỗi cổng nhưng không thay cấu hình để khắc phục hai vấn đề này.
Không coi kiểm thử giao diện giả lập là bằng chứng đã chạy mô hình thật qua cổng thành công.

Một ứng dụng là một bảng, có thể kèm báo cáo và mẫu in theo app-spec v1. Chưa có quy trình duyệt, tệp đính kèm,
quan hệ bảng, trường tính toán hoặc sửa ứng dụng đã tạo. Cấu trúc dùng chung mọi đơn vị; mỗi đơn vị chỉ xem,
nhập dữ liệu của mình theo RLS. Trang này không thay thế Studio hoặc công cụ thiết kế một hệ thống nhiều bảng.

## Kiểm thử

- Office `sinhBuilder.test.ts` 14: yêu cầu xác nhận, vô hiệu bản xem trước cũ, lịch sử/giới hạn, hủy và phản hồi
  muộn, khóa tạo trùng, kết quả tạo không xác định, quyền và đường mở nội bộ. So từng byte bản chép `sinh-openapi.js`
  với `apps/sinh/public/openapi.js` để preview không lệch biểu mẫu thật.
- Playwright `sinh-builder.spec.ts` 2: đăng nhập thật của stack, quyền quản trị/chuyên viên, xem trước, sửa,
  xác nhận, hủy, tính năng tắt/hạn mức, mất kết quả tạo; quét axe trong trạng thái có biểu mẫu.
  Hai endpoint mới được điều khiển trong các test này để không tạo bảng hay cần mô hình thật.
- Tích hợp API/CSDL thật của backend: `scripts/kiem_sinh.py` (#638); không coi test UI giả lập là kiểm mô hình thật.

Các PR của giao diện và sửa lỗi Giám sát quy trình giữ riêng, không gộp vào bản thi hoặc triển khai khi chưa được
người phụ trách quyết định. Không cần thay cấu hình hay dữ liệu online để kiểm thử giao diện cục bộ.
