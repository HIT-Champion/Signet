# Quản lý xuất nhập kho

Cài mô-đun từ thư mục gốc Signet bằng lệnh `python3 scripts/moc.py app install apps/kho/app.yaml`. Mở `/kho/` từ Danh mục ứng dụng sau khi cài thành công.

Ứng dụng dùng client Keycloak `app-kho`, container riêng và schema PostgreSQL `kho`. Cổng APISIX, dịch vụ đăng nhập, PostgreSQL và Hasura được dùng chung với nền tảng.

## Cấp quyền

Người vận hành thêm thành viên vào `kho.members` theo `tenant_id` và `user_id` của đơn vị. Mặc định thành viên chỉ đọc. Bật `can_write` để cho phép thêm hàng hóa và ghi phiếu. Cài đặt không tạo sẵn tài khoản, thành viên, hàng hóa hay giao dịch.

## Kiểm tra nghiệp vụ

1. Thêm mặt hàng, nhập một số lượng dương rồi kiểm tra số tồn và lịch sử.
2. Ghi phiếu xuất trong phạm vi tồn và kiểm tra số tồn giảm tương ứng.
3. Thử xuất quá tồn. Giao dịch phải bị từ chối và số tồn giữ nguyên.
4. Kiểm tra thành viên chỉ đọc và người ở đơn vị khác không thể ghi phiếu.

Hàm `kho.post_movement()` cập nhật tồn và ghi phiếu trong cùng giao dịch. Giao diện hiển thị 200 giao dịch gần nhất. API không cho sửa hay xóa phiếu đã ghi. Phiếu kho được ghi nhận trực tiếp, chưa có bước duyệt Flowable. Quyền của mô-đun cài qua manifest được quản lý riêng với các biểu mẫu tạo thủ công.
