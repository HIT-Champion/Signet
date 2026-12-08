# Đồng bộ tài khoản giữa các tab

Các tab Signet trong **cùng hồ sơ trình duyệt, origin, realm và client** theo tài khoản đăng nhập
mới nhất. Không dùng các tab chung hồ sơ để demo nhiều vai trò đồng thời; dùng hồ sơ trình duyệt
riêng cho mỗi vai trò. Cửa sổ ẩn danh chung một phiên có thể vẫn dùng chung cookie.

## Hành vi

- Đăng nhập thành công ở một tab: tab đang giữ cùng tài khoản giữ nguyên trang và bản nháp.
  Tab giữ tài khoản khác bỏ phiên cũ, tải lại document và xác thực qua SSO Keycloak.
  Danh tính/quyền lấy từ token do SSO cấp, không lấy từ tin nhắn giữa tab.
- Trang xác thực văn bản công khai và trạng thái hệ thống giữ nguyên, không bị chuyển vào SSO.
- Đăng xuất: tab khác bỏ phiên và ở trang công khai `/dang-nhap?session=changed`. Trang này tiếp tục nghe
  sự kiện đăng nhập để theo tài khoản tiếp theo, tránh tự SSO lại khi logout server chưa xong.
- Nếu gửi đăng xuất tới SSO thất bại, tab gửi báo chưa hoàn tất và cho thử đăng xuất lại,
  không dùng nút đăng nhập để âm thầm phục hồi cookie SSO còn sống.
  Tab khác đã nhận yêu cầu logout trước khi biết lỗi, nên vẫn hiện màn chờ thông thường;
  nếu người dùng bấm đăng nhập ở đó khi cookie SSO còn sống thì SSO có thể đăng nhập lại.
- Trước khi đổi phiên, giao diện cũ bị vô hiệu hóa và ẩn; bản nháp trình duyệt `moc-draft:*` và
  lịch sử chat cục bộ được xóa theo chính sách đăng xuất. Nội dung chưa lưu sẽ mất, không tự
  chuyển sang tài khoản khác. Dữ liệu đã lưu phía máy chủ giữ nguyên theo quyền người dùng.
- Tải lại document loại bỏ trạng thái trang và kết nối cũ. Request đã tới máy chủ có thể đã
  hoàn thành; đổi phiên không thu hồi hay hoàn tác nghiệp vụ đã gửi. Quyền thật vẫn kiểm ở BE.

## Cơ chế và giới hạn

`BroadcastChannel` và sự kiện `storage` truyền **chỉ** version, mã sự kiện, mã tab ngẫu nhiên,
loại đăng nhập/đăng xuất, thời điểm tăng dần và dấu so sánh tài khoản SHA-256 của issuer+subject.
Dấu này là định danh giả danh ổn định, chỉ dùng tránh phá nháp khi đăng nhập cùng tài khoản,
không cấp quyền và không phải token. Token vẫn ở `sessionStorage` của từng tab;
không đưa token, mật khẩu, subject thô, tên hoặc email vào thông điệp hay `localStorage`.

Revision được kiểm trước khi khôi phục/lấy token và khi focus, pageshow, visibilitychange.
Tab ngủ/đóng băng đồng bộ khi được trình duyệt chạy lại; không cam kết chạy ngay khi hệ điều hành
đã đình chỉ tab. Sự kiện trùng/cũ bị bỏ, callback theo phiên từ tab khác không phát lại login,
tránh vòng lặp. Nếu SSO trả một tài khoản khác dấu đang chờ, callback phát sự kiện cho tài khoản
thực tế; không bỏ sót đổi người trong lúc xác thực. Silent renew không phát sự kiện login;
lỗi mạng gia hạn không đăng xuất cả nhóm tab.

Khi cả BroadcastChannel và localStorage đều bị chặn, không thể đồng bộ liên tab; không chuyển
token sang nơi khác để khắc phục. Khác origin/hồ sơ trình duyệt không nhận sự kiện này, nhưng
chính sách SSO của Keycloak vẫn áp dụng cho phiên phía máy chủ.

## Kiểm thử

- `cd apps/office && npm test && npm run build`: luật validation, dấu tài khoản, chống trùng/thứ tự, bắt kịp
  revision và build production.
- `cd tests/e2e && npx playwright test session-sync-mocked.spec.ts`: kiểm UI với endpoint OIDC
  mô phỏng, đổi tài khoản, xóa nháp, logout/relogin, cách ly context, không vòng lặp, dự phòng
  storage và metadata không chứa credentials. Chạy trên FE đã build qua `MOC_PUBLIC_URL`.
- `npx playwright test session-sync.spec.ts`: chạy với stack và Keycloak seed thật, cần biến
  demo của bộ E2E hiện hành. Không dùng mật khẩu production trong kiểm thử.

Ca OIDC mô phỏng kiểm hành vi FE, không thay thế bằng chứng tích hợp SSO thật trong CI.
