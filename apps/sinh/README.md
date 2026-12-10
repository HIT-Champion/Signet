# app-sinh — Mở rộng Văn phòng điện tử

Khu vực cho các chức năng mở rộng Office, dựng từ bảng trong schema `sinh`. Module độc lập như kho mở ở `/kho`,
không đưa vào đây. `app_access.parent_app` phân biệt phạm vi Office và các mẫu ngoài Office; quyền đọc/ghi vẫn do DB
kiểm. Bảng sinh mới mặc định mở rộng Office; bảng legacy giữ phạm vi Office tương thích. Trang lọc mô tả trước khi
dựng menu, đường dẫn trực tiếp và mục phụ, không xóa dữ liệu ngoài phạm vi. Hộp việc Office cũng lọc theo phạm vi.

Cắm vào lõi bằng một lệnh
như các ứng dụng khác:

```bash
python3 scripts/moc.py app install apps/sinh/app.yaml      # make app-install APP=apps/sinh/app.yaml
python3 scripts/moc.py app remove sinh                     # gỡ: trang, client, container; bảng trong schema sinh còn
```

## Giao diện

Không gian mở rộng dùng nhận diện xanh–trắng của Văn phòng điện tử (#693). Trên máy tính, chọn chức năng ở thanh
bên trái; mục đang mở có nền trắng. Trên màn hình nhỏ, danh sách ứng dụng nằm ngang ở đầu trang và cuộn được khi
không đủ chỗ. Liên kết **Văn phòng điện tử** ở thanh bên đưa về không gian chính.

Biểu mẫu chia hai cột trên màn hình rộng, về một cột trên điện thoại. Ô nhiều dòng vẫn nhận đầy đủ nội dung và kéo
giãn được; loại ô, điều kiện bắt buộc và giá trị gửi đi vẫn theo schema. Các nhóm lựa chọn giữ cùng một hàng khi đủ
chỗ, tự xuống dòng khi hẹp. Phần thêm mới và danh sách có khung riêng; tìm, lọc, sửa, duyệt, báo cáo và in dùng các
thao tác như trước. Nút đổi ngôn ngữ giữ chữ đang gõ dở. Không tải phông hay tài nguyên từ dịch vụ bên ngoài.

## Dựng từ mô tả bảng

Không có mã riêng cho bảng nào. Trang đọc mô tả API mà PostgREST tự sinh (`GET /rest/v1/`, Swagger 2.0) rồi dựng:

- **menu**: mỗi bảng thuộc phạm vi Office có `COMMENT ON TABLE` là một mục. Dòng đầu chú thích là tên, các dòng sau là lời giới thiệu.
  Bảng không chú thích là bảng phụ, không lên menu;
- **biểu mẫu thêm, sửa**: dựng bằng `schema-form.js` (chép từ `apps/nghi-phep`) từ JSON Schema do `openapi.js` đổi ra.
  Ô theo kiểu cột, nhãn theo chú thích: xem hai mục dưới;
- **danh sách** (#659): mới nhất theo `created_at` (cùng giờ thì theo khóa chính), mỗi trang 50 dòng, nút trang trước,
  trang sau, dòng "Dòng a–b trên n" theo `Content-Range`. Ô **Tìm** so chữ trong mọi cột chữ
  (`or=(cột.ilike.*chữ*)`; dấu phẩy, ngoặc, nháy kép, `\`, `{}` thành `*` nên chữ gõ không thêm được điều kiện); ô
  **Lọc theo cột** so một cột với một giá trị (`eq`, gợi ý giá trị enum, Có/Không). Nút **Xóa** hỏi lại rồi gửi
  `DELETE ?id=eq.<id>`; chỉ bảng có khóa chính là cột `id` số nguyên có nút này, bảng khác có câu giải thích.
  `rest.js` không gửi `DELETE` nào khác dạng đó;
- **báo cáo** (#587): mỗi dòng của bảng `sinh.bao_cao` (menu **Báo cáo**) là một báo cáo: bảng nguồn, cột nhóm, phép
  tính, cột số, kiểu hiện. Nút **Xem báo cáo** ở mỗi dòng mở báo cáo ngay trong thẻ. `bao-cao.js` kiểm khai báo theo mô
  tả API (cột nhóm là enum, `date` hay `timestamptz`; cột số có kiểu số; tên cột chỉ chữ thường, số, `_` vì luật WAF
  10093), dựng truy vấn hàm gộp
  (`select=<nhóm>,count()`, `<cột>.sum()`, `<cột>.avg()`), xếp nhóm enum theo thứ tự enum (thiếu thì 0), cộng nhóm ngày
  theo tháng giờ Việt Nam. Luôn có bảng số; biểu đồ cột là thanh CSS, tròn là `conic-gradient` tám màu (nhóm thứ chín
  trở đi vào "Khác"), đặt kiểu qua `el.style` vì CSP chặn thuộc tính `style=`; không thư viện biểu đồ. Quá 5 giây
  (`statement_timeout`, PostgREST trả `500` mã `57014`) thì báo một câu riêng;
- **nút In** (#586): bảng có mẫu trong `sinh.mau_in` (`GET /rest/v1/mau_in?bang=eq.<bảng>&select=id,ten`) thì mỗi dòng
  có nút **In** cạnh Sửa; nhiều mẫu thì chọn ở ô **Mẫu in**. Bấm In thì gọi `GET /api/sinh/<bảng>/<id>/pdf?mau=<id>`
  của svc-files kèm token, kiểm là `application/pdf`, tải về `<bảng>-<id>.pdf`. Không có mẫu, bản cài chưa có
  `mau_in`, hay khóa chính không phải cột `id` số nguyên dương thì không có nút. Cú pháp mẫu:
  [`docs/them-ung-dung.md`](../../docs/them-ung-dung.md) mục 8.7.

Thêm cột trong Studio thì lần quay lại tab này trang nạp lại mô tả, ô mới hiện ngay, chữ đang gõ vẫn giữ. Bảng, cột,
quyền nằm trong CSDL: khung CSDL của lõi gắn cách ly đơn vị (RLS), sổ kiểm toán và cột chuẩn cho mọi bảng của schema
`sinh`, PostgREST đặt vai trò, đơn vị theo token. Trang chỉ gửi token của người dùng.

## Cột thành ô nhập

| Cột PostgreSQL | Ô |
|---|---|
| `text` | ô nhiều dòng |
| `varchar(n)` | ô một dòng, tối đa n ký tự |
| kiểu enum | ô chọn (giá trị enum là chữ hiện ra) |
| `integer`, `bigint`, `numeric`… | ô số |
| `boolean` | ô đánh dấu |
| `date` | ô ngày |
| `timestamp`, `timestamptz` | ô ngày giờ (`datetime-local`) theo giờ của máy; gửi kèm độ lệch múi giờ, nên `timestamptz` lưu đúng thời điểm, `timestamp` lưu đúng giờ đã gõ |
| `uuid` | ô một dòng, kiểm dạng UUID |
| `json`, `jsonb` | ô nhiều dòng; gõ chưa đúng cú pháp JSON thì báo dưới ô, không gửi |
| mảng của kiểu enum (`trang_thai[]`) | nhiều ô đánh dấu, một ô mỗi giá trị enum |
| mảng khác (`text[]`, `integer[]`…) | ô chỉ đọc: hiện giá trị, không bắt buộc, không gửi đi |
| `tenant_id`, `created_by`, `created_at`, khóa chính một cột | không có ô: khung CSDL điền, người gọi không ghi được |
| khóa chính nhiều cột | có ô (người dùng nhập); dòng không có nút Sửa |

- `NOT NULL` không có giá trị mặc định là ô bắt buộc.
- Cột có giá trị mặc định thì để trống được, CSDL tự điền.
- Cột cho phép NULL, để trống thì gửi `null`. Riêng ô chọn để trống thì không gửi, nên lúc sửa không xóa về trống
  được.
- `CHECK` không hiện thành ô chọn, vì PostgREST không mô tả nó. Muốn có danh sách chọn thì dùng kiểu enum.
- Studio đặt sẵn kiểu `text` cho mọi cột chữ, nên cột chữ là ô nhiều dòng. Muốn ô một dòng thì đặt `varchar(n)`.
- Mảng enum: PostgREST không ghi giá trị enum cho cột mảng, nên trang lấy giá trị từ một cột thường cùng kiểu enum ở
  bảng bất kỳ của schema `sinh`. Không có cột nào như vậy thì cột mảng là ô chỉ đọc.
- Ô chỉ đọc không gửi gì: cột mảng `NOT NULL` cần giá trị mặc định, không thì thêm dòng bị CSDL từ chối.
- Bảng tạo bằng `sinh_tao.tao` có dòng `luat: {json}` trong chú thích cột, `duyet: {json}` trong chú thích bảng: trang
  vẽ ô theo luật (chọn nhiều, giới hạn số, mặc định, ngày sau ngày khác, ô chọn dòng liên kết) và nút duyệt
  ([`docs/them-ung-dung.md`](../../docs/them-ung-dung.md) mục 8.9, 8.11). Nút Duyệt, Từ chối và mục "Lịch sử duyệt"
  gọi svc-workflow (`/api/workflow/sinh/duyet/<bảng>/<id>`), không gọi thẳng `/rest/v1`: duyệt chạy trên quy trình
  Flowable `sinh-duyet`, svc-workflow ghi bằng token của người duyệt nên trigger của khung vẫn là nơi kiểm.

## Nhãn hai thứ tiếng

Chú thích của bảng (`COMMENT ON TABLE`) và của cột (`COMMENT ON COLUMN`) viết theo dòng:

- dòng đầu: nhãn tiếng Việt;
- một dòng bắt đầu bằng `en:`: nhãn tiếng Anh, hiện khi trang ở tiếng Anh. Không có thì dùng nhãn tiếng Việt;
- các dòng còn lại: gợi ý dưới ô (bảng: lời giới thiệu), một thứ tiếng.

```sql
comment on table sinh.yeu_cau is 'Quản lý yêu cầu
en: Requests
Gửi yêu cầu tới phòng phụ trách và theo dõi tới khi xong.';
comment on column sinh.yeu_cau.tieu_de is 'Tiêu đề
en: Title';
```

## Tệp

| Tệp | Nội dung |
|---|---|
| `app.yaml` | Manifest: đường `/sinh`, image dựng từ thư mục này, 64 MiB. `database` chỉ vì manifest bắt buộc: schema trống `trang_sinh`, không migration. Bảng của các ứng dụng sinh ở schema `sinh`, do khung CSDL của lõi làm chủ |
| `public/openapi.js` | Mô tả API → menu, JSON Schema cho `schema-form.js` (cả luật cột của dòng `luat:`, ô liên kết). Hàm thuần |
| `public/duyet.js` | Duyệt (#664): khi nào có nút Duyệt, Từ chối, Sửa, Xóa; thân yêu cầu duyệt gửi svc-workflow; nhãn trạng thái; dòng lịch sử duyệt. Hàm thuần |
| `public/bao-cao.js` | Khai báo báo cáo → kiểm theo mô tả API, đường truy vấn hàm gộp, số liệu cho bảng và biểu đồ (cộng theo tháng, màu biểu đồ tròn). Hàm thuần |
| `public/rest.js` | Đường `/rest/v1` (một trang danh sách có tìm, lọc; xóa một dòng), đường in của svc-files (`duongIn`), đường duyệt của svc-workflow (`yeuCauDuyet`), tham số fetch (`Prefer: return=representation`, `count=exact` cho danh sách), đọc trả lời theo mã HTTP. 403 không kèm JSON là WAF ở cổng chặn, không phải thiếu quyền |
| `public/app.js` | Vẽ menu, biểu mẫu, danh sách; nạp lại mô tả khi quay lại tab (`visibilitychange`) |
| `public/auth.js`, `server.py`, `Dockerfile`, `public/style.css` | Như `apps/nghi-phep`: trang tĩnh Python thư viện chuẩn, không root; đăng nhập PKCE bằng client `app-sinh` |
| `public/i18n.js` | Bảng dịch vi/en của trang. Tên bảng, nhãn ô lấy từ COMMENT trong CSDL (tiếng Anh ở dòng `en:`) |
| `tests/` | `node --test tests/*.test.js`: bộ đổi mô tả API (cả màn "thêm cột Mức ưu tiên"; ô theo kiểu cột, nhãn `en:`, ô JSON, ô ngày giờ), cách gọi `/rest/v1`, bảng dịch, báo cáo (`bao-cao.test.js`: khai báo, truy vấn, cộng theo tháng; giá trị enum khớp migration), đường in và khi nào có nút In (`in.test.js`), phân trang, tìm, lọc, xóa (`danh-sach.test.js`), luật cột (`luat.test.js`), duyệt (`duyet.test.js`). `python3 -m unittest discover -s tests`: máy chủ trang thật trên cổng ngẫu nhiên |

`tests/postgrest-v14-openapi.json` là mô tả thật của PostgREST v14.18 lấy từ bộ thử trên CI (bảng mẫu `sinh.yeu_cau`).
`tests/postgrest-openapi.json` viết tay theo đúng dạng đó cho các ca bản thật chưa có: khóa ngoại, json, mảng, bảng
không chú thích, chú thích nhiều dòng.

## Chưa làm

- Xóa nhiều dòng một lần, xóa ở bảng không có khóa `id` số nguyên; lọc theo khoảng, nhiều giá trị, cột ngày giờ;
  tìm đúng ký tự dấu phẩy, ngoặc, nháy kép (cần bọc nháy và kiểm qua WAF).
- Sửa giá trị cột mảng không phải enum; gợi ý dưới ô hai thứ tiếng.
- Báo cáo: lọc theo khoảng ngày hay giá trị, điền tháng trống, xuất tệp; nhiều cột nhóm.
- In: mở PDF ở tab mới (trình chặn cửa sổ bật lên chặn sau `await`), xem trước mẫu trên trang.

### Tài nguyên trình duyệt sau nâng cấp

Docker build đóng gói CSS, JS, bản dịch và thư viện cục bộ vào `assets/<băm-nội-dung>/`; HTML trỏ tới cùng bộ phiên bản. Import module tương đối giữ nguyên trong thư mục đó. Khi bất kỳ tệp đầu vào đổi, toàn bộ bộ tài nguyên có URL mới, tránh HTML mới dùng CSS/bản dịch cũ trong cache. Không đổi cấu hình SSO hoặc API; URL tĩnh cũ vẫn được giữ để tab đã mở tiếp tục hoạt động.

### Menu thu gọn khi trình diễn

Mặc định menu tạm ẩn bốn mục phụ `bao_cao`, `mau_in`, `muon_phong_thiet_bi`, `yeu_cau`. Chọn **Hiện mục phụ** để mở lại trong tab hiện tại; **Ẩn mục phụ** chỉ thu gọn menu và giữ nguyên biểu mẫu đang nhập. Ứng dụng mới khác vẫn tự xuất hiện từ mô tả API. Đây không phải thay đổi phân quyền: dữ liệu, đường mở trực tiếp, báo cáo và nút in của từng yêu cầu vẫn giữ nguyên. Khi vào `/sinh/` không có bảng được chọn, trang mở ứng dụng chính đầu tiên thay vì bảng cấu hình báo cáo.
