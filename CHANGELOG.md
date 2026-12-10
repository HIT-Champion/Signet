# Lịch sử thay đổi

Mọi thay đổi đáng chú ý của Signet (trước 23/10/2026 tên là Mộc) được ghi lại trong tệp này.

Định dạng theo [Keep a Changelog 1.1.0](https://keepachangelog.com/vi/1.1.0/),
đánh phiên bản theo [Semantic Versioning 2.0.0](https://semver.org/lang/vi/).
Mỗi thay đổi một dòng, kèm số issue hoặc PR trên GitHub; chi tiết xem PR đó và tài liệu của tính năng.

## [Chưa phát hành]

### Đã sửa đổi

- Thu gọn menu ứng dụng sinh (có nút hiện lại mục phụ); Hộp việc hiển thị tên ứng dụng dễ đọc và cho xem nội dung yêu cầu trước khi duyệt bằng đúng quyền hiện tại (#697).

- Đóng gói tài nguyên giao diện ứng dụng sinh theo băm nội dung để tránh trộn CSS, module và bản dịch cũ sau nâng cấp (#695).

- Không gian ứng dụng `/sinh` dùng nhận diện xanh–trắng cùng Văn phòng điện tử, thanh điều hướng theo màn hình,
  biểu mẫu hai cột trên máy tính và một cột trên điện thoại; giữ nguyên dữ liệu, quyền và luồng duyệt (#693).
- Gỡ mục Sơ đồ cảm biến khỏi menu Văn phòng điện tử; giữ trang `/cam-bien` để truy cập trực tiếp khi quản trị bật
  dịch vụ cảm biến IoT (#691).

### Đã thêm

- Cho phép tạo thủ công ứng dụng độc lập với schema, đường dẫn và menu riêng hoặc mở rộng Văn phòng điện tử (#699).
- Quản trị đơn vị có thể cấp tài khoản và phân quyền đọc, ghi, duyệt từng bước theo ứng dụng (#699).
- Bổ sung mô-đun xuất nhập kho cài qua manifest, có danh mục hàng hóa, sổ giao dịch và kiểm tra số tồn (#699).

- Đồng bộ tài khoản và đăng xuất giữa các tab cùng hồ sơ trình duyệt; bỏ phiên, bản nháp cũ khi đổi tài khoản trước
  khi xác thực lại qua SSO, không chia sẻ token giữa tab (#668).
- Cảnh báo vận hành: quản trị đơn vị chọn người nhận, tắt tạm một cảnh báo cho riêng đơn vị mình rồi bật lại trên
  trang Cảnh báo vận hành; Alertmanager gửi lỗi hay dừng thì có cảnh báo riêng, không tắt được (#660).
- Bản cài đã chạy bản thử trước của #660 (tắt bằng lệnh tắt của Alertmanager): sau khi nâng cấp, người vận hành
  hết hạn các lệnh tắt có `createdBy` bắt đầu bằng `signet:` (`docs/van-hanh.md`, mục Cảnh báo) (#660).
- Quản trị đơn vị tự đặt mô hình AI cho đơn vị mình (endpoint chuẩn OpenAI, khóa, mô hình chọn từ danh sách); công tắc
  `MOC_ASK_UNIT_API` mặc định tắt (#658).
- Trang `/sinh`: xóa từng dòng (hỏi lại, luôn theo `id`), phân trang, lọc một cột theo giá trị, tìm trong các
  cột chữ; `make demo-sinh` chạy các thao tác đó qua cổng trong CI (#659).
- `moc app remove <tên> --purge-workflow` xóa hẳn quy trình, đơn, lịch sử của ứng dụng trong Flowable, dùng được cả
  với ứng dụng đã gỡ; gỡ không cờ vẫn chỉ tạm dừng, giữ lịch sử (#325).
- Trợ lý tạo ứng dụng hỏi từng bước như người tư vấn (lựa chọn bấm được), tìm ứng dụng đã có và thư viện mẫu, tự
  xem trước đề xuất kèm thẻ tóm tắt, thay đổi, danh sách và báo cáo với dữ liệu mẫu; nháp lưu ở máy chủ (#661).
- `sinh_tao.tao` nhận luật cột: giá trị mặc định, giới hạn số, ngày sau một ngày khác, chọn nhiều, liên kết sang bảng
  khác của cùng đơn vị; CSDL chặn dữ liệu sai, chú thích cột có dòng `luat:` cho trang (#663).
- Sửa, gỡ ứng dụng đã tạo từ mô tả qua `sinh_tao.sua`, `sinh_tao.xoa`, đọc lại đặc tả bằng `sinh_tao.dac_ta`; chỉ
  thay đổi an toàn với dữ liệu đã có, tối đa 20 lần sửa mỗi đơn vị trong 24 giờ (#662).
- Ứng dụng tạo từ mô tả có duyệt một, hai bước theo vai trong khung `sinh`: dòng mới chờ duyệt, người tạo không
  tự duyệt, dòng đã có kết quả chỉ quản trị đơn vị sửa được (#664).
- Trang `/sinh` vẽ ô theo luật cột: chọn nhiều, giới hạn số, mặc định, ngày sau một ngày khác, ô chọn dòng liên kết
  hiện tên (#663).
- Trang `/sinh` có nút Duyệt, Từ chối kèm ý kiến cho đúng vai, nhãn trạng thái từng dòng và lọc "Chờ tôi duyệt" (#664).
- Trợ lý tạo ứng dụng đề xuất luật cột (mặc định, giới hạn số, luật ngày, chọn nhiều, liên kết) và ghi chúng bằng lời
  thường trong tóm tắt, thay đổi, dữ liệu mẫu (#663).
- Trợ lý tạo ứng dụng dùng duyệt một, hai bước thật thay cho ô "Tình trạng duyệt" tự làm; mẫu mượn phòng, công tác, đề
  tài NCKH có duyệt (#664).
- Duyệt dòng của ứng dụng tạo từ mô tả chạy trên quy trình Flowable: việc vào "Việc của tôi", báo người có vai của
  bước, lịch sử duyệt trên `/sinh`, phiên hiện ở Giám sát quy trình (#664).
- Trợ lý và trang Tạo ứng dụng sửa, gỡ ứng dụng đơn vị đã tạo: đọc bản đang chạy, xem trước rồi lưu bản sửa, gỡ
  sau khi gõ đúng tên ứng dụng (#662).
- Trang Tạo ứng dụng thành khung trò chuyện: chip mẫu, cột nháp và ứng dụng đã tạo, ngăn Xem trước có sơ đồ
  duyệt, hộp xác nhận khi tạo, lưu, gỡ (#661).
- Giám sát quy trình liệt kê quy trình của đơn vị kèm số phiên đang chạy, mỗi quy trình một sơ đồ; bấm phiên
  thì tô nhánh đã rẽ và bước đang chờ; quản trị đơn vị được xem (#603).
- Mô hình riêng của đơn vị: sổ kiểm toán ghi cùng giao dịch với cấu hình, client cũ đóng sau khi lượt đang chạy
  xong, chặn IPv4 nội bộ qua NAT64, màn Sổ kiểm toán hiện `model_host` của câu trả lời (#658).
- Văn phòng bỏ phụ đề, đoạn giải thích dưới tiêu đề trang; gợi ý dài rút còn một câu, bỏ chữ nội bộ ("tác tử",
  `make seed`, `moc app install`, Flowable) khỏi màn hình (#661).
- Nhật ký `ai.unit_endpoint_failed` ghi vì sao endpoint mô hình của đơn vị hỏng (host, mã, câu báo; không có khóa);
  alertmanager ghi được silences, nflog trên tmpfs (trước đó báo `permission denied` mỗi 15 phút) (#658).
- Văn bản đi có hạn giải quyết: người soạn đặt, đổi, bỏ tới lúc trình (không trước hôm nay); Hộp việc hiện hạn ở
  mọi bước; dự thảo quá hạn vẫn cấp số, phát hành được (#687).

## [1.6.0] - 2026-12-07

Tạo ứng dụng sinh từ lời mô tả: quản trị đơn vị trao đổi yêu cầu với trợ lý, xem trước đúng biểu mẫu `/sinh`, kiểm
lại đặc tả rồi xác nhận; khung CSDL tạo bảng, báo cáo, mẫu in (QĐ-015). Công tắc mặc định tắt, hạn mức mỗi đơn vị
trong 24 giờ. Cổng đợi trợ lý tới 100 giây, WAF không chặn nhầm lời trò chuyện, mô tả, mẫu in. Giám sát quy trình
bỏ phản hồi cũ khi đổi bộ lọc; vá lỗ hổng phụ thuộc npm. Nâng tại chỗ từ `v1.5.0` bằng `scripts/nang_cap.sh nang`;
migration mới thêm schema `sinh_tao`, bảng và hàm trong `sinh_khung`, giữ tên `sinh_tao` khỏi ứng dụng cài thêm (ràng
buộc `core.apps.apps_schema_name_check`); không có khóa môi trường mới.

### Đã thêm
- Giao diện tạo ứng dụng từ mô tả cho quản trị đơn vị: trao đổi yêu cầu, xem trước đúng biểu mẫu `/sinh`, kiểm lại
  đặc tả và xác nhận tạo; xử lý hủy chờ, hạn mức, công tắc tắt và kết quả tạo không xác định (#637).
- Tạo ứng dụng sinh từ lời mô tả: trợ lý tư vấn đề xuất đặc tả (`POST /api/sinh/tu-van`), `POST /rest/v1/rpc/tao`
  (chỉ quản trị đơn vị) kiểm, xem trước rồi tạo bảng, báo cáo, mẫu in qua khung; công tắc mặc định tắt, hạn mức
  mỗi đơn vị trong 24 giờ (#637).
- CI: màn log tập trung đỏ thì in chẩn đoán (dòng mang mã trong `docker logs` và trong Parseable, kết nối driver
  fluentd ↔ Vector, lỗi fluent của dockerd, tra lại sau 2 phút); thời gian chờ của màn giữ nguyên (#630).

### Đã sửa lỗi
- WAF không chặn mọi trang khi trình duyệt có cookie PostHog của một trang khác cùng tên miền cha (#655).
- Cổng đợi `svc-files` 100 giây thay vì 60 cho lượt tư vấn tạo ứng dụng tới 85 giây; WAF không chặn nhầm lượt trò
  chuyện, lời mô tả, mẫu in của trợ lý tạo ứng dụng (#649).
- Giám sát quy trình: bỏ phản hồi cũ khi đổi bộ lọc, trang hoặc phiên; tải ngay chi tiết vừa chọn (#631).
- Ghi giấy phép BSD-2-Clause của IETF Trust cho phần kiểm Ed25519 viết lại từ RFC 8032 §6 trong
  `scripts/anchor_sig.py`, kể trong NOTICE; `.gitignore`, `.dockerignore`, `.editorconfig` ghi giấy phép ngay trong tệp
  (#624).

### Bảo mật
- Vá tar, glob, minimatch, ws trong khóa npm của `apps/office`; gỡ bốn mục miễn quét OSV không còn cần (#639).
- Trang tài liệu (`website/`): vá `websocket-driver`, `ws`, `http-proxy-middleware`, `terser` của máy chủ xem thử
  Docusaurus (#640).
- Vá vue-i18n, minimatch, cross-spawn trong khóa npm của `apps/office`; cross-spawn, dompurify của trang tài liệu
  (`website/`) (#643).

## [1.5.0] - 2026-12-01

Bản nộp chấm. Ứng dụng sinh từ bảng: tạo bảng trong Supabase Studio, PostgREST sinh API, trang `/sinh` dựng danh
sách, biểu mẫu từ mô tả API; báo cáo, mẫu in khai báo bằng dữ liệu, không viết mã; mọi bảng trong schema `sinh` có
cột đơn vị, RLS, sổ kiểm toán. Quy trình của ứng dụng cài thêm có timer, điều kiện so số và ngày, hủy đơn, tệp đính
kèm; thêm ứng dụng Đổi, bù lịch giảng. Sơ đồ BPMN của từng văn bản và trang Giám sát quy trình cho lãnh đạo. Image
của đội lên GHCR kèm SBOM, provenance. Vá các lỗ hổng phụ thuộc công bố 10/11–01/12 (#619). Nâng tại chỗ từ
`v1.4.0` bằng `scripts/nang_cap.sh nang`; khóa mới của Studio, PostgREST tự thêm vào tệp môi trường.

### Đã thêm
- Cổng `/rest/v1` tới PostgREST cho ứng dụng sinh từ bảng, cần token; dòng "API dữ liệu" trên trang trạng thái (#561).
- WAF cho `PATCH`, `DELETE` trên `/rest/v1/<bảng>` để sửa, xóa dòng qua PostgREST (luật 10090, #567).
- WAF chặn `PATCH`, `DELETE` không có bộ lọc trên `/rest/v1/<bảng>` (luật 10091, 10092, #588).
- Ứng dụng ngành Đổi, bù lịch giảng (`apps/lich-giang`): giảng viên đề nghị đổi lịch, dạy bù; trưởng bộ môn rồi lãnh
  đạo khoa duyệt; cắm bằng `moc app install` (#482).
- Trợ lý hỏi đáp nhúng được qua API ngoài chuẩn OpenAI (cả Azure AI Foundry) bằng `MOC_EMBED_API=openai`; mặc định
  vẫn Ollama (#498).
- Trang Hỏi đáp có lịch sử trò chuyện: nhiều cuộc, lưu trong trình duyệt theo tài khoản, đăng xuất là xóa (#504).
- Việc cần duyệt của ứng dụng ngành có tên người gửi đề nghị (`initiatorName`) (#506).
- Điều hành: ô Quá hạn mở tab Quá hạn mới của Văn bản đến; chọn kỳ 3, 6, 12, 24 tháng cho số liệu theo tháng (#529).
- Cổng xác thực `/api/verify` trả JSON-LD cho văn bản hợp lệ: `@id` là URL in trong mã QR, từ vựng Dublin Core Terms
  và schema.org (#540).
- Điều hành: chốt kỳ số liệu theo tháng, bản chép không sửa, xóa được, mã băm vào sổ kiểm toán (#542).
- Khung CSDL cho ứng dụng sinh từ Supabase Studio: bảng trong schema `sinh` tự có cột đơn vị, RLS, sổ kiểm toán;
  lệnh gỡ bảo vệ bị hủy; sao lưu tạo lại vai trò mới (#562).
- Dịch vụ PostgREST (`rest`) phục vụ schema `sinh`; Supabase Studio, postgres-meta ở profile `studio`, chỉ nghe
  127.0.0.1; `make seed` tạo bảng mẫu "Quản lý yêu cầu" (#566).
- `make up` trên bản mã nguồn có từ trước tự thêm khóa của Studio, PostgREST còn thiếu, không in giá trị; `rest` dựng
  lại khi đổi khóa (#573).
- Phả hệ dữ liệu có lượt nạp nguồn công khai: tệp đối chiếu manifest trên máy chủ, mỗi lượt là một run OpenLineage,
  trang Phả hệ có mục riêng (#445).
- CI kiểm `/rest/v1` và khung schema `sinh` trên hệ thống dựng thật (WAF bật, token Keycloak của hai đơn vị, bảng tạo
  qua Studio); OpenAPI thật và RAM lên artifact (#567).
- Ứng dụng sinh từ bảng (`apps/sinh`): menu, danh sách, biểu mẫu thêm và sửa dựng từ mô tả API mà PostgREST sinh cho
  bảng trong schema `sinh`; thêm cột trong Studio thì ô nhập hiện ngay, không sửa mã (#560).
- Nền báo cáo động cho ứng dụng sinh: bảng khai báo `sinh.bao_cao` ("Báo cáo" trên `/sinh`), hàm gộp `count()`,
  `sum()`, `avg()` của PostgREST (WAF cho qua bằng luật 10093), truy vấn của người dùng dừng sau 5 giây (#589).
- Nền mẫu in cho ứng dụng sinh: bảng `sinh.mau_in` ("Mẫu in" trên `/sinh`, văn bản thuần có chỗ trống
  `{{ten_cot}}`, ô nhập nhiều dòng), svc-files in một dòng ra PDF A4 bằng token người dùng
  (`/api/sinh/<bảng>/<id>/pdf`) (#594, #601).
- Nút In trên mỗi dòng của `/sinh` khi bảng có mẫu in (nhiều mẫu thì chọn theo tên); PDF tải về, lỗi báo bằng chữ
  (#586).
- Trang báo cáo trong `/sinh`: mỗi khai báo ở bảng Báo cáo có nút xem, ra bảng số và biểu đồ cột hay tròn vẽ bằng
  CSS; gộp theo tháng khi nhóm theo cột ngày, kiểm khai báo trước khi gửi truy vấn (#587).
- Action `documentProcess`: sơ đồ BPMN quy trình của văn bản kèm bước đã qua, đang chờ; hai quy trình lõi có tọa độ
  vẽ (#603).
- Trang văn bản có mục "Sơ đồ quy trình": sơ đồ BPMN của văn bản vẽ bằng SVG, bước đã qua, đang chờ, timer quá hạn
  đã bắn, kèm danh sách bước dạng chữ (#603).
- `/sinh` dựng ô theo kiểu cột: `text` nhiều dòng, `timestamp` chọn ngày giờ, `json` có kiểm cú pháp, mảng enum nhiều
  ô đánh dấu, mảng khác chỉ đọc (#303).
- `/sinh` có nhãn hai thứ tiếng: dòng `en: …` trong `COMMENT ON COLUMN`, `COMMENT ON TABLE` là nhãn tiếng Anh (#303).
- Phát hành đẩy image của đội lên GHCR (`ghcr.io/hit-champion/signet/<tên>:X.Y.Z`) kèm SBOM và provenance, song song
  với gói nguồn; `make up` vẫn dựng từ mã nguồn (#344).
- Quy trình của ứng dụng cài thêm có timer quá hạn gắn vào bước duyệt (`timeDuration` hằng PT1M–P365D) và điều kiện
  so lớn nhỏ trên trường số, trường ngày của form; lõi kiểm kiểu trường lúc cài, từ chối timer chuyển việc qua lại
  không dừng (#325).
- Đơn nghỉ phép có trường "Số ngày làm việc nghỉ": quá 3 ngày thì thêm bước Hiệu trưởng duyệt, trưởng phòng để quá 2
  ngày thì đơn chuyển lên Hiệu trưởng (#325).
- API quy trình của ứng dụng: người gửi hủy đơn còn chờ duyệt (`DELETE /api/workflow/<ứng dụng>/processes/<id>`, WAF
  luật 10099); "Đơn của tôi" chia trang bằng `limit`, `offset` và có `cancelled` (#325).
- Đơn nghỉ phép: nút Hủy đơn ở "Đơn của tôi" cho đơn đang chờ duyệt, hỏi lại trước khi hủy; đơn đã hủy ghi "Đã hủy"
  (#325).
- "Đơn của tôi" tải 50 đơn mỗi lần, nút "Xem thêm đơn cũ hơn" tải tiếp (#325).
- Form của ứng dụng có trường tệp đính kèm (`x-moc-file`: PDF, JPEG, PNG, tối đa 20 MB); người gửi đơn và người có
  việc trong đơn tải tệp qua `/api/workflow/<ứng dụng>/processes/<đơn>/files/<tệp>` (#325).
- Form dựng từ schema có ô chọn tệp cho trường `x-moc-file`: kiểm loại, cỡ rồi tải lên `/api/files`; Đơn nghỉ phép có
  "Giấy tờ kèm theo", người gửi và người duyệt tải tệp về được từ thẻ đơn (#325).
- Action `processInstances`, `processInstance` cho lãnh đạo: mọi phiên Flowable của đơn vị kèm bản deploy, bước
  đang chờ, sơ đồ vẽ từ BPMN đã deploy và các bước theo thời gian, cho trang Giám sát quy trình (#603).
- Trang Giám sát quy trình (`/quy-trinh`) cho lãnh đạo: các phiên đang chạy, đã xong, bấm một phiên xem sơ đồ và các
  bước; tự làm mới 15 giây, phiên đang mở 5 giây (#603).
- Màn demo Giám sát quy trình (một đơn, một phiên, hai bản deploy) trong `docs/demo-script.md`, câu 22 của hỏi đáp
  hội đồng, bản 2 của quy trình Đơn nghỉ phép chỉ để demo (#603).

### Đã sửa đổi
- Đơn vị mẫu đổi tên: Trường Công nghệ thông tin và Truyền thông (tên ngắn Trường CNTT & TT), Trường Kinh tế; người
  ký là Hiệu trưởng. Đơn vị có thêm tên ngắn `short_name` cho chỗ hẹp, đặt bằng `moc tenant create --short-name` (#466).
- Trang đăng nhập: logo nổi bật hơn, bố cục mềm và cân đối hơn, vừa màn hình điện thoại và laptop (#480).
- Trợ lý hỏi đáp: lúc chờ tìm và chờ soạn câu trả lời hiện logo Signet chuyển động thay vòng xoay (#499).
- Trợ lý hỏi đáp: mọi câu trả lời do mô hình viết, kể cả đếm văn bản, việc của tôi, câu ngoài phạm vi, không tìm
  thấy và "tôi vừa hỏi gì?"; bỏ các dòng phụ, dòng chờ nói đúng bước đang làm (#503).
- Trợ lý hỏi đáp tóm tắt được văn bản đang hỏi ("Tóm tắt nội dung văn bản này") thay vì báo không tìm thấy (#503).
- Trợ lý hỏi đáp: câu hỏi nêu đúng số ký hiệu một văn bản (Nghị định 168/2024/NĐ-CP) được hỏi trong văn bản đó,
  hết báo "không tìm thấy" khi hỏi cả kho (#503).
- Đổi, bù lịch giảng: màu, phông như Văn phòng điện tử; form hai cột trên màn rộng; thẻ đề nghị có tiêu đề, ý kiến
  các cấp tách khối riêng (#505).
- Thẻ việc cần duyệt của Đổi, bù lịch giảng và Đơn nghỉ phép ghi tên người gửi đề nghị (#506).
- Thanh trên của Văn phòng điện tử hiện tên ngắn của đơn vị (Trường CNTT & TT) nếu có, rê chuột thấy tên đầy đủ (#466).
- Đổi, bù lịch giảng gọi cấp duyệt thứ hai là lãnh đạo đơn vị như Văn phòng điện tử, thay cho lãnh đạo khoa (#537).

### Đã sửa lỗi
- WAF không còn chặn đường dẫn `http://<IP>`, câu "File …?" ở Cơ quan ban hành, Nơi nhận (luật 10094, 10095, #260).
- Tải lên không còn chờ lúc ClamAV nạp lại chữ ký: clamd nạp song song, RAM lên khoảng 1,9 GiB trong khoảng 10 giây
  (#288).
- Nâng cấp máy có dữ liệu thật không còn tự lùi vì smoke cần tài khoản mẫu: bỏ smoke khi tắt client `moc-cli`, chọn
  tay bằng `MOC_NANG_CAP_SMOKE` (#491).
- Thanh bên không cắt mục đang chọn; lịch hạn vừa khung laptop khi phóng to hoặc mở menu (#465).
- `make release` ký thẻ phát hành khi người phát hành có khóa ký, ký lỗi thì dừng; thẻ không ký bằng khóa SSH
  (không có khóa, khóa GPG) thì báo rõ máy chủ kiểm chữ ký sẽ không nhận (#492, #514).
- Chữ ký số mang tên mới khi đơn vị đổi tên: svc-files xoay khóa ký, xin chứng thư mới; văn bản ký trước vẫn kiểm đúng
  (#520).
- Trợ lý hỏi đáp nhận ra câu chào, câu hỏi "giúp gì cho tôi" và trả lời giới thiệu cho câu ngắn không rõ ý thay
  vì "không tìm thấy văn bản"; lời chào do mô hình viết trong phạm vi trợ lý, hiện như tin nhắn; trang Hỏi đáp chờ
  câu trả lời mô hình tổng hợp thay vì hiện câu trích trước, mô hình thấy các đoạn tìm được không trả lời câu hỏi thì
  báo không tìm thấy (#496).
- Trợ lý hỏi đáp dùng mô hình chọn loại câu hỏi và hiểu câu nối tiếp trước khi tìm, bộ quy tắc chỉ còn là dự phòng (#496).
- Trang Danh mục ứng dụng không còn đứng ở "Đang tải…" khi máy chủ chưa cài wiki nội bộ (#496).
- Trang Xác thực văn bản và Trạng thái hệ thống có nút về trang chủ; logo ở thanh trên cũng về trang chủ (#494).
- Trình dựng form: khung khai báo `app.yaml`, nội dung tệp và dữ liệu xem trước cuộn được bằng bàn phím (#516).
- Quy tắc ứng xử (`CODE_OF_CONDUCT.md`, phỏng theo Contributor Covenant) khai đúng giấy phép CC BY 4.0 trong REUSE
  thay vì Apache-2.0 (#528).
- Lùi bản (`nang_cap.sh lui`) không còn trượt smoke vì Prometheus còn giữ thành phần của bản mới 5 phút: dừng
  `svc-files` một lượt thu trước khi dừng trang; smoke chỉ so chuỗi vừa thu (#576).
- Tải tệp không còn trả 503 trên máy ít đĩa: SeaweedFS mở mỗi collection 1 volume thay vì 7, nên kho lưu lạnh không
  lấy hết ô của kho tệp (#579).
- Dữ liệu mẫu, tài liệu ghi đúng tên cơ quan chủ quản "Đại học Công nghiệp Hà Nội" (#635).

### Bảo mật
- Nâng opentelemetry 1.45.2 trong `svc-files`, `svc-workflow` (GHSA-mf5v-w3w3-f6cg); nâng nuxt 4.6.4, node-forge
  1.4.3, cross-spawn 7.1.0 cho `apps/office` và trang tài liệu (#619).

## [1.4.0] - 2026-10-31

Bản online tự nâng khi có bản phát hành trên `main`: reconciler theo thẻ `vX.Y.Z` mới nhất, nâng bằng
`scripts/nang_cap.sh` (sao lưu, kiểm), lỗi sau khi sao lưu thì tự lùi về bản trước; tắt mặc định. Vá bảy cảnh báo bảo
mật của pypdf công bố 30/10. Nâng tại chỗ từ `v1.3.0` bằng `scripts/nang_cap.sh nang`.

### Đã thêm
- Bản thật tự nâng khi có bản phát hành trên `main`: sao lưu, kiểm, lỗi thì tự lùi (`MOC_GITOPS_FOLLOW=release`, #344).

### Bảo mật
- Nâng pypdf 6.21.4 trong `svc-files` (bảy GHSA: PDF dị dạng làm treo, ngốn bộ nhớ); nâng nuxt, node-forge, joi (#461).

## [1.3.0] - 2026-10-30

Bản cho vòng trường 01/11. Hai nguồn dữ liệu công khai có bản chụp trong repo, trang Trạng thái báo tuổi dữ liệu:
thông tư của Bộ GD&ĐT về giáo dục đại học từ Công báo (nạp thành văn bản đến) và lịch nghỉ lễ, Tết chính thức cho hạn
gợi ý giao việc. Trợ lý hỏi đáp tự giới thiệu, chỉ cách dùng theo hướng dẫn sử dụng, từ chối câu ngoài phạm vi, hiểu câu
nối tiếp, đếm việc và văn bản của chính người hỏi; tùy chọn viết câu trả lời qua API ngoài chuẩn OpenAI. Thêm cảnh báo
vận hành qua Alertmanager vào chuông của quản trị đơn vị, tự động hóa Node-RED và wiki nội bộ DokuWiki (đăng nhập
Keycloak, tắt mặc định), truy vết phân tán Jaeger (profile `trace`), kênh SMS, Zalo; tiếng Anh cho sổ đăng ký, văn bản
đi và Đơn nghỉ phép; trang Dựng form cho quản trị; hướng dẫn vận hành tiếng Anh. Log tập trung thu cả Meilisearch; bộ
che thông tin cá nhân bắt cả số di động viết liền sau `ĐT`, `SĐT`.
Nâng tại chỗ từ `v1.2.1`, rồi nạp nguồn công khai bằng `python3 scripts/moc.py du-lieu-mo nap`; bản cài cũ còn đặt
`MOC_TRUSTED_PROXY` là một dải cố định thì đổi tay sang `auto` (#211).

### Đã thêm
- Truy vết phân tán bằng Jaeger qua APISIX, svc-files, svc-workflow (profile `trace`, tắt mặc định) (#364).
- Kênh thông báo SMS, Zalo tắt mặc định; mỗi người tự bật ở cuối chuông thông báo, quản trị nhập số điện thoại (#365).
- Cảnh báo của Prometheus qua Alertmanager thành thông báo ở chuông (và kênh ngoài) của quản trị đơn vị (#284).
- Wiki nội bộ DokuWiki ở `/wiki/` (profile `wiki`, tắt mặc định): đăng nhập Keycloak, mỗi đơn vị một không gian (#367).
- Sổ đăng ký văn bản đến, đi xem và in bằng tiếng Anh khi người in chọn giao diện tiếng Anh (#398).
- Dữ liệu công khai: 4 thông tư Bộ GD&ĐT từ Công báo, nạp khi `make seed`; trang trạng thái báo tuổi dữ liệu (#424).
- Trang Dựng form cho quản trị đơn vị: khai trường, xem trước, tải tệp JSON Schema cho form của ứng dụng (#303).
- Văn bản đi bằng tiếng Anh: người soạn chọn ngôn ngữ, PDF giữ thể thức NĐ 30 với phần cố định tiếng Anh (#398).
- Giao diện tiếng Anh cho Đơn nghỉ phép, cả form dựng từ JSON Schema, chung ngôn ngữ với Văn phòng điện tử (#398).
- Tự động hóa Node-RED ở `/tu-dong/` (profile `tu-dong`, tắt mặc định): đăng nhập Keycloak, chỉ người vận hành (#366).
- Robot của đơn vị cho flow Node-RED gọi API, hai flow mẫu: văn bản sắp hạn lúc 07:00, văn bản Hỏa tốc (#366).
- Hướng dẫn vận hành bằng tiếng Anh `docs/van-hanh.en.md`; README.en.md trỏ sang bản này (#59).
- Nhãn "Nguồn công khai" trên trang văn bản nạp từ nguồn mở; trang Trạng thái liệt kê nguồn và tuổi dữ liệu (#426).
- Trang Hỏi đáp: gợi ý theo loại câu, câu nối tiếp, dòng "Đã hiểu là…", nói rõ trợ lý trả lời được gì (#422).
- Trợ lý hỏi đáp viết câu trả lời qua API ngoài chuẩn OpenAI (`MOC_ASK_API=openai`, tắt mặc định), khóa qua két (#430).
- Nguồn công khai B: lịch nghỉ lễ, Tết, nghỉ bù chính thức 2026–2027 cho hạn gợi ý giao việc, có bản chụp (#427).
- Trợ lý hỏi đáp tự giới thiệu, chỉ cách dùng theo hướng dẫn, từ chối câu ngoài phạm vi, ghép câu nối tiếp (#423).
- Trợ lý hỏi đáp đếm việc trong Hộp việc và số văn bản bằng quyền người hỏi, không qua mô hình (#441).
- Bộ câu đánh giá trợ lý thêm 3 câu trên thông tư thật của nguồn công khai A, đo riêng (loại `cong_khai`) (#446).

### Đã sửa đổi
- Log tập trung thu cả Meilisearch: nhật ký JSON, Vector che chuỗi truy vấn, lời lỗi, giá trị trích (#395).
- Sơ đồ kiến trúc ở README, `docs/architecture.md` vẽ lại theo lõi hiện tại, thêm kênh ngoài, Node-RED, DokuWiki (#374).
- Job "Bản online" chạy ngay sau Release đợi tối đa 60 phút cho bản online nâng xong rồi mới kiểm (#344).

### Đã sửa lỗi
- Tài liệu lệch mã: số dịch vụ, số test, màn demo không chạy trên bản online, ROADMAP sau `v1.2.1` (#379).
- Sự kiện `office.document.received` nay được ghi khi văn thư thêm văn bản đến, ứng dụng nghe nó mới nhận được (#381).
- Bản cài có `scripts/demo_tat_van_phong.py`; màn cắm ứng dụng trong bản cài dừng trước khi gỡ ứng dụng (#376).
- Tệp OpenLineage tải từ trang Phả hệ số liệu ghi `producer` là repo Signet, không còn tên repo cũ (#376).
- `moc app install` báo lỗi rõ với tệp form sai kiểu hay lồng quá 32 tầng (cả qua `$ref`), không còn lỗi 500 (#386).
- Smoke không còn trượt bước hỏi đáp ngay sau khi nâng cấp hay trên bản cài tìm theo nghĩa (#360).
- Bật giảm chuyển động thì thông báo, dòng hộp việc, popover hiện ngay, không qua khung trong suốt (#391).
- `make demo-it-ot` không còn đỏ khi lịch sử đo của broker mới có một lần đo (#432).
- `moc app install` từ chối form có trường trùng từ khóa của biểu thức BPMN (`le`, `not`, `or`…) (#405).
- Tin realtime có đường dẫn là liên kết có tên với trình đọc màn hình, không còn bị axe báo `link-name` (#407).
- `release.sh` chạy được trên macOS: không có `sha256sum` thì dùng `shasum -a 256`, thiếu cả hai thì dừng sớm (#57).
- Grafana lên trong vài giây trên đĩa ghi chậm (WSL2), không còn quá hạn healthcheck: CSDL SQLite để trong RAM (#417).
- Trợ lý hỏi đáp từ chối câu hỏi kho không có thay vì trả câu trích lạc đề; `make do-hoi-dap` đỏ khi xảy ra lại (#448).

### Bảo mật
- `MOC_TRUSTED_PROXY=auto`: APISIX chỉ tin mạng `moc`, không tin container ở mạng `apps`; bản cài cũ đổi tay (#211).
- Cảnh báo `deepmerge` chưa có bản vá (GHSA-gcqx-w48m-w2h4) ghi bỏ qua có hạn: gói chỉ chạy lúc dựng (#387).
- Bộ che thông tin cá nhân che cả số di động viết liền sau `ĐT`, `SĐT`, `DĐ`, `Tel`, `Phone` (`ĐT0912…`) (#58).
- `vue-i18n` 11.4.14 vá GHSA-83rm-6c8r-g728 và GHSA-8rc2-428q-7ww3 của bản 11.4.13 trong Văn phòng điện tử (#421).

## [1.2.1] - 2026-10-28

Bản vá đúng bản đang chạy online: giao diện Lịch hạn (hộp việc xếp theo ngày hạn) cho Văn phòng điện tử, trang đăng
nhập, P.A.R.A, Bảng tin, và hướng dẫn sử dụng theo vai trò có ảnh chụp các màn chính. Không thêm tính năng, không đổi
API hay biến cấu hình; nâng tại chỗ từ `v1.2.0`.

### Đã sửa đổi
- Giao diện "Lịch hạn" cho Văn phòng điện tử, trang đăng nhập, P.A.R.A, Bảng tin: hộp việc xếp theo ngày hạn (#291).
- Hướng dẫn sử dụng theo vai trò khớp giao diện Lịch hạn, có ảnh chụp các màn chính (#308).

## [1.2.0] - 2026-10-27

Bản cho vòng trường 01/11. Quy trình thành dịch vụ của lõi: ứng dụng khai BPMN và form JSON Schema trong manifest, có
ứng dụng mẫu Đơn nghỉ phép chỉ dùng lõi; Văn phòng điện tử tách khỏi lõi sau một cờ. Giao diện Liền mạch, kiểm trợ năng
WCAG 2.2 AA và song ngữ; OCR bản scan, hỏi đáp trong một văn bản, thống kê kho lạnh bằng DuckDB. Vận hành: kiểm bản
online qua HTTPS mỗi ngày, kịch bản nâng cấp có lùi bản, bản dev tự theo `develop`; trang tài liệu trên GitHub Pages.

### Đã thêm
- Bản dev theo `develop` tại signet-dev.htechcs.com; job kiểm hằng ngày đòi đúng commit đầu `develop` (#344).
- Quy trình là dịch vụ của lõi: ứng dụng khai BPMN và form JSON Schema trong manifest, gọi API `/api/workflow/<tên>/…`;
  `moc app install` kiểm chặt gói, cài lỗi thì lùi bản trước, gỡ giữ lịch sử đơn (#301, #320, #323, #327, #330–#333).
- Ứng dụng mẫu Đơn nghỉ phép, chỉ có quy trình và form trên lõi: nhân viên gửi, trưởng phòng duyệt (#301, #303, #312).
- Trang Điều hành thống kê văn bản đã nộp lưu trong kho lạnh bằng DuckDB, kiểm băm từng gói (F3.8, #304, #313).
- Hạn gợi ý khi giao việc tránh cả ngày lễ, không chỉ cuối tuần; người vận hành khai thêm ngày nghỉ (F4.3, #280, #281).
- Cảnh báo Prometheus cho cổng API và từng thành phần, kể cả khi không có lưu lượng (F3.13, #255, #257, #274, #275).
- Kiểm HTTPS (F1.9): job kiểm bản online mỗi ngày (chứng chỉ, chuyển hướng, Keycloak sau proxy, header bảo mật); phần CI
  `https` dựng hệ thống sau proxy TLS, F1.9 lên Hoàn thiện (#197, #199, #261, #262, #269, #270).
- Bản scan PDF tìm được theo nội dung: OCR các trang đầu bằng Tesseract cho tìm kiếm và hỏi đáp (#253, #254, #256).
- Hỏi đáp trong một văn bản; nguồn trích mở PDF đúng trang; câu có số ký hiệu ưu tiên từ khóa (F4.2, #151, #152).
- Bản phát hành tự kiểm gói trước khi đăng: chặn bí mật, tài liệu nội bộ, tệp lớn; kiểm giấy phép (#153, #154).
- Trang đăng nhập Keycloak mang thương hiệu Signet; bản cài cũ bật bằng `moc.py realm theme` (#164, #165).
- Trang Danh mục ứng dụng (`/ung-dung`): tên, phiên bản, lúc cài; lãnh đạo, quản trị thấy băm manifest (#166, #167).
- Mốc neo sổ kiểm toán ký Ed25519, công khai bằng `moc audit anchor --publish` cho người ngoài tự kiểm (#56, #158).
- Tự chẩn đoán H-P-D-I thêm hình dạng theo bốn nguyên mẫu của giáo trình DX-OS, cảnh báo "rác vào, rác ra" (#168, #169).
- Cờ chất lượng số liệu (Đạt, Cảnh báo, Trượt) trên trang Điều hành và Phả hệ số liệu (F3.9, F3.11, #170, #177).
- Sơ đồ cảm biến kho (`/cam-bien`): phòng tô màu theo số đo mới nhất, kèm cờ chất lượng dữ liệu OT (F3.10, #181, #183).
- Kịch bản nâng cấp `nang_cap.sh`: nâng, lùi về bản cũ, nâng két, kiểm; CI tập nâng cấp rồi lùi (#182, #185).
- Kiểm song ngữ: e2e giao diện tiếng Anh, test đòi mọi chữ qua bảng dịch; hướng dẫn dịch (F2.9, #200, #201, #267, #268).
- Giao diện Liền mạch cho Văn phòng điện tử và trang đăng nhập: logo, phông tự phục vụ, thanh bên thu thành dải biểu
  tượng, hộp việc tách nhóm "Cần chú ý", chuyển động ngắn tắt được; e2e kiểm phông, ảnh (#116, #196, #214, #215).
- Log tập trung thu thêm Hasura, Keycloak, PostgreSQL, mỗi dịch vụ có luật che thông tin cá nhân (F3.14, #202, #209).
- Hướng dẫn cài khi không kéo được image từ Docker Hub: dùng mirror `mirror.gcr.io` (#219, #221).
- Trang văn bản giữ ngữ cảnh việc: "Về hộp việc" giữ bộ lọc, khung "Yêu cầu được giao", không gửi hai lần (#235, #236).
- e2e quét trợ năng bằng axe (WCAG 2.2 AA) trên các trang chính và Bảng tin (#246, #247, #250, #263, #264, #272).
- Tài liệu mới: trang xem nhanh `docs/README.md` (tự kiểm PoF đủ 24/24), thuật ngữ, hướng dẫn sử dụng theo vai trò,
  trang API REST sinh từ OpenAPI (#307, #308, #309, #319, #340, #341, #343).
- Trang Tài liệu API `/tai-lieu-api/` bằng Swagger UI: API lõi và API Văn phòng điện tử, đăng nhập để gọi thử (#357).
- Giao diện tiếng Anh cho Không gian cá nhân và Bảng tin, chung ngôn ngữ đã chọn với Văn phòng điện tử (#306, #337).
- Trang tài liệu Docusaurus đọc thẳng `docs/`, tìm kiếm tiếng Việt, không gọi CDN, đăng lên GitHub Pages (#308, #342).
- `COPYRIGHT.txt`: bản quyền và bảng phần mềm thượng nguồn, sinh từ `DEPENDENCIES.md` bằng `make copyright` (#347).

### Đã sửa đổi
- Kiểm bản online chạy thêm ngay sau mỗi lần phát hành: bản online chưa nâng lên thẻ mới thì đỏ ngay (#344, #345).
- Tách mã Văn phòng điện tử khỏi lõi: dời mã chung và câu GraphQL riêng của Văn phòng, gắn phần Văn phòng sau một cờ;
  tắt thì lõi vẫn chạy; `make demo-tat-van-phong` kiểm trong CI, không đụng bản cài khác (#302, #315, #318, #328, #329).
- Lịch phiên bản: v1.2.0 cho vòng trường, bản nộp chấm 03/12 đổi thành v1.3.0 (#179, #180, #354).
- Ứng dụng cách ly khỏi mạng lõi: chỉ tới được cổng APISIX, gọi lõi qua cổng như trình duyệt (#207, #208).
- Ảnh giao diện trong README chụp lại theo giao diện Liền mạch; CI lưu ảnh màn hình e2e ở mọi lần chạy (#218, #220).
- Không gian cá nhân theo giao diện Liền mạch; sơ đồ cảm biến, Phả hệ dùng được trên điện thoại (#235, #237, #239).
- Hỏi đáp hội đồng: thêm câu 14–18, sửa câu 1, 4, 5, 12, 13 cho khớp phần đã làm (#311, #324, #325, #335, #338).
- Tài liệu: ClamAV quét sau cổng API, không kho cách ly; chỉ svc-files, svc-workflow đọc bí mật từ két (#338, #339).
- Phông Be Vietnam Pro lấy từ gói npm thay vì lưu trong repo, vẫn tự phục vụ; dịch vụ mới `keycloak-fonts` (#305, #314).

### Đã sửa lỗi
- Reconciler dừng, chạy lại cả profile thêm của bản cài (`MOC_EXTRA_PROFILES`, như `tunnel`) khi áp commit (#351).
- Id việc, phiên quy trình gửi lên được kiểm dạng trước khi ghép vào đường dẫn REST của Flowable (#330, #331).
- Hoàn thành việc không còn báo lỗi khi Flowable gặp khóa lạc quan hay deadlock; tự gọi lại (#189, #190, #316, #317).
- Thanh bên không mở lại che trang sau khi bấm chọn mục; viền focus mục menu không còn bị cắt (#216, #217, #297, #298).
- `moc app install`, `remove`, `sync` khởi động lại APISIX khi route đổi, tránh WAF hỏng lúc nạp lại nóng (#299, #300).
- CI không còn đỏ với PR không đổi tệp nào (#295, #296).
- e2e không còn đỏ chập chờn khi ClamAV nạp lại chữ ký; tài liệu vận hành ghi cách xử lý ở máy thật (#287, #289, #290).
- Tài liệu: bảng mức hoàn thiện ghi đúng số test và việc CI đã chạy, có test bắt số lệch (#258, #259, #285, #286).
- Tài liệu: Prometheus thu cả trạng thái thành phần, log tập trung thu 8 dịch vụ (#240, #282, #283).
- Tài liệu: bằng chứng trỏ đúng job CI, có test kiểm; đánh giá AI có số đo CI, sửa phần scan (#271, #273, #276, #277).
- Báo lỗi đọc được, hai ngôn ngữ, khi vai trò không có quyền hay máy chủ trả lỗi không lý do (#242, #243, #278, #279).
- Log tập trung không còn mất dòng đầu của dịch vụ im lâu khi kết nối tới Vector đã chết (#226, #227).
- Clone repo trên Windows không còn ra CRLF làm hỏng script và test (#244, #245).
- Cổng không còn thỉnh thoảng trả 502 cho `/v1/graphql` khi Hasura đóng kết nối rảnh (#173, #175).
- WAF không còn chặn nhầm bước đổi mã lấy token của PKCE (#162, #163).
- `make install`: cài đủ module cho `demo.py`; không dừng ở bước kiểm image trên máy mới (#174, #176, #186, #187).
- Hỏi đáp: hỏi liên tục không chặn nhúng văn bản mới; nhúng nền không chen lúc mô hình trả lời (#184, #188, #192, #194).
- Cảm biến đồng hồ nhanh: cờ "Giờ đo ở tương lai", không sót mất tín hiệu; sự cố ghi đúng ngày (#191, #193, #195, #198).
- `<html lang>` theo đúng ngôn ngữ sau khi tải lại; chữ nhỏ đạt tương phản WCAG 2.2 AA (#205, #206, #212, #213).
- Tài liệu cho người chấm khớp lại với mã: cài đặt, đóng góp, vận hành, kiến trúc (#233, #234, #238).
- Màn hẹp: tiêu đề, lưới, biểu đồ, khung xử lý việc không còn tràn hay cắt nút trên điện thoại (#230, #241, #251, #252).
- Quản trị đơn vị mở trang văn bản, hồ sơ, sổ đăng ký thì được đưa về sổ kiểm toán thay vì báo lỗi (#230, #241).
- Bảng tin kiểm lại quyền mỗi lần làm mới, báo lỗi quyền bằng câu đọc được thay vì lỗi GraphQL (#230, #241, #248, #249).
- Form đưa tiêu điểm về ô sai đầu tiên, trình đọc màn hình đọc được lỗi; hộp Góp ý vừa màn hình điện thoại (#248, #249).
- `DEPENDENCIES.md` bỏ năm thành phần chưa từng dùng (Kestra, Marquez, openlineage-python, Typer, Gotenberg) (#347).

### Bảo mật
- Trang tài liệu ép serialize-javascript, tinypool, uuid lên bản vá, đóng sáu cảnh báo Dependabot (#349).
- Nuxt của Văn phòng điện tử nâng 4.5.2 → 4.6.2, đóng bốn cảnh báo Dependabot (Signet không dính) (#321, #322).
- Góp ý trong ứng dụng tự che số điện thoại, CCCD, số tài khoản, email trước khi lưu, cả góp ý đã gửi (#265, #266).
- Tải lên kiểm loại tệp theo nội dung, chặn chương trình, kịch bản; ảnh JPEG, PNG được gỡ EXIF, vị trí GPS (#149, #150).

## [1.1.0] - 2026-10-25

Bản cho vòng trường. Lõi Signet có thêm Không gian cá nhân P.A.R.A và cắm ứng dụng mới bằng `moc app install`; cổng có
tường lửa ứng dụng web Coraza + OWASP CRS; Văn phòng điện tử có hồ sơ, phòng đọc, phả hệ biểu đồ báo cáo, tự chẩn đoán
H-P-D-I. Thêm API nạp lô, log tập trung, thông báo email, trang Trạng thái, SBOM; repo đổi tên `HIT-Champion/Signet`.

### Đã thêm
- API nạp lô văn bản đến (NDJSON, CSV, kèm zip tệp đính kèm): mỗi dòng đi đường tiếp nhận lẻ, gửi lại không nhân đôi.
- Tường lửa ứng dụng web ở cổng APISIX: Coraza + OWASP CRS, chặn mặc định, mỗi loại trừ có lý do (F3.15, #130).
- Khai giấy phép theo chuẩn REUSE, `reuse lint` đạt; `make license-check` kiểm cả `.env.example` (PoF #2).
- Thông báo qua email và webhook (Mattermost, Slack, ntfy) ngoài chuông trên web; tắt mặc định, gửi nền có thử lại.
- Chuỗi cung ứng: SBOM CycloneDX kèm mỗi bản phát hành (`make sbom`), kiểm giấy phép mọi gói (`make license-audit`).
- Trang công khai Trạng thái hệ thống `/trang-thai`: từng thành phần, phiên bản, giờ sao lưu gần nhất, trợ lý AI.
- Ứng dụng thứ hai trên lõi, Không gian cá nhân P.A.R.A (`/ca-nhan/`): tệp xếp theo bốn thư mục, chung phiên SSO.
- Nút Góp ý trong Văn phòng điện tử; trang Số đo "sau" theo đặc tả §8 cho lãnh đạo đơn vị (F4.6).
- Log tập trung Vector + Parseable (profile `logs`, tắt mặc định), che bí mật và thông tin cá nhân (F3.14).
- `moc app install` cắm ứng dụng vào lõi từ manifest, không sửa tệp lõi; ví dụ Bảng tin đơn vị (#132, #137).
- Trang Tự chẩn đoán mức trưởng thành H-P-D-I cho lãnh đạo: radar, bằng chứng của đơn vị, bước nên làm (F4.7, #121).
- Trang Hồ sơ công việc: lãnh đạo phòng nộp lưu theo yêu cầu; phòng đọc xem PDF có dấu tên người xem (F3.8, #124).
- Phả hệ số liệu: biểu đồ → khung nhìn → bảng, nút "Nguồn số liệu" trên biểu đồ, tải OpenLineage (F3.9, F3.11, #126).
- Tài liệu: cấu trúc thư mục trong README, đánh giá AI, hồ sơ chất vấn, dự phòng demo, mức hoàn thiện, `SECURITY.md`.

### Đã sửa đổi
- README (cả tiếng Anh) viết lại thành 12 mục, cài đặt lên giữa trang, sơ đồ kiến trúc động thay sơ đồ ASCII (#108).
- Repo đổi tên `HIT-Champion/HVL` → `HIT-Champion/Signet`; GitHub vẫn chuyển hướng đường dẫn cũ (#112).
- CI: chạy thử toàn hệ thống chia năm phần song song, PR chỉ đổi tài liệu không dựng hệ thống, `docs/api/` lệch thì
  tải lên bản sinh lại (#110).
- Trang Release ngắn lại: chỉ gói chính thức kèm lệnh kiểm `.sha256`, đoạn tóm tắt phiên bản, ghi chép gập lại.
- Lịch phát hành: `v1.1.0` trước vòng trường 01/11, bản nộp chấm là `v1.2.0` (03/12) (#144).
- Gói phát hành đổi tên `signet-X.Y.Z.tar.gz` (cả SBOM, `.sha256`); tên mã `moc` và gói của bản cũ giữ nguyên (#144).
- Cấu hình phần mềm nguồn mở dùng nguyên bản gom vào `platform/`; `make install` dọn tệp của bố cục cũ.
- Tài liệu: phần dự thi chuyển vào `docs/du-thi/`; `ROADMAP.md`, `docs/architecture.md` viết lại theo hiện trạng (#128).

### Đã sửa lỗi
- Cổng thỉnh thoảng trả 502 khi gọi `svc-files`: nay `svc-files` giữ kết nối rảnh lâu hơn cổng (#139).
- Tên job CI có `#` (`Giấy phép (PoF #2)`…) bị YAML cắt mất nên ruleset chặn mọi PR; tên nay đặt trong ngoặc kép.
- Nhắc hạn: dòng nhắc vào dòng thời gian văn bản trước khi gửi thông báo (F2.3).
- Văn bản hạn chế quá nặng để đóng dấu không còn bị báo nhầm "không đọc được PDF" thay vì "PDF quá nặng".
- Nâng brotli, brotlicffi trong `svc-files`: vá lỗi ghi tràn bộ nhớ khi giải nén (PYSEC-2026-4322, PYSEC-2026-4323).
- Lỗi SonarQube: không đăng nhập SMTP qua kết nối không mã hóa; ô tìm kiếm, ô chọn có tên cho trình đọc màn hình.
- WAF: giao diện báo rõ khi cổng chặn, kèm mã yêu cầu; đăng nhập không còn bị chặn nhầm (F3.15, #134, #141).
- Tài liệu: sửa chỗ ghi lệch với mã về sự kiện, log, CI; `DEPENDENCIES.md` bỏ PDF.js, thêm gói ngoại lệ (#119, #122).

### Bảo mật
- Gỡ pip khỏi image `svc-files`, `svc-workflow`: pip của image nền mang bản cũ có lỗ hổng của certifi, urllib3, msgpack…
- Nâng pypdf 6.21.2 trong `svc-files` (ba GHSA: PDF dị dạng làm đọc chữ rất lâu); nâng serialize-javascript,
  fast-uri.

## [1.0.0] - 2026-10-23

Bản cho vòng trường. Văn phòng điện tử chạy đủ luồng văn bản đến và đi theo NĐ 30/2020 trên lõi dùng chung (Keycloak,
APISIX, Hasura, Flowable): liên thông, sổ kiểm toán chuỗi băm, cổng xác thực, văn bản hạn chế mã hóa, ký số minh họa;
tác tử AI đọc văn bản, hỏi đáp, gợi ý giao việc; sao lưu một lệnh, GitOps, két bí mật; CI dựng toàn hệ thống mọi PR.

### Đã thêm
- Cloudflare Tunnel tùy chọn (profile `tunnel`): máy không có IP công khai ra Internet có HTTPS, không mở cổng (F1.9).
- Giới hạn tốc độ ở cổng APISIX: đăng nhập theo IP, API theo phiên; giao diện báo "thao tác quá nhanh" (F1.2).
- CI chạy kiểm thử thật trên mọi PR: dựng toàn hệ thống rồi seed → smoke → e2e; quét bí mật, lỗ hổng phụ thuộc.
- `make install PREFIX=…`, `make uninstall`: cài ra ngoài thư mục mã nguồn, cài lại là nâng cấp và giữ `.env` (F1.8).
- Tài liệu API `docs/api/` (GraphQL theo vai trò, REST, OpenAPI): `make api-docs` xuất, CI báo khi lệch (F1.10, #24).
- Văn bản đi: soạn dự thảo, xem trước PDF theo NĐ 30/2020, duyệt, ký, trả lại, cấp số, phát hành PDF mã QR (F2.4, #29).
- Cổng xác thực công khai `/xac-thuc`: mở từ mã QR, thả PDF để trình duyệt tự tính SHA-256 và báo khớp (F2.13, #30).
- Thông báo realtime cho người làm bước kế tiếp: chuông thông báo, hộp việc và trang văn bản tự tải lại (F2.5, #31).
- Nhắc hạn trong quy trình BPMN: quá một hạn thì nhắc người phải làm, quá hai hạn thì báo lãnh đạo (F2.3, #32).
- Sổ kiểm toán chuỗi băm neo ra kho khóa ghi; `make audit` chỉ ra dòng bị sửa; màn "Sổ kiểm toán" (F2.12, #33).
- SeaweedFS nằm riêng mạng, chỉ `svc-files` tới được; tắt gửi thống kê ẩn danh ra ngoài (#33).
- Poka-yoke ba lớp cho tiếp nhận văn bản đến (form, svc-workflow, PostgreSQL) theo một JSON Schema chung (F2.2, #34).
- Sổ đăng ký văn bản đến / đi theo năm (`/so-dang-ky`), in PDF theo NĐ 30/2020, lần in vào sổ kiểm toán (F2.8, #35).
- Tìm theo nội dung văn bản đi và chữ trong tệp PDF đính kèm; văn bản hạn chế không vào chỉ mục nội dung (F2.7, #36).
- Tìm kiếm: mọi từ phải khớp. **Đổi API:** `GET /api/search` phân trang bằng `cursor` thay cho `offset` (#36).
- Màn demo `make demo-kiem-dich`: tệp EICAR bị ClamAV chặn, lần chặn vào sổ; giao diện hiện mẫu mã độc (F3.1, #37).
- Trang **Điều hành** cho lãnh đạo đơn vị: văn bản chưa xong, quá hạn, thời gian xử lý, biểu đồ ECharts (F3.11, #38).
- `make backup`, `make restore`: sao lưu mã hóa mọi CSDL và tệp, khôi phục một lệnh; CI diễn tập mỗi PR (F3.4, #39).
- Két bí mật OpenBao: dịch vụ lấy bí mật qua AppRole riêng thay cho biến môi trường; `make demo-ket-bi-mat` (F3.2, #40).
- GitOps và tự phục hồi `make reconcile`: dựng lại dịch vụ mất hay dừng, áp commit mới của nhánh `deploy` (F3.3, #41).
- Lập hồ sơ và nộp lưu nóng → lạnh: gói Parquet, tệp gốc khóa ghi theo hạn bảo quản; phòng đọc kiểm băm (F3.8, #42).
- Phả hệ dữ liệu OpenLineage cho mỗi lượt nộp lưu, kiểm chất lượng dữ liệu trước khi ghi sang kho lạnh (F3.9, #43).
- Tab "Lịch sử" trên trang văn bản: ai, lúc nào, trường nào đổi từ gì sang gì, đọc từ sổ kiểm toán (F3.5, #44).
- Giám sát cổng API bằng Prometheus và Grafana (chỉ xem, chỉ máy cục bộ), bảng điều khiển nạp sẵn (F3.13, #45).
- Hội tụ IT/OT (profile `iot`, NGSI-LD): cảm biến vượt ngưỡng tự dựng dự thảo "Báo cáo sự cố" khẩn (F3.10, #46).
- Văn bản hạn chế truy cập: tệp mã hóa bằng khóa riêng từ két, đóng dấu tên người xem khi mở, danh sách người được xem;
  không dùng cho bí mật nhà nước (F3.7, #47).
- Liên thông văn bản giữa các đơn vị cùng dùng hệ thống: bên nhận có văn bản đến kèm bản PDF đã kiểm băm (F3.12).
- `moc tenant create | list | check`: thêm đơn vị kèm Keycloak Organization và tài khoản quản trị bằng một lệnh (F3.12).
- Tác tử đọc văn bản đến: PDF hoặc ảnh chụp (OCR) được điền sẵn các trường dạng gợi ý, không tự tạo văn bản (F4.1).
- Profile `ai` tùy chọn (Ollama, Qwen3 tại chỗ): viết trích yếu khi quy tắc chưa chắc, viết câu trả lời, tìm theo nghĩa.
- Trợ lý hỏi đáp `/hoi-dap`: câu trích nguyên văn kèm nguồn, chỉ từ văn bản người hỏi được xem (F4.2).
- Tác tử gợi ý giao việc: đơn vị chủ trì, độ tin cậy, hạn theo văn bản tương tự đã giao; lỗi không chặn văn bản (F4.3).
- Khối "Gợi ý giao việc" ở form chỉ đạo: "Dùng gợi ý" chỉ điền form, lãnh đạo tự quyết và tự bấm giao (F4.3).
- Tác tử có danh tính riêng: mỗi lần đọc văn bản, trả lời, gợi ý giao việc ghi một dòng sổ kiểm toán chỉ siêu dữ liệu.
- Kho văn bản mẫu hư cấu, màn demo và lệnh đo cho từng tác tử: `make do-doc-van-ban`, `do-hoi-dap`, `do-giao-viec`.
- Ký số văn bản đi PAdES (**chỉ minh họa**): khóa từng đơn vị nằm trong két, CA nội bộ; văn bản hạn chế không ký (F4.5).
- Cổng xác thực hiện khối "Chữ ký số (minh họa)"; `signing verify`, `make demo-ky-so` phát hiện tệp sửa sau ký (F4.5).
- Che thông tin cá nhân: bộ nhận dạng tự viết (CCCD, số điện thoại, email…); mô hình chỉ nhận bản đã che (F4.4).
- Nhật ký dịch vụ che thông tin cá nhân; nhật ký truy cập bỏ chuỗi truy vấn và Referer; `make demo-che-pii` (F4.4).
- Dữ liệu mẫu và kiểm thử: `make seed` thêm văn bản đi mẫu, việc chờ xử lý cho `giamkhao`; `make smoke`, `make e2e`
  thêm kịch bản cho từng tính năng (#34, #35, #36).
- Tài liệu: README tiếng Anh (F2.11); triển khai sau proxy TLS `docs/trien-khai.md` (F1.9); `docs/demo-script.md`.

### Đã sửa đổi
- Quy trình Git chuyển sang Git Flow: `develop` là nhánh mặc định, `main` chỉ nhận PR phát hành; workflow kiểm PR.
- Đổi tên hiển thị Mộc → **Signet** (giao diện, Keycloak, API, CLI, PDF, tài liệu); tên mã `moc` giữ nguyên. Bản cài
  cũ đổi tay Display name của realm Keycloak.
- Tài liệu: README viết lại gọn; các mục vận hành chuyển sang `docs/van-hanh.md`.
- Văn thư tiếp nhận văn bản đến chỉ qua Action `receiveIncoming`, không ghi thẳng bảng; dữ liệu cũ được dọn (#34).
- Hoàn thành việc: Hasura, APISIX chờ lâu hơn cho phát hành trên máy chậm; "Báo cáo xong" không còn chờ vòng với tác tử.
- `make seed` tạo Organization cho hai đơn vị mẫu như `moc tenant create`; bản đã dựng không cần `make reset`.
- Profile `ai`: `make ai-model` kéo thêm mô hình nhúng; `make down`, `make reset` dừng cả `ai`, `ai-pull` (F4.1, F4.2).
- Tìm theo nội dung đọc thêm bản phát hành văn bản đi; ngay sau nâng cấp có thể thiếu kết quả vài phút (F2.7, F4.2).
- Trợ lý hỏi đáp xếp chung mọi đoạn theo trọng số câu hỏi: văn bản trả lời đúng không còn đứng sau nguồn lạc đề (F4.2).

### Đã sửa lỗi
- Chữ đại diện ở đầu trang lấy chữ đầu của tên và viết hoa ("Tài khoản Giám khảo" ra "G", trước là "k").
- Kịch bản dòng lệnh chạy được sau Cloudflare Tunnel; thử mã TOTP kế tiếp khi mã vừa bị dùng ở nơi khác.
- Trang văn bản, hộp việc: thông báo đến đúng lúc bấm thao tác không còn để lượt tải cũ đè lượt mới.
- Bấm đúp hay gọi chen nhau không còn ghi hai lần khi hoàn thành việc, hay khởi chạy hai quy trình cho một văn bản.
- Quản trị đơn vị mở app vào Sổ kiểm toán thay vì gặp lỗi; trang văn bản tải lỗi thì hiện lỗi kèm nút thử lại.
- Ngày giờ trên giao diện luôn theo giờ Việt Nam; ngày ban hành, hạn không còn lệch một ngày ở múi giờ âm.
- Danh sách văn bản đến, đi không còn ẩn văn bản cũ: tải dần bằng nút "Xem thêm", không lặp, không sót dòng.
- Soạn văn bản đi: lưu dự thảo đã trình không còn báo "Đã lưu"; mở trang soạn mới không còn chép dự thảo đang sửa.
- Hết phiên đăng nhập giữa lúc soạn hay tiếp nhận văn bản: phần đang nhập được giữ và khôi phục, trừ văn bản hạn chế.
- Văn bản hạn chế: người được giao việc tự vào danh sách được xem; người không đọc được không hoàn thành việc mù (#47).
- svc-workflow gọi svc-files không còn lỗi "token không hợp lệ" sau khi máy chủ ngủ hay VM bị tạm dừng.
- Đặt sau proxy TLS không đăng nhập được, mọi người chung một bộ đếm giới hạn tốc độ: nay khai báo được proxy tin cậy.
- Trình lại văn bản đi: việc ký giao đúng người ký mới chọn; trình lại khi trả lại chưa xong bị từ chối thay vì kẹt.
- Nộp lưu hồ sơ không còn làm tụt số liệu trang Điều hành và số đo đọc văn bản đến (F3.8, F3.11, F4.1).
- Ghi chú Release lấy từ CHANGELOG không còn kéo theo chú thích HTML; thiếu mục phiên bản thì không gắn thẻ.
- Kiểm thử, tài liệu: `make demo-che-pii`, `make demo-hoi-dap` đợi đủ chỉ mục; sửa e2e thông báo; README ghi đủ vai trò
  bắt buộc TOTP.

### Bảo mật
- Ghim image bên thứ ba theo digest, Action GitHub theo SHA commit: thẻ bị đẩy lại không đổi được bản kéo về.
- GitOps chỉ áp commit có chữ ký SSH của người được phép khi bật danh sách người ký; chưa ký hay khóa lạ thì giữ bản cũ.
- Phát hành: `release.sh`, workflow Release dừng khi thẻ hay Release đã có, kiểm dạng tên thẻ; workflow CI chỉ đọc kho.
- Khóa ký số từng đơn vị không ra khỏi két; két khởi tạo trước F4.5 phải nâng cấp tay mới ký số được (F4.5).
- Che thông tin cá nhân: sổ kiểm toán cố ý giữ bản gốc; chưa che họ tên, địa chỉ, nhật ký Hasura, Keycloak… (F4.4).
- Văn bản hạn chế không bao giờ được tác tử đọc, gợi ý giao việc hay làm căn cứ; CSDL chặn thêm (F3.7, F4.1, F4.3).
- Trợ lý chỉ dựa trên văn bản người hỏi được xem: lọc trong chỉ mục, hậu kiểm bằng token người hỏi (F4.2).
- Xác thực hai bước TOTP bắt buộc với văn thư, lãnh đạo, quản trị đơn vị; `make seed` cài sẵn, `make totp` in mã (F1.1).
- Lấy token bằng mật khẩu (`moc-cli`, `admin-cli`) cũng phải gửi mã TOTP; bản đã dựng cần `make reset` hoặc đặt tay.
- Tệp có mật khẩu hay vượt giới hạn quét (bom nén, lồng quá sâu) bị chặn thay vì coi là sạch, có dòng sổ kiểm toán.
- Văn bản hạn chế: thông báo không mang số ký hiệu, trích yếu; sổ kiểm toán không lộ giá trị, danh sách được xem (#47).
- Nâng Pillow 13.0.0, pypdf 6.21.1 (vá lỗ hổng khi đọc tệp tải lên) và certifi 2026.10.19 (bỏ gốc emSign).
- Giới hạn đăng nhập theo IP không còn né được bằng cách viết khác đường; cổng gỡ thêm tên cũ của khóa quản trị Hasura.
- Kiểm, đóng dấu PDF văn bản hạn chế trong tiến trình con có trần tài nguyên: tệp độc không làm treo dịch vụ (F3.7).
- `make env` tạo `.env` chỉ chủ sở hữu đọc được; `make up`, `make install`, `make check` từ chối khi còn `change_me`.

## [0.1.0] - 2026-10-18

Bộ khung dự án: giấy phép Apache-2.0, dựng từ mã nguồn bằng Make và Docker Compose, cấu hình qua `.env`, CI kiểm
header giấy phép, gói phát hành `.tar.gz`, mẫu báo lỗi và PR, tài liệu.

### Đã thêm
- Khung dự án nguồn mở Apache-2.0: dựng bằng `Makefile` và Docker Compose (profile `core`, `app`), cấu hình qua `.env`.
- CI kiểm header giấy phép và Compose; phát hành sinh gói `.tar.gz` theo thẻ; mẫu báo lỗi, đề xuất tính năng, PR.
- Tài liệu dự án: README, CONTRIBUTING, CODE_OF_CONDUCT, ROADMAP, tóm tắt đề OLP 2026, bảng tự chấm PoF.
- `DEPENDENCIES.md`: phần mềm thượng nguồn kèm phiên bản ghim, giấy phép, các thành phần đã loại vì không OSI.
- Phân tích đề thi chính thức OLP PMNM 2026, kế hoạch phát triển theo phase, quy trình Git, bản nháp mô hình dữ liệu.
- Đặc tả sản phẩm: Văn phòng điện tử quản lý văn bản đến / đi theo Nghị định 30/2020/NĐ-CP, xác thực văn bản bằng QR.
- Lõi Tầng 1 chạy bằng `make up`: Keycloak, APISIX là cổng duy nhất kiểm JWT ở biên, PostgreSQL + Hasura, Flowable,
  SeaweedFS, ClamAV, Meilisearch (#13, #14, #21).
- Schema `core` + `office`, quyền theo vai trò, sổ kiểm toán chuỗi băm, vào sổ đến cấp số liên tiếp (#18).
- `svc-files`: tải lên qua ClamAV vào SeaweedFS, tải xuống theo quyền, tìm kiếm Meilisearch gõ không dấu (#19, #20).
- `svc-workflow`: Hasura Actions nối Flowable, quy trình BPMN văn bản đến, đồng bộ danh bạ Keycloak (#15, #23).
- Giao diện Văn phòng điện tử (Nuxt 4): đăng nhập SSO, hộp việc, tiếp nhận, xử lý văn bản đến, tìm kiếm, song ngữ (#22).
- `make env`, `make seed`, `make smoke` (kiểm tra qua cổng), `make e2e` (Playwright trên trình duyệt thật) (#16).
- Tài liệu nghiên cứu trước đề thi: chiến lược dự thi, đặc tả DX-Safety, dự báo đề thi, kế hoạch vòng trường.

### Đã sửa đổi
- Đổi bài toán nghiệp vụ từ luồng phê duyệt đề xuất sang quản lý văn bản đến / đi.
- Sổ kiểm toán chuỗi băm và cổng xác thực văn bản lên Must (Phase 2): F3.5 → F2.12, F3.6 → F2.13.
- Kế hoạch: dời `v0.1.0` sang 25/10, Phase 2–4 lùi theo, giữ ngày nộp; §4 thành danh mục tài nguyên cần có.
- Đổi tên sản phẩm DX-Lab → **Mộc**; tên kỹ thuật đổi theo (biến `DXLAB_*` → `MOC_*`, gói `moc-<phiên bản>.tar.gz`).
- Tài liệu: rà soát tóm tắt OLP 2026, README nêu bài toán, quy ước nhánh và commit, phát biểu lõi trước, ứng dụng sau.

### Đã sửa lỗi
- Kiểm header giấy phép không còn bỏ qua tệp `.vue`, `.bpmn`, `.css`…; loại tệp chưa hỗ trợ được báo cảnh báo.

<!--
Mẫu cho bản phát hành kế tiếp:

## [x.y.z] - YYYY-MM-DD

### Đã thêm
### Đã sửa đổi
### Đã loại bỏ
### Đã sửa lỗi
### Bảo mật
-->
