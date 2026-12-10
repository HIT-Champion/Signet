# Tạo ứng dụng thủ công và cấp quyền riêng

## Quản trị thao tác

1. Đăng nhập tài khoản quản trị đơn vị, vào **Ứng dụng → Tạo thủ công** (`/ung-dung/tao-thu-cong`).
2. Chọn **Ứng dụng độc lập** (mặc định) hoặc **Mở rộng Văn phòng điện tử**. Nhập tên, mã ứng dụng và các trường. Chọn một dòng chữ cho mã hàng để giữ số 0 đầu.
3. Nếu cần phê duyệt, thêm một hoặc hai bước, đặt tên theo nghiệp vụ như “Trưởng kho duyệt”.
4. Chọn **Kiểm tra và xem trước**, thử biểu mẫu. Chọn xác nhận rồi **Tạo ứng dụng**. Kiểm tra thất bại không tạo bảng; mất phản hồi thì kiểm tra danh sách trước khi gửi lại.
5. Chọn **Cấp quyền ứng dụng**. Chọn người đọc, người thêm/sửa/xóa và người duyệt từng bước, rồi lưu.
6. Mở ứng dụng, dùng tài khoản được cấp quyền nhập dữ liệu. Với ứng dụng độc lập, người duyệt mở phiếu trong danh sách của ứng dụng hoặc từ chuông thông báo. Với phần mở rộng Office, người duyệt dùng Hộp việc.

### Vị trí lưu dữ liệu

Với mã `ho_so_nhan_su`, trình tạo độc lập gọi `sinh_tao.tao_doc_lap`. PostgreSQL dựng bảng qua bộ sinh hiện có, chuyển bảng cùng kiểu enum và sequence vào schema `app_ho_so_nhan_su` trong cùng giao dịch. Xem trước sẽ hoàn tác giao dịch con. Khi tạo thành công, bảng thật là `app_ho_so_nhan_su.app__ho_so_nhan_su`. PostgREST đọc và ghi qua view `sinh_tao.app__ho_so_nhan_su` với quyền người gọi.

Đặc tả nằm ở `sinh_khung.standalone.spec`. Danh mục đọc các ứng dụng được phép mở qua `ung_dung_doc_lap`. Mỗi đường dẫn `/app/<mã>` sử dụng giao diện chung `apps/office/app/pages/app/[code].vue` với menu riêng. Các ứng dụng dùng chung client đăng nhập Office và dịch vụ Flowable. Cách này tạo dữ liệu cấu hình khi chạy. Ứng dụng cần mã nguồn, container và client Keycloak riêng có thể cài qua manifest như `apps/kho/app.yaml`.

Chọn mở rộng Office sẽ gọi `sinh_tao.tao`, tạo bảng `sinh.<mã>` và mở tại `/sinh/#/<mã>`. Hai chế độ có thể dùng cùng mã và được cấp quyền riêng.

Không cần AI, tải JSON hay đặt tệp vào repo. Phạm vi hiện tại là một bảng dữ liệu, tối đa 30 trường và hai bước duyệt. Nghiệp vụ có tồn kho theo giao dịch, nhiều bảng liên kết phức tạp, tính thuế hoặc tích hợp hóa đơn cần phát triển thêm; biểu mẫu không tự tạo các quy tắc đó.

## Cấp tài khoản

Quản trị mở **Ứng dụng → Cấp tài khoản** (`/quan-tri/tai-khoan`), nhập họ tên, tên đăng nhập, mật khẩu tạm và vai trò nền tảng. Mật khẩu tối thiểu 12 ký tự có chữ và số; người dùng đổi khi đăng nhập lần đầu. Tài khoản thuộc đúng đơn vị của quản trị đang đăng nhập; client không chọn đơn vị khác.

Danh tính lưu ở Keycloak, danh bạ đồng bộ về `core.users`. Mật khẩu không lưu ở bảng ứng dụng hoặc trả trong danh sách. Người duyệt kho có thể dùng vai trò nền tảng **Nhân viên**; quyền duyệt kho được chọn riêng, không cần cấp vai trò lãnh đạo phòng.

API cần service account đồng bộ danh bạ có quyền Keycloak `manage-users`. Trước khi đưa tính năng lên môi trường khác cần review quyền quản trị danh tính và quy trình vận hành.

## Quyền được kiểm ở đâu

- Ứng dụng mới mặc định có quyền riêng, quản trị phải cấp thành viên. Ứng dụng cũ giữ chế độ cũ cho tới khi quản trị xác nhận bật quyền riêng ở `/ung-dung/phan-quyen`.
- `sinh_khung.app_access` và `app_member` lưu phạm vi đơn vị, bảng, thành viên, quyền ghi và các bước được duyệt. Thay đổi quyền được ghi kiểm toán.
- RLS giữ cách ly đơn vị và thêm kiểm tra quyền ứng dụng. Trigger kiểm quyền ghi/duyệt, không tự duyệt, đúng bước và không sửa dữ liệu khi quyết định. Gọi API trực tiếp cũng phải qua các lớp này.
- Flowable dùng nhóm `a:<tenant>:<bảng>:<bước>` cho ứng dụng đã tách quyền. Đổi thành viên cập nhật cả phiên đang chờ; Hộp việc kiểm quyền hiện hành mỗi lần đọc. Thu hồi quyền không chờ token hết hạn để chặn dữ liệu ứng dụng.
- Lịch sử, sơ đồ từng yêu cầu đọc bằng token hiện tại; giám sát quy trình lọc các ứng dụng không được đọc.
- Tên bước chỉ là nhãn hiển thị, không thay thế việc gán người duyệt. Quản trị có quyền quản lý dữ liệu; muốn duyệt vẫn phải được gán đúng bước và không phải người tạo yêu cầu.

## Kiểm tra sau khi cài đặt

1. Áp dụng lần lượt ba migration `sinh_app_access`, `sinh_office_extensions` và `manual_standalone`. Cập nhật dịch vụ quy trình và hai giao diện Office, Sinh cùng phiên bản.
2. Tạo thử một ứng dụng độc lập và một phần mở rộng Office. Kiểm tra đường dẫn, bảng, menu và quyền của từng ứng dụng.
3. Cấp quyền nhập và duyệt cho hai người khác nhau. Tạo yêu cầu và kiểm tra người được phân công có thể mở đúng phiếu, người ngoài ứng dụng không thấy phiếu.
4. Thu hồi quyền duyệt khi yêu cầu đang chờ. Kiểm tra lại danh sách việc và quyền thao tác.
