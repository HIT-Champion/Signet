# Thêm một ứng dụng mới trên lõi Signet

Signet chia hai tầng. Tầng 1 là lõi không giao diện: định danh (Keycloak), cổng API (APISIX), dữ liệu và quyền
(PostgreSQL + Hasura), tệp và kiểm dịch (`svc-files`), quy trình (`svc-workflow`, Flowable), sổ kiểm toán chuỗi băm.
Tầng 2 là ứng dụng, gọi lõi qua cổng như mọi client khác. Văn phòng điện tử (`apps/office`) là ứng dụng đầu tiên.

Có ba cách cắm thêm một ứng dụng:

- **Một lệnh, không sửa tệp nào của lõi** (mục 1): viết `apps/<thư mục>/app.yaml` rồi
  `python3 scripts/moc.py app install apps/<thư mục>/app.yaml`. Ví dụ: **Bảng tin đơn vị** (`apps/bang-tin`), ứng
  dụng thứ ba, nghe sự kiện của lõi.
- **Làm tay** (mục 3, giữ làm tham chiếu): sửa realm, route, compose, thêm migration và metadata vào lõi — cách đã
  dùng cho **Không gian cá nhân P.A.R.A** (`apps/ca-nhan`), ứng dụng thứ hai. Cách này vẫn cần cho ứng dụng muốn
  thành một phần của lõi (cùng phiên bản, cùng bản cài, có trong mọi bản chạy).
- **Sinh từ bảng, không viết máy chủ** (mục 8): người vận hành nền tảng tạo bảng trong Supabase Studio; PostgREST sinh
  ngay REST API `/rest/v1/<bảng>` và OpenAPI; trang chung `/sinh` dựng danh sách và biểu mẫu từ OpenAPI đó. Ví dụ:
  **Quản lý yêu cầu** (bảng `sinh.yeu_cau`). Chưa có quy trình duyệt cho cách này.

## 1. Một lệnh: `moc app install`

```bash
python3 scripts/moc.py app install apps/bang-tin/app.yaml --dry-run   # in kế hoạch 8 bước (9 khi có workflow)
python3 scripts/moc.py app install apps/bang-tin/app.yaml             # make app-install APP=apps/bang-tin/app.yaml
python3 scripts/moc.py app list                                       # make app-list
python3 scripts/moc.py app remove bang-tin                            # make app-remove APP=bang-tin — GIỮ dữ liệu
```

Chạy trên một bản Signet đang chạy (`make up`), ở thư mục chạy (gốc repo hoặc thư mục `make install`). Chạy lại bao
nhiêu lần cũng được: bước nào đã khớp thì bỏ qua, không tạo client, migration, container trùng. Lỗi giữa chừng thì
lệnh báo đúng bước (`✗ bước 5/8 (Keycloak): …`) và cách chạy lại; chạy lại chỉ làm phần còn thiếu. Thoát 0: xong;
1: manifest sai (kể cả BPMN, form bị `svc-workflow` từ chối), xung đột hay một bước lỗi; 2: không gọi được CSDL,
Keycloak, Docker, `svc-workflow`.

Người dùng thấy ứng dụng đã cài ở trang **Danh mục ứng dụng** của Văn phòng điện tử (`/ung-dung`, mục "Ứng dụng" ở
thanh bên, mọi vai trò): tên, mô tả (`description` của manifest), nút Mở tới `/<đường>/`, phiên bản, lúc cài, cùng hai
ứng dụng có sẵn trong lõi (Văn phòng điện tử, Không gian cá nhân — phiên bản lõi lấy từ `/api/status`) và Wiki nội bộ
khi profile `wiki` đang chạy (trang gọi được `/wiki/health.php`; phiên bản là của DokuWiki). Lãnh đạo, quản trị đơn vị
thấy thêm **băm manifest** (SHA-256 các byte của `app.yaml` lúc cài — so với `sha256sum
apps/<thư mục>/app.yaml` để biết bản đang cài đúng bản đã duyệt; nút chép đủ 64 ký tự) và ứng dụng **đã gỡ**. Trang
đọc khung nhìn `core.app_catalog` (migration `1792281603400`): 9 cột của `core.apps`, không có manifest (image, cổng,
healthcheck, biến môi trường, cổng webhook), không schema; `core.apps` vẫn không vào GraphQL; không vai trò nào ghi.
Trạng thái ghi "Đã cài", không ghi "đang chạy": CSDL không biết container của ứng dụng có khỏe không. Kiểm: office
`apps.test.ts`, db `test_app_catalog.py`, `make demo-cai-ung-dung` (bước 4, 6, 7), e2e `ung-dung.spec.ts`.

### 1.1. Manifest

Cấu trúc đầy đủ: [`scripts/app-manifest.schema.json`](../scripts/app-manifest.schema.json) (JSON Schema 2020-12). Lệnh
kiểm toàn bộ trước bước đầu tiên và in mọi lỗi một lượt. Đọc bằng bộ đọc YAML thư viện chuẩn (`scripts/yaml_nho.py`,
không cần PyYAML trong thư mục cài): không nhận chuỗi nhiều dòng `|` `>`, thẻ `!`, `yes`/`no` không nháy.

| Khóa | Nghĩa | Lõi kiểm thêm |
|---|---|---|
| `name`, `title`, `version`, `description` | Tên ngắn (`app-<tên>` cho service, client; `app_<tên>` cho trigger, vai trò dịch vụ), tên hiển thị, phiên bản `X.Y.Z` | Tên giữ chỗ (`office`, `ca-nhan`, `core`…) bị từ chối |
| `path` | Đường của trang trên cổng: route `/<đường>`, `/<đường>/*` | Không trùng đường của lõi, của ứng dụng đang cài, của trang Văn phòng điện tử (test so với `apps/office/app/pages`); ứng dụng đã gỡ trả lại đường |
| `image` | `{build: .}` — dựng từ thư mục ứng dụng lúc cài (thẻ `moc/app-<tên>:<phiên bản>-<băm thư mục>`), hoặc `{ref: …@sha256:…}` — image dựng sẵn, bắt buộc ghim digest | Thư mục dựng phải nằm trong thư mục ứng dụng, có `Dockerfile` |
| `port`, `healthcheck`, `memory`, `read_only`, `environment` | Cổng của trang trong container; healthcheck dạng exec; giới hạn bộ nhớ (mặc định 256m); rootfs chỉ đọc (mặc định); biến môi trường **không bí mật** | Tên biến giống bí mật (`…SECRET`, `…TOKEN`, `…KEY`…) hay biến lõi đặt bị từ chối; giá trị chép nguyên văn (`$` ghi thành `$$`: compose không thay `${…}` bằng biến trong `.env` của lõi) |
| `database.schema`, `database.migrations` | Schema riêng; thư mục `<số>_<tên>/up.sql`, áp theo thứ tự số | Không phải schema của lõi, của hệ thống; symlink không được trỏ ra ngoài thư mục migration; xem 1.4 |
| `metadata.tables` | Cùng định dạng tệp bảng của `db/metadata`: bảng, quan hệ, `select`/`insert`/`update_permissions` | Bảng chỉ trong schema của ứng dụng; quan hệ chỉ một chiều về `core`, `office`; vai trò chỉ `clerk`, `staff`, `manager`, `director`, `tenant_admin` (và `app_<tên>` khi có `service_account`); vai trò người dùng phải lọc theo đơn vị: `filter` (đọc, sửa) và `check` (thêm, khi không `set`) có `tenant_id: {_eq: X-Hasura-Tenant-Id}` ở gốc hoặc trong `_and` cấp đầu — nằm trong `_or`, `_not` không tính; hoặc `set: {tenant_id: X-Hasura-Tenant-Id}` khi thêm; điều kiện trong quyền (mọi vai trò) không có `_exists`, qua quan hệ sang `core`, `office` chỉ nhận `visible: {_eq: true}` (xem 1.9); bảng phải có ở bước 3 (sau migration); không có `delete_permissions`, `event_triggers` |
| `service_account` | `true`: client bí mật `app-<tên>-svc` cho phần máy chủ (xem 1.5) | — |
| `events` | `kinds` (danh sách trắng của lõi), `webhook: {port, path}`, `retry` | `webhook.port` khác `port` (cổng webhook không có route ra ngoài) |
| `workflow` | `processes`: tệp BPMN `*.bpmn20.xml`; `forms`: `formKey` → tệp JSON Schema — quy trình chạy trên Flowable của lõi (1.10) | `formKey` mở đầu `<tên>.`; tệp có thật, trong thư mục ứng dụng; nội dung BPMN, form do `svc-workflow` kiểm ở bước 1 (danh sách trắng, 1.10) |

Không có bí mật nào trong manifest: header webhook và client secret do lệnh sinh lúc cài.

### 1.2. Lệnh làm gì

| # | Bước | Ghi vào đâu |
|---|---|---|
| 1 | Kiểm manifest | — |
| 2 | Image: có rồi thì thôi; không thì `docker build` (hoặc `docker pull` ảnh ghim digest) | Docker |
| 3 | CSDL: ghi `core.apps` (không đổi gì thì không ghi), tạo vai trò `moc_appdb_<schema>` và schema của nó, áp migration còn thiếu bằng vai trò đó (1.4), kiểm bảng khai trong manifest đã có | `core.apps`, `core.app_migrations` (sổ kiểm toán chuỗi băm ghi cả hai) |
| 4 | Bí mật còn thiếu: header webhook, client secret (giữ cái đã có) | `.moc-apps/<tên>.env` (0600) |
| 5 | Keycloak: client công khai `app-<tên>` chép từ `app-office` (PKCE S256, 5 mapper, chuyển hướng và đăng xuất chỉ dưới `/<đường>/*` — đổi `path` thì sửa theo); client dịch vụ `app-<tên>-svc` | Keycloak qua cổng quản trị nội bộ (như `moc tenant`) |
| 6 | Tệp chạy dựng từ tệp lõi + bản ghi các ứng dụng đã cài | `.moc-apps/` (dưới đây), `COMPOSE_FILE` trong `.env` |
| 7 | `docker compose up -d --no-deps apisix hasura app-<tên>`: compose chỉ tạo lại dịch vụ có cấu hình đổi; tệp route `.moc-apps/apisix.yaml` vừa đổi thì khởi động lại `apisix` và chờ cổng trả lời (#299) | Docker |
| 8 | Hasura: `hasura-cli metadata apply` thư mục metadata trộn trong container, kiểm bảng được track, trigger có mặt, không có gì không nhất quán; lỗi thì trả tệp chạy và metadata về như trước lần cài này | Metadata Hasura |

Manifest khai `workflow` thì lệnh có 9 bước: ở bước 1, `svc-workflow` kiểm gói quy trình trước mọi thay đổi (BPMN
độc, form sai bị từ chối khi chưa dựng image, chưa tạo schema, client nào); bước "quy trình" đứng ngay sau Keycloak
(bước 6) triển khai gói lên Flowable, các bước sau lùi một số. Chi tiết: 1.10.

Mọi thứ của ứng dụng nằm trong `.moc-apps/` của thư mục chạy (`.gitignore` bỏ qua), tệp của lõi không đổi một byte:

- `apisix.yaml`: [`platform/apisix/apisix.yaml`](../platform/apisix/apisix.yaml) chép **nguyên văn** (kể cả
  `global_rules`, plugin, khối lõi thêm sau này — vd tường lửa WAF), chèn upstream ngay sau `upstreams:` và route
  `GET`/`HEAD` ngay **trước** route bắt mọi đường `app-office`. Ứng dụng khai `events` có thêm route hook
  `POST /su-kien/<tên>` chỉ ở cổng hook 9081 (1.3). Không còn ứng dụng nào thì tệp giống hệt tệp lõi.
  APISIX gắn từng tệp và mỗi giây so `mtime`: lệnh ghi đè **tại chỗ** (cùng inode); lúc đang ghi tệp thiếu dấu
  `#END` nên APISIX giữ cấu hình cũ. APISIX có tự nạp lại tệp mới, nhưng lệnh không dựa vào đó: tệp này đổi thì sau
  bước 7 lệnh khởi động lại `apisix` và chờ cổng trả 200 (tối đa 90 giây), vì nạp lại nóng có lúc làm hỏng bộ nhớ
  của WAF (#299, [`platform/apisix/README.md`](../platform/apisix/README.md) mục WAF, "Hạn chế"). Trong vài giây đó
  cổng không trả lời, mọi trang của Signet cũng vậy; chạy lại lệnh mà không đổi gì thì không khởi động lại.
- `hasura-metadata/`: `db/metadata` chép nguyên văn, thêm một tệp mỗi bảng của ứng dụng (một dòng `!include` cuối
  `tables.yaml`) và khóa `event_triggers` cuối `core_app_events.yaml`. Image `cli-migrations` của Hasura áp lại thư
  mục này mỗi lần khởi động, nên phần của ứng dụng sống qua khởi động lại (thêm qua Metadata API thì mất).
- `docker-compose.apps.yml`: tệp phủ — bind mount của `apisix`, `hasura` trỏ sang hai mục trên (compose gộp
  `volumes` theo đường trong container), `env_file` bí mật header cho `hasura`, service `app-<tên>` (profile `app`,
  chỉ mạng `apps` — tới được APISIX, không tới được dịch vụ lõi nào khác —, không mở cổng, rootfs chỉ đọc,
  `cap_drop: ALL`, `no-new-privileges`, giới hạn bộ nhớ và 1 CPU).
  `make up`, reconciler và mọi lệnh `docker compose` nhận tệp này qua `COMPOSE_FILE` trong `.env`.
- `apps/<tên>.json`: bản ghi đã kiểm (manifest, SQL migration, image) — trạng thái mong muốn.

`moc app sync [--files]` dựng lại các tệp trên từ bản ghi (lõi vừa đổi, tệp bị sửa tay); `make up` gọi trước và sau
khi khởi động, `make install` gọi sau khi chép lõi mới vào thư mục cài.

### 1.3. Sự kiện của lõi

Lõi phát một luồng sự kiện **đã làm sạch** cho ứng dụng: bảng `core.app_events` (migration `1792281603200`) nhận một
dòng cho mỗi `office.document_events` thuộc **danh sách trắng** — `office.document.received`, `.registered`,
`.issued` — của văn bản **không hạn chế** (F3.7: văn bản hạn chế không lộ cả sự tồn tại), đúng 5 cột `id`,
`tenant_id`, `document_id`, `kind`, `occurred_at`: không ghi chú, không số ký hiệu, không người làm.

Mỗi ứng dụng khai `events` có một Hasura Event Trigger `app_<tên>` trên bảng đó: Hasura gọi
`http://apisix:9081/su-kien/<tên>`, kèm header `X-Moc-Hook-Secret` lấy từ biến môi trường của Hasura
(`value_from_env`, giá trị trong `.moc-apps/hasura.env`, không nằm trong metadata). Hasura chỉ ở mạng `moc`, container
ứng dụng chỉ ở `apps`, nên không tới thẳng nhau: 9081 là cổng hook của APISIX — có trong `node_listen`, không publish
ra máy chủ; route hook có `vars: [["server_port", "==", "9081"]]` nên cổng công khai 9080 không khớp (404), đúng một
đường `POST`, `proxy-rewrite` về đúng `http://app-<tên>:<port><path>` của manifest. APISIX không gỡ, không thêm header:
ứng dụng vẫn tự kiểm `X-Moc-Hook-Secret`. Như mọi yêu cầu qua cổng, thân sự kiện đi qua WAF (5 cột, không chữ tự
do). Thân là **thân sự kiện chuẩn** của Hasura, không biến đổi:
`{id, created_at, trigger: {name}, table: {schema: core, name: app_events}, event: {op: INSERT, data: {old: null,
new: {5 cột}}, session_variables: null}, delivery_info}`. `session_variables` là `null` vì hàm chép của lõi xóa người
làm (`hasura.user`) trong lúc ghi `core.app_events`. Mọi loại trong danh sách trắng đều tới mọi ứng dụng nghe sự kiện;
ứng dụng tự bỏ loại không khai — lõi đặt `MOC_APP_EVENT_KINDS` (các `events.kinds`, cách nhau dấu phẩy) cho container.
Webhook lỗi hoặc trả khác 2xx thì Hasura gửi lại theo `retry` (mặc định 5 lần, cách 10 giây): giao **ít nhất một lần**,
ứng dụng chống trùng bằng `event.data.new.id`. Muốn biết thêm (số ký hiệu, trích yếu) thì hỏi GraphQL bằng token của
người dùng — Hasura xét quyền như mọi lần đọc khác.

Đã đo trên Hasura v2.51 thật (bộ thử tích hợp của việc này, chưa có trong CI): giá trị header bí mật không có trong
`hdb_catalog.event_invocation_logs` và không có trong nhật ký container Hasura (`docker logs`) sau các lần giao. Không
dùng `request_transform`: khi trigger có biến đổi, Hasura v2.51 ghi cả yêu cầu gốc, kèm header bí mật, vào nhật ký
container.

### 1.4. Migration và mô hình tin cậy

**Cài một ứng dụng nghĩa là quản trị viên tin mã của ứng dụng đó**, như cài một gói phần mềm: container của ứng dụng
chạy mã của nó trên máy của lõi, mã không bị kiểm. Mạng thì đã tách: container chỉ ở mạng `apps`, tới lõi duy nhất qua
APISIX. Các kiểm dưới đây thu hẹp những gì SQL và manifest của ứng dụng làm được với CSDL và Hasura; chúng không biến
một ứng dụng không đáng tin thành an toàn.

**Vai trò CSDL riêng.** Mỗi ứng dụng có một vai trò PostgreSQL `moc_appdb_<schema>`: không superuser, không
`CREATEDB`, `CREATEROLE`, `BYPASSRLS`, `REPLICATION`, không là thành viên vai trò nào, không mật khẩu, `NOLOGIN` trừ lúc
chạy migration. Nó làm chủ schema của ứng dụng, quyền duy nhất ngoài đó là gọi `moc_app.migration_done` — không quyền
gì trên `core`, `office`, `personal`. Migration chạy bằng `psql -U moc_appdb_<schema>` (socket Unix trong container
`postgres`): **session user là vai trò của ứng dụng**, không phải `SET ROLE` từ superuser, nên `RESET ROLE`, `SET
SESSION AUTHORIZATION` trong SQL động không thoát ra được. SQL gửi dạng base64, giải mã rồi `EXECUTE` trong một giao
dịch (`psql` không diễn giải lệnh `\` nào; `COMMIT` trong đó bị từ chối). Không `REASSIGN OWNED`: đối tượng của ứng
dụng thuộc vai trò của ứng dụng mãi.

**Kiểm trước khi `COMMIT`** (`moc_app.migration_done`, migration `1792281603200`), sai thì cả giao dịch hủy, bước 3 báo
lỗi, không còn lại gì:

- vai trò của ứng dụng không làm chủ gì ngoài schema của nó (cả large object, quyền mặc định toàn cục); trong schema
  không có đối tượng của ai khác;
- biểu thức lưu trong schema — view, rule, `DEFAULT`, `CHECK`, chỉ mục, trigger, policy, domain, toán tử, aggregate —
  chỉ đọc bảng trong schema, chỉ gọi hàm trong schema hoặc hàm có sẵn của PostgreSQL không đọc dữ liệu (đọc thẳng cây
  biểu thức: `pg_depend` không ghi phụ thuộc vào đối tượng có sẵn). Cột tự tăng dùng `generated … as identity`;
- không view `security_invoker`, không `CAST` trên kiểu của ứng dụng;
- hàm, thủ tục của ứng dụng thành `SECURITY DEFINER`: Hasura (nối bằng superuser) gọi tới thì chạy bằng quyền của vai
  trò ứng dụng, không bằng quyền của Hasura.

Đọc hay ghi bảng của lõi, tạo bảng, schema, vai trò chỗ khác, gắn trigger vào bảng của lõi, `ALTER DEFAULT
PRIVILEGES`, `GRANT` cho vai trò khác, `COPY … PROGRAM`, `lo_import`: PostgreSQL chặn hoặc kiểm trên từ chối
(`db/tests/test_app_registry.py`, 32 ca SQL; chạy trên PostgreSQL thật khi `MOC_IT=1`). Migration đã áp mà nội dung đổi:
lệnh từ chối — viết migration mới. Bảng ứng dụng không gắn được trigger `core.audit()` của lõi (vai trò không thấy
`core`); sổ kiểm toán ghi `core.apps`, `core.app_migrations`.

**Ranh giới thật** — cái đã có, cái chưa có:

| Đã có | Chưa có |
|---|---|
| Vai trò CSDL riêng như trên; ứng dụng không có mật khẩu CSDL nào | Các ứng dụng chung một mạng `apps`: tới được nhau, tới cổng hook 9081 (webhook của ứng dụng khác vẫn đòi bí mật header của nó), cổng trạng thái 7085 và chỉ số 9091 của APISIX — không có chính sách mạng riêng cho từng ứng dụng |
| Container chỉ ở mạng `apps` (`internal`, không ra Internet), nơi chỉ có APISIX của lõi: không tới được PostgreSQL, Hasura, Keycloak, svc-files hay dịch vụ lõi nào khác; mọi lời gọi vào lõi qua cổng — kiểm token, giới hạn tốc độ, WAF như trình duyệt (`scripts/tests/test_mang_ung_dung.py`, bước 5 của `make demo-cai-ung-dung`) | Trong cổng, ứng dụng là một client như trình duyệt: gọi được mọi route công khai mà token của nó cho phép |
| Không có khóa quản trị Hasura: giá trị `environment` chép nguyên văn, không nội suy `${…}` từ `.env` của lõi | Mã trong container không bị kiểm: nó làm được mọi thứ một tiến trình ở mạng `apps` làm được |
| Người dùng chỉ đọc bảng ứng dụng theo quyền Hasura khai trong manifest, có lọc đơn vị (1.1); điều kiện trong quyền không đọc được dữ liệu lõi (1.9) | Đúng sai của quyền đó (ngoài các điều lõi kiểm) là việc của người viết manifest — lõi không biết một cột nhạy cảm hay không |
| Phần máy chủ chỉ có vai trò `app_<tên>` (1.5) | `app_<tên>` thêm dòng với `check: {}` thì lõi tin phần máy chủ ghi đúng `tenant_id` |

**Gỡ không xóa dữ liệu**: schema, bảng, các dòng, vai trò CSDL còn nguyên; `core.apps.removed_at` ghi lúc gỡ, đường
của ứng dụng được trả lại. Cài lại thì dữ liệu cũ hiện lại, migration không áp lại.

### 1.5. Danh tính dịch vụ

`service_account: true`: client bí mật `app-<tên>-svc`, chỉ bật client credentials (không luồng trình duyệt, không
luồng mật khẩu), token sống 5 phút, mang claim Hasura cố định: vai trò `app_<tên>` (gạch nối thành gạch dưới), không
đơn vị, người làm `app:<tên>` (sổ kiểm toán ghi tên này). Vai trò `app_<tên>` chỉ có quyền ứng dụng khai cho nó trên
bảng của chính nó — không đọc văn bản, không đọc gì của lõi. Container nhận `MOC_CLIENT_ID`, `MOC_CLIENT_SECRET`,
`MOC_HOOK_SECRET` qua `env_file`; `MOC_KEYCLOAK_INTERNAL_URL`, `MOC_GRAPHQL_INTERNAL_URL` là `http://apisix:9080`,
`http://apisix:9080/v1/graphql` — container chỉ tới được APISIX, nên lấy token ở route `dang-nhap` (giới hạn
`MOC_RATE_LOGIN_PER_MIN` theo IP của container, chung cho mọi lần lấy token của ứng dụng đó) và gọi GraphQL ở route
`graphql` (kiểm token ở biên, `MOC_RATE_API_PER_MIN` mỗi token), cùng WAF như trình duyệt. Mất tệp bí mật thì lần
cài sau sinh bí mật mới và dựng lại client dịch vụ.

### 1.6. Vị trí trong GitOps

Ứng dụng cài bằng manifest là **trạng thái vận hành của từng bản chạy**, như đơn vị hay tài khoản — không phải cấu
hình lõi trong git: bản ghi và bí mật nằm trong `.moc-apps/`, phần đã áp nằm trong CSDL (`core.apps`). Mã của ứng
dụng (`apps/<thư mục>/`) vẫn ở trong git như mọi mã khác; cài hay không là quyết định của từng bản chạy.
Reconciler (`scripts/reconcile.py`) **không** cài, gỡ hay kéo mã ứng dụng nào: mỗi lượt chỉ dựng lại tệp chạy khi
lõi vừa đổi (GitOps áp commit mới) hoặc tệp bị sửa, rồi áp lại phần còn thiếu; container ứng dụng mất thì dựng lại
như mọi dịch vụ khác (tệp phủ nằm trong `COMPOSE_FILE`).

### 1.7. Ví dụ: Bảng tin đơn vị

`apps/bang-tin`: văn bản vừa vào sổ, vừa phát hành trong đơn vị, cập nhật theo sự kiện của lõi. Mở ở
`${MOC_PUBLIC_URL}/bang-tin/`; đã đăng nhập Văn phòng điện tử thì vào thẳng (client `app-bang-tin`, PKCE S256,
`response_mode=fragment`: mã cấp quyền không tới máy chủ nào). Mỗi người chỉ thấy tin của văn bản mình được xem —
quyền đọc `bang_tin.tin` lọc theo `document.visible`, đúng quy tắc `office.document_visible` của lõi.

| Phần | Ở bang-tin |
|---|---|
| Manifest | [`apps/bang-tin/app.yaml`](../apps/bang-tin/app.yaml): `/bang-tin`, cổng 8080 (trang), 8081 (webhook), 96 MiB, `service_account`, nghe `registered`, `issued` |
| Image | Python thư viện chuẩn trên `python:3.13.16-slim` ghim digest (cùng image `svc-files`), không root (10001), bản dựng cho trình duyệt của `oidc-client-ts` lấy từ npm lúc dựng |
| Máy chủ | [`server.py`](../apps/bang-tin/server.py): trang tĩnh, CSP `script-src 'self'`, nhật ký không ghi chuỗi truy vấn; `POST /su-kien` so header bí mật thời gian hằng, đọc thân chuẩn của Hasura (`event.data.new`), bỏ loại không nghe (200), ghi tin bằng token dịch vụ (`insert_bang_tin_tin`), trùng `event_id` là đã ghi, lỗi → 503 để Hasura gửi lại |
| CSDL | `migrations/0001_tin`, chạy bằng vai trò `moc_appdb_bang_tin`: `bang_tin.tin` (`event_id` khóa chính = `core.app_events.id`; không khóa ngoại tới `core`, `office` — vai trò không thấy hai schema đó, và nộp lưu gỡ văn bản khỏi CSDL nghiệp vụ; không trigger `core.audit()` — sự kiện gốc đã ở sổ kiểm toán qua `office.document_events`) |
| Quyền | clerk, staff, manager, director đọc 4 cột, lọc đơn vị và `document.visible`; quan hệ `document` một chiều về `office.documents`; chỉ `app_bang_tin` thêm dòng; không ai sửa, xóa |

```
office.document_events ──trigger──► core.app_events ──Event Trigger──► APISIX :9081 /su-kien/bang-tin
 (lõi ghi khi vào sổ, phát hành)    (danh sách trắng,     (header bí mật,      │ (cổng hook, không publish)
                                     không hạn chế)        thử lại)            ▼
                                                                   app-bang-tin:8081/su-kien  (mạng apps)
                                                                               │ token client credentials qua
                                                                               ▼ APISIX :9080 (app-bang-tin-svc)
trình duyệt ── /bang-tin/ ──► APISIX ──► app-bang-tin:8080       APISIX :9080 /v1/graphql ──► Hasura ── bang_tin.tin
            ── /v1/graphql (token người dùng) ──► Hasura ── bang_tin_tin { document { symbol summary } }
```

Kiểm: `apps/bang-tin/tests` (`node --test` 14, `unittest` 15, trong `make test`); `scripts/tests/test_ung_dung.py`
49, `test_mang_ung_dung.py` 8 (mạng `apps`, cổng hook), `test_yaml_nho.py` 6; `db/tests/test_app_registry.py` 13
hàm (44 ca, PostgreSQL và Hasura thật khi `MOC_IT=1`, job CI `db` có đặt); `make demo-cai-ung-dung` trên hệ thống đang
chạy (bước CI ở phần `luong-chinh` của job `chay-thu`).

### 1.8. Bằng chứng: lõi không đổi

`make demo-cai-ung-dung` (cần `make seed`): `--dry-run` không đổi gì; cài; mở `/bang-tin/` qua APISIX; đăng nhập Văn
phòng điện tử rồi vào Bảng tin không hỏi lại mật khẩu; câu GraphQL của trang chạy trên bảng của ứng dụng; Danh mục ứng
dụng của chuyên viên có Bảng tin, chuyên viên không đọc được băm manifest; văn thư vào sổ một văn bản đến thường và một
văn bản hạn chế → lãnh đạo đơn vị thấy tin của văn bản thường, văn bản hạn chế không có trong luồng sự kiện; từ trong
container `app-bang-tin` chỉ mở được kết nối tới `apisix:9080` (Keycloak, Hasura, PostgreSQL, svc-files: không),
`POST /su-kien/bang-tin` ở cổng công khai trả 404; cài lại không tạo gì mới (cùng container, `.moc-apps/` không đổi
một byte; băm manifest lãnh đạo đơn vị thấy = `sha256sum apps/bang-tin/app.yaml`, lúc cài, lúc cập nhật không đổi); gỡ →
route, client, trigger, container mất, dữ liệu còn, tệp chạy APISIX giống hệt tệp lõi, Danh mục ứng dụng: chuyên viên
không còn thấy Bảng tin, lãnh đạo đơn vị thấy "Đã gỡ"; cuối cùng `git status` trước và sau giống hệt và
`git diff --stat` trống.

### 1.9. Giới hạn và rủi ro

Rủi ro (xem cả bảng ranh giới ở 1.4):

- **Tin mã của ứng dụng.** Mã trong container không bị kiểm. Container chỉ ở mạng `apps` nên chỉ tới được APISIX:
  mọi lời gọi vào lõi qua cùng kiểm token, giới hạn tốc độ, WAF như trình duyệt; dịch vụ lõi tin "đã ở trong mạng
  nội bộ" (mạng `moc`) không thấy ứng dụng. Các ứng dụng vẫn chung một mạng `apps` (tới được nhau, tới cổng hook 9081
  — webhook của ứng dụng khác đòi bí mật header của nó), không có chính sách mạng riêng từng ứng dụng. Chưa có cách
  cài ứng dụng không đáng tin.
- **Quyền thêm của `app_<tên>` có thể là `check: {}`** (như bang-tin): lõi tin phần máy chủ ghi đúng `tenant_id` của
  sự kiện. Phần máy chủ ghi sai đơn vị thì người dùng đơn vị đó thấy dòng sai.
- **Quyền đọc của người dùng là do manifest khai.** Hasura chạy điều kiện trong quyền bằng quyền admin: `_exists`,
  `<quan hệ>_aggregate` hay điều kiện đi qua quan hệ sang `office.documents` đọc được văn bản của mọi đơn vị, kể cả
  văn bản hạn chế — quyền của bảng đích không áp. Nên lõi kiểm cả cây điều kiện của mọi vai trò: có lọc đơn vị (1.1),
  không `_exists`; qua quan hệ sang `core`, `office`, hay quan hệ khóa ngoại một cột (lõi không biết bảng đích) chỉ
  nhận đúng `visible: {_eq: true}` — luật đọc văn bản của lõi, chạy theo phiên người xem; qua quan hệ sang bảng của
  chính ứng dụng thì kiểm tiếp. Ngoài các điều đó, cột nào nhạy cảm, ai đọc dòng nào là việc của người viết manifest.
- **Mọi ứng dụng nghe sự kiện nhận mọi loại trong danh sách trắng**, không chỉ loại mình khai (Hasura không lọc trigger
  theo giá trị cột): 5 cột đã làm sạch của mọi văn bản không hạn chế trong mọi đơn vị.
- **Văn bản bật hạn chế sau khi đã phát sự kiện**: dòng đã gửi không thu hồi được (người dùng vẫn không đọc được tin
  đó vì quyền lọc theo `document.visible`).
- **Tệp chạy là bản chép**: lõi đổi `platform/apisix/apisix.yaml` hay `db/metadata` mà chưa chạy `moc app sync`
  (`make up`, reconciler, `make install` gọi sẵn) thì `.moc-apps/` vẫn chạy bản cũ của tệp lõi.
- **Băm thư mục ứng dụng gồm mọi tệp** (cả README, tests): sửa một tệp không thuộc image cũng dựng image mới.
- **Kiểm migration đọc cây biểu thức** của PostgreSQL 16 (`:funcid`, `:relid`…): đổi bản PostgreSQL lớn thì chạy lại
  `db/tests/test_app_registry.py` trước.

Giới hạn:

- Một ứng dụng một container, một trang dưới một đường; không có route API riêng qua APISIX — API của ứng dụng là
  GraphQL trên bảng của nó và các đường có sẵn của lõi (`/v1/graphql`, `/api/files`, `/api/workflow/<tên>/…` khi
  khai `workflow` — 1.10).
- Không có Action, remote schema, cron trigger cho ứng dụng; không quan hệ từ bảng của lõi sang bảng ứng dụng.
- Danh sách sự kiện cố định ở lõi (3 loại văn bản); thêm loại là sửa migration của lõi. Không phải trục streaming:
  không đọc lại từ một vị trí, không nhóm người nghe, không bảo đảm thứ tự; mỗi ứng dụng một webhook.
- Migration chỉ đi lên; gỡ không xóa schema, vai trò CSDL. Đổi schema của ứng dụng đã cài: không được. Hàm của ứng dụng
  luôn là `SECURITY DEFINER` của vai trò ứng dụng; bảng ứng dụng không gắn được trigger sổ kiểm toán của lõi.
- `.moc-apps/` chứa bí mật và bản ghi, không vào `moc backup`: chép cùng `.env` khi chuyển máy (CSDL có `core.apps`
  và dữ liệu nhưng không có SQL migration, bí mật). `moc backup` ghi tên vai trò `moc_appdb_*` vào manifest và tạo lại
  chúng trước khi khôi phục sang máy mới.
- Bước 7 tạo lại `apisix`, `hasura` ở lần cài đầu (bind mount mới) và khi bí mật header đổi: cổng gián đoạn vài
  giây, Hasura khoảng 15 giây.
- Chưa có giao diện quản trị: cài, gỡ chỉ bằng dòng lệnh; trang Danh mục ứng dụng (`/ung-dung`) chỉ để xem, không
  dò sức khỏe container của ứng dụng. Không gian cá nhân (`apps/ca-nhan`) chưa chuyển sang manifest: vẫn là
  một phần của lõi, cắm theo cách làm tay (mục 3).
- Với Keycloak, Hasura, APISIX thật, lệnh chỉ được kiểm bằng màn `make demo-cai-ung-dung` (bước CI ở phần
  `luong-chinh` của job `chay-thu`); test trong `scripts/tests` không gọi dịch vụ thật.

### 1.10. Quy trình của ứng dụng (`workflow`, #301)

Ứng dụng mang quy trình nghiệp vụ của riêng nó (BPMN) và form (JSON Schema) mà không cần máy chủ nghiệp vụ, không cần
bảng: lõi triển khai quy trình lên chính Flowable của `svc-workflow`, kiểm dữ liệu form, giao việc theo đơn vị và
phòng, rồi mở một API chung cho trang của ứng dụng. Ứng dụng mẫu: Đơn nghỉ phép (`apps/nghi-phep`, mục 7).

```yaml
workflow:
  processes: [workflow/don-nghi-phep.bpmn20.xml]      # đường tương đối với app.yaml
  forms:
    nghi-phep.don: forms/don.json                      # formKey → JSON Schema 2020-12
    nghi-phep.duyet: forms/duyet.json
```

**Cài, cài lại, gỡ.** `moc app install` gói các tệp khai (nội dung lưu cả trong bản ghi `.moc-apps/apps/<tên>.json`,
nên `moc app sync` và hoàn tác dựng lại được gói dù thư mục nguồn đổi) thành zip, đưa qua stdin cho lệnh chạy trong
container `svc-workflow`:

```bash
docker compose exec -T svc-workflow python -m svc_workflow.apps.deploy check|install <tên>   # stdin: zip base64
docker compose exec -T svc-workflow python -m svc_workflow.apps.deploy remove|purge <tên>
```

Lệnh lấy thông tin đăng nhập Flowable đúng như lúc dịch vụ khởi động (`Settings.from_env(with_secrets(…))`: mật khẩu
`rest-admin` trong két OpenBao, đọc bằng AppRole của `svc-workflow`), không qua dòng lệnh hay biến môi trường của người
chạy. Gói hợp lệ thành **một** deployment tên `app/<tên>@<12 ký tự đầu SHA-256 nội dung>`, tài nguyên đặt tên theo khóa:
`<processKey>.bpmn20.xml`, `<formKey>.json` và mục lục `moc-app.json`. Deployment mới nhất của ứng dụng đã cùng tên thì
không triển khai lại — cài lại không đổi gì không thêm phiên bản định nghĩa quy trình nào. Gói khác thì thành phiên bản
mới: đơn bắt đầu sau đó theo bản mới; đơn đang chạy đi tiếp theo BPMN cũ, việc của nó kiểm theo form của chính
deployment cũ. Bước nào sau bước quy trình lỗi (tệp chạy, container, Hasura) thì quy trình về như trước lần cài này: cài
lại gói của lần cài trước, chưa có thì tạm dừng — không để BPMN, form mới chạy khi trang, route còn bản cũ hay chưa có
(#332). Tệp chạy, container giữ như lúc lỗi, chạy lại thì làm tiếp; riêng bước Hasura trả cả tệp chạy về. Lần cài dở đầu
tiên ghi bản ghi trước nó vào `.moc-apps/truoc-khi-cai/<tên>.json`: lỗi thêm lần nữa vẫn hoàn tác về đó, không về bản
ghi lần dở để lại; cài xong, hoàn tác xong hay gỡ thì xóa tệp này.

`moc app remove` (và manifest bỏ mục `workflow`) **tạm dừng** (suspend) mọi định nghĩa quy trình có khóa `<tên>.…` cùng
các phiên đang chạy — không xóa deployment: lịch sử đơn (`act_hi_*`), biến, đơn đang dở còn nguyên trong Flowable, như
schema CSDL của ứng dụng gỡ không bị xóa. API coi ứng dụng là đã gỡ (`404 app_not_installed`) khi không định nghĩa nào
của deployment mới nhất còn chạy. Cài lại thì bật lại, đơn đang dở làm tiếp. Khi gỡ, bước quy trình chạy trước bước xóa
client Keycloak: lỗi thì client còn nguyên, chạy lại `moc app remove` gỡ tiếp (#332).

`moc app remove <tên> --purge-workflow` (#325) xóa hẳn thay cho tạm dừng: svc-workflow (`deploy purge`) tạm dừng như
trên rồi xóa mọi deployment `app/<tên>@…` kèm `cascade` — định nghĩa, đơn (cả đơn đang dở), việc, timer, biến, lịch sử
(`act_hi_*`) của ứng dụng không còn trong Flowable, không hoàn tác được. Bước này vẫn chạy trước bước xóa client
Keycloak; lỗi giữa chừng thì deployment còn lại đã tạm dừng, chạy lại lệnh xóa nốt. Cờ dùng được cả với ứng dụng đã gỡ
từ trước (khi đó lệnh chỉ làm bước này) và với quy trình đã bỏ khỏi manifest. Schema CSDL của ứng dụng và tệp đính kèm
đã tải lên svc-files giữ nguyên.

**Kiểm BPMN theo danh sách trắng** (`svc_workflow/apps/bpmn.py`). BPMN của ứng dụng chạy trong cùng động cơ với quy
trình Văn phòng điện tử và bằng quyền của động cơ: `scriptTask` chạy mã, `serviceTask` gọi lớp Java hay bean, listener
chạy khi qua một bước, biểu thức `${…}` (JUEL) gọi được phương thức của mọi đối tượng trong ngữ cảnh (đọc, sửa quy
trình của đơn vị khác). Flowable còn tính biểu thức ở tên việc, `documentation`, `formKey`, hạn, người được giao. Nên
chỉ nhận đúng những gì một quy trình duyệt cần; mọi thứ khác bị từ chối, lời báo tiếng Việt kèm tệp, dòng, phần tử:

| Phần | Nhận | Không nhận |
|---|---|---|
| Phần tử | `definitions`, `process` (đúng một mỗi tệp), `startEvent` (đúng một), `endEvent`, `userTask`, `exclusiveGateway`, `parallelGateway`, `sequenceFlow`, `conditionExpression`, `documentation`, `boundaryEvent` chứa `timerEventDefinition` chứa `timeDuration` (#325); sơ đồ BPMN DI (`bpmndi`, `dc`, `di` theo namespace, tiền tố gì cũng được) | `scriptTask`, `serviceTask`, `sendTask`, `receiveTask`, `businessRuleTask`, `callActivity`, `subProcess`, `boundaryEvent` không phải timer, `timeDate`, `timeCycle`, message, signal, `extensionElements`, listener, mọi phần tử của namespace khác |
| Thuộc tính | Chỉ các thuộc tính liệt kê cho từng phần tử, giá trị theo mẫu hẹp (id, số, chữ không có `${`/`#{`) | `flowable:class`, `expression`, `delegateExpression`, `resultVariable`, `skipExpression`… và mọi thuộc tính `activiti:` |
| Điều kiện | `${bien == 'chuoi'}`, `!=`, nối bằng `&&` hoặc `||`; biến là trường **bắt buộc** của một form trong manifest. So theo kiểu trường của form (#325): trường số so với số viết liền (`${soNgayLam > 3}`, cả `<`, `<=`, `>=`, `==`, `!=`), trường `format: date` so với ngày `'YYYY-MM-DD'`, trường chữ chỉ `==`, `!=` với chuỗi | Gọi hàm, thuộc tính, ngoặc, `#{…}`; số với trường chữ, chuỗi với trường số, so lớn nhỏ trên trường chữ; trường khai hai kiểu khác nhau ở hai form |
| Timer | `boundaryEvent` gắn vào `userTask` (`attachedToRef`), `cancelActivity` `true` (rời bước, vd chuyển cấp trên) hay `false` (bước vẫn chờ), đúng một `timeDuration` hằng ISO 8601 từ `PT1M` tới `P365D` (`P2D`, `PT4H`, `P1DT12H`); không luồng vào, luồng ra không điều kiện và chỉ tới `userTask` hay `endEvent`; timer không ngắt chỉ tới `endEvent` hay `userTask` không gắn timer; các timer không nối thành vòng (việc A quá hạn sang B, B quá hạn về A) | Biểu thức trong `timeDuration`, timer ở sự kiện bắt đầu, gắn vào cổng, `flowable:businessCalendarName`; luồng từ timer quay về chính việc nó gắn, timer không ngắt tới việc có timer (mỗi lần bắn thêm một nhánh, số việc nhân đôi) |
| Ai làm việc | `flowable:candidateGroups` chỉ `t:${tenantId}:<vai trò>` hoặc `t:${tenantId}:d:${departmentId}:<vai trò>` (vai trò của realm: `clerk`, `staff`, `manager`, `director`, `tenant_admin`), cách nhau bằng dấu phẩy; `flowable:assignee` chỉ `${initiator}` | Nhóm, người cố định hay tính bằng biểu thức khác |
| Form, hạn | `flowable:formKey` bắt buộc ở sự kiện bắt đầu và mọi `userTask`, dạng `<tên>.<khóa>`, có trong `workflow.forms`; `flowable:dueDate` chỉ khoảng ISO 8601 viết sẵn (`P3D`, `PT24H`); `flowable:initiator` chỉ `initiator` | — |
| Tệp | UTF-8, tối đa 512 KB | `<!DOCTYPE`, `<!ENTITY` (thực thể ngoài đọc được tệp của máy chủ, thực thể lồng làm nổ bộ nhớ), chỉ thị xử lý `<?…?>` |

Process id (= `processKey`) phải dạng `<tên>.<khóa>`: ứng dụng không chạm được quy trình Văn phòng điện tử hay của ứng
dụng khác. Process id tối đa 22 ký tự: Flowable đặt id định nghĩa `<khóa>:<phiên bản>:<uuid>`, chuỗi đó quá 64 ký tự
thì id chỉ còn uuid, lõi không còn biết việc thuộc ứng dụng nào (22 ký tự vừa tới phiên bản 9999). Gói còn bị từ chối
khi hai tệp cùng process id, khi có tệp không khai.

**Kiểm form** (`svc_workflow/apps/forms.py`). Lúc cài, form phải là JSON Schema 2020-12 hợp lệ, `type: object`,
`additionalProperties: false` (mọi biến ghi vào quy trình đều được khai); tên trường dạng camelCase (là tên biến
Flowable), không trùng biến hệ thống `tenantId`, `departmentId`, `initiator`, cũng không trùng tên Flowable dành sẵn
trong biểu thức `execution`, `task`, `authenticatedUserId`, `currentTenantId` (điều kiện của BPMN đọc ra giá trị của
động cơ chứ không phải giá trị gửi lên, #330), không trùng 16 từ khóa của biểu thức JUEL `and`, `or`, `not`, `le`,
`empty`… (`EL_KEYWORDS`: điều kiện `${le == 'x'}` là lỗi cú pháp); mỗi trường một giá trị đơn (chuỗi, số, đúng/sai —
biến Flowable không chứa đối tượng, mảng); `format` chỉ `date`, `uuid`; `$ref` chỉ trỏ trong chính tệp,
dạng JSON Pointer (`#/…`; giải
`%XX` cả chuỗi rồi mới tách theo `/` như jsonschema, chỉ số mảng không có số 0 đầu), tới đúng một schema, không vòng,
lồng tối đa 16 tầng; `$id`, `$anchor`, `$dynamicAnchor` chỉ khai ở gốc form (dưới gốc chúng đổi chỗ `#/…` trỏ tới);
`x-moc-range` là các cặp hai trường `format: date`; tối đa 256 KB, không có `NaN`, `Infinity`; đối tượng và mảng lồng
nhau tối đa 32 tầng, schema lồng nhau cũng tối đa 32 tầng tính cả qua `$ref` (jsonschema đi đệ quy từng tầng khi kiểm
dữ liệu gửi lên, #386); không dùng `patternProperties`, `propertyNames` (mẫu chạy trên mọi khóa gửi lên, kể cả khóa
thừa). `pattern` chạy bằng `re` của Python, quay lui, ngay trong vòng sự kiện của svc-workflow: mẫu quay lui bùng nổ
(ReDoS, vd `^(a+)+$`) với vài chục ký tự làm đứng cả dịch vụ,
kể cả Action của Văn phòng điện tử. Nên lúc cài không nhận mẫu lặp lồng trong lặp (trừ lặp đúng n lần như
`(,[0-9]{3})*`), có `|` hay tham chiếu ngược (`\1`) trong phần lặp, dài quá 512 ký tự. Phần lặp nối nhau vẫn tốn thời
gian đa thức, và jsonschema kiểm bằng `re.search`: mẫu không neo `^` thử lại ở mọi vị trí, `a+$` đã tốn bình phương độ
dài chuỗi. Lõi ước lượng số bước quay lui: tích (cận trên − cận dưới + 1) của các phần lặp không cố định và số nhánh của
mỗi `|`, nhân độ dài chuỗi L cho mỗi phần lặp không chặn trên (`+`, `*`, `{n,}`) và thêm L nếu không neo `^`; quá 10^7
bước (khoảng 30 ms) thì không nhận, cả form có trần 3·10^7 bước cho một lần gửi: mỗi schema con jsonschema đi qua tính
3000 bước (khoảng 7 µs) cộng số bước của `pattern` ở đó, đích ở `$defs` tính một lần cho mỗi chỗ `$ref` trỏ tới — nên cả
`$ref` lồng nhau không có `pattern` nào (`allOf` mười `$ref` tới tầng sau, bốn tầng) cũng không nhận (#323). Khi số bước
tăng theo L, `pattern` phải có `maxLength` ngay cạnh (cùng một schema) làm L; lúc nhận dữ liệu, chuỗi dài quá
`maxLength` đó không chạy `pattern` (chỉ báo `maxLength`). Mẫu không có chỗ quay lui (lớp ký tự cấm, `^20[0-9]{2}-`) hay
neo `^` với phần lặp có chặn (`^[A-Z]{2,5}$`, `^[^@\s]{1,64}@[^@\s]{1,63}\.[a-z]{2,10}$`) không cần `maxLength`;
`^\S.*$` cần. Lúc nhận dữ liệu, giá trị mảng hay đối tượng báo `type` ngay mà không chạy schema (không ghi được thành
biến); còn lại lõi kiểm bằng đúng `schemas.FormSchema` của form tiếp nhận văn bản đến (mã lỗi như
[`schemas/README.md`](../schemas/README.md)) cộng `x-moc-range` (trường sau trước trường trước → mã `x-moc-range` ở
trường sau; kiểm sau cùng, bỏ qua khi một trong hai trường đã có lỗi). Chỉ trường đã khai, có mặt và khác `null` được
ghi thành biến, giữ kiểu (chuỗi, long, double, boolean).

**Trường tệp đính kèm** (#325): `{"type": "string", "format": "uuid", "x-moc-file": {"maxMB": 10, "mime":
["application/pdf"]}}`. `mime` khác rỗng, chỉ `application/pdf`, `image/jpeg`, `image/png` (không HTML, SVG, tệp
Office có macro); `maxMB` số nguyên 1–20, mặc định 10; tối đa 5 trường tệp một form, mỗi trường một tệp. Một tên trường
là tệp ở form này thì phải là tệp ở mọi form của gói, và không dùng được trong điều kiện rẽ nhánh. Trang của ứng dụng
tải tệp lên `POST /api/files` của svc-files (quét ClamAV, như Không gian cá nhân) rồi gửi id tệp trong `data`;
`schema-form.js` của các ứng dụng mẫu làm sẵn việc này: trường có `x-moc-file` thành ô chọn tệp, kiểm loại và cỡ
trước khi tải, gửi form thì chờ tệp đang tải xong. Danh sách đơn, việc trả thêm `files` (tên, loại, cỡ của từng tệp)
để trang hiện tên tệp thay cho id. Lúc gửi form, lõi kiểm tệp có trong đơn vị, do chính người gửi tải lên (dùng lại
cho đơn khác cũng được), không mã hóa, đúng loại và cỡ; sai điều nào cũng chỉ
`{"<trường>": "x-moc-file"}`, không nói vì sao. Flowable chỉ giữ id tệp. Người gửi đơn và người có, hoặc đã có, việc
trong đơn tải được tệp; tệp ở lại khi đơn bị từ chối hay bị hủy. svc-workflow lấy tệp qua đường nội bộ
`GET /internal/app-files/<id>` của svc-files bằng token dịch vụ; tệp mã hóa hay đang gắn văn bản hạn chế không đi đường
này.

**API** (route APISIX `svc-workflow`: `/api/workflow/*`, `GET`/`POST`/`DELETE` — WAF chỉ cho `DELETE` ở đường hủy
đơn, luật 10099 —, cùng kiểm token, giới hạn tốc độ như `/api/files`; bảng đủ ở [`docs/api/README.md`](api/README.md)):

| Yêu cầu | Trả |
|---|---|
| `GET /api/workflow/<tên>/forms/<formKey>` | `200`: JSON Schema của form, đúng tệp manifest khai (bản mới nhất) |
| `POST /api/workflow/<tên>/processes/<processKey>` `{"data": {…}}` | `201 {"id"}`; kiểm theo form của sự kiện bắt đầu; lõi tự đặt `tenantId`, `departmentId` (rỗng nếu người gửi không thuộc phòng nào), `initiator` từ token |
| `GET /api/workflow/<tên>/processes?limit=50&offset=0` | Đơn người này đã gửi, mới nhất trước, từng trang (`limit` 1–100, mặc định 50; `offset` 0–10000; ngoài khoảng → `422`): `[{id, processKey, startedAt, endedAt, cancelled, data, files}]` — `data` gồm dữ liệu đơn và dữ liệu các bước đã xong (vd `quyetDinh`, `ghiChu`); `cancelled` là `true` khi đơn bị hủy; `files`: trường tệp → `{id, filename, mimeType, sizeBytes}` (#325) |
| `DELETE /api/workflow/<tên>/processes/<id>` | `204`: người gửi hủy đơn còn chờ duyệt, việc đang chờ của đơn mất theo, nhật ký ghi `app.workflow.cancelled`; `404 process_not_found` khi đơn không có, của người khác, ứng dụng hay đơn vị khác (không lộ đơn có tồn tại hay không); `409 already_finished` khi đơn đã xong hay đã hủy (#325) |
| `GET /api/workflow/<tên>/processes/<id>/files/<fileId>` | `200`: tệp đính kèm của đơn, luôn ở dạng tải về (`Content-Disposition: attachment`), nhật ký ghi `app.workflow.file_read`; người gửi đơn và người có hoặc đã có việc trong đơn; còn lại `404 file_not_found` như nhau (#325) |
| `GET /api/workflow/<tên>/tasks` | Việc của ứng dụng giao cho người này (`assignee`) hoặc cho một nhóm của người này, cùng đơn vị, cũ nhất trước: `[{id, name, formKey, processKey, processId, createdAt, dueAt, initiatorName, data, files}]` — `initiatorName`: họ tên người gửi đơn theo danh bạ `core.users`, `null` khi không tìm được (tài khoản lạ, đã khóa, không có người gửi, danh bạ tạm lỗi); không trả id người gửi (#506) |
| `POST /api/workflow/<tên>/tasks/<taskId>` `{"data": {…}}` | `204`: kiểm theo form của việc, nhận việc rồi hoàn thành |

Thân yêu cầu tối đa 64 KB, lớn hơn → `413 too_large` (#323). Lỗi kiểm dữ liệu: `422 {"errors": {trường: mã}}` (gửi tên
biến hệ thống → `additionalProperties`). Lỗi khác dạng `{"detail": {"code", "message"}}` như `svc-files`: `401` thiếu,
sai, hết hạn token; `403` token không phải của client `app-<tên>` (`azp` — token của Văn phòng điện tử, `moc-cli` hay
của ứng dụng khác không dùng được) hoặc tài khoản chưa gán đơn vị; `404` ứng dụng chưa cài hoặc đã gỡ, form, quy trình,
việc không có hoặc không thuộc ứng dụng, đơn vị, người này (không nói việc của người khác có tồn tại); `409` việc vừa có
người khác nhận; `503` chưa gọi được Flowable hoặc Keycloak. APISIX kiểm chữ ký, hạn của token ở biên; `svc-workflow`
kiểm lại theo JWKS của realm (`iss` là URL công khai của realm như `x-oidc` trong `docker-compose.yml`), thêm `azp`.

Nhóm của người dùng lấy từ claim của token: `t:<đơn vị>:<vai trò>` và, khi có phòng, `t:<đơn vị>:d:<phòng>:<vai trò>`
— bao trùm nhóm Văn phòng điện tử dùng. Hộp việc Văn phòng điện tử chỉ nhận việc của quy trình `van-ban-den`,
`van-ban-di` (form của ứng dụng có khai trường tên `documentId` cũng không lẫn vào), và không hoàn thành được việc của
ứng dụng; API của ứng dụng chỉ thấy việc có khóa quy trình `<tên>.…`.

Kiểm không cần hệ thống chạy: svc-workflow `test_app_forms.py` (gồm mọi ca của `apps/*/forms/*.cases.json`, dùng chung
với form trên trình duyệt, và mọi ca luật lúc cài của `tests/app_form_rules.cases.json`), `test_app_bpmn.py` (các ca
BPMN độc), `test_app_deploy.py` (gói, triển khai, cài lại, gỡ, lệnh trong container với Flowable giả),
`test_app_api.py` (token RSA thật, Flowable giả), `test_app_core.py` (hộp việc Văn phòng không lẫn việc ứng dụng; các
lệnh REST mới); scripts `test_ung_dung_quy_trinh.py`. Trên hệ thống thật: `make demo-quy-trinh` (mục 7).

Trình dựng form của Văn phòng điện tử (#303) có bản chép các luật lúc cài ở trên, trên trình duyệt:
`apps/office/app/utils/formRules.ts`. Bản này trả mã luật thay cho câu lỗi, và chạy chung bộ ca thử
`app_form_rules.cases.json` (cả hằng số như 256 KB, 32 tầng) với `check_form`. Hai luật chỉ lõi kiểm là `pattern` dễ
quay lui bùng nổ và JSON Schema hợp lệ theo meta-schema. Sửa luật lúc cài thì sửa cả bản trên trình duyệt và tệp ca
thử, nếu không test hai bên đỏ.

**Form dựng trên trang vào gói ứng dụng thế nào.** Trang Dựng form (`/ung-dung/dung-form`, chỉ `tenant_admin`; cách
dùng: [`huong-dan/quan-tri.md`](huong-dan/quan-tri.md#dựng-form-cho-ứng-dụng)) không gọi API nào: không có API, quyền
hay dòng sổ kiểm toán để lưu form thẳng vào lõi (bước 2–3 của #303). Người dùng tải tệp `<khóa>.json` về; người vận
hành đặt nó vào `apps/<ứng dụng>/forms/`, khai trong `app.yaml` đúng đoạn trang đưa ra, rồi chạy `moc app install`:

```yaml
workflow:
  forms:
    dat-phong.dang-ky-phong-hop: forms/dang-ky-phong-hop.json
```

Tệp sinh ra là JSON Schema draft 2020-12, `$id` `urn:moc:app:<ứng dụng>:form:<khóa>`, `additionalProperties: false`,
kèm `x-moc-title`, `x-moc-order`, `x-moc-nfc`, `x-moc-ui` từng trường, `x-moc-date` cho ô ngày và `x-moc-range` khi
khai "không được trước ngày ở trường…"; ô đánh dấu luôn nằm trong `required` vì luôn gửi có hoặc không. Ô chữ trỏ
`$defs/line` (một dòng) hoặc `$defs/text` (nhiều dòng): chặn ký tự điều khiển, ký tự vô hình, khoảng trắng đầu và
cuối, như form nghỉ phép. Trình dựng không cho nhập `pattern` tự do, vì phần ước lượng quay lui chỉ có ở máy chủ. Trần
của trình dựng: ô một dòng mặc định 200 ký tự, nhiều dòng 2000, đặt tối đa 10000; tối đa 20 dòng hiện. Tên biến tự
suy từ nhãn tiếng Việt (camelCase không dấu), khóa form và giá trị lựa chọn từ chữ không dấu nối gạch, cắt ở 40 ký
tự, trùng thì thêm số; từ lần tải tệp đầu ba thứ này giữ nguyên, để quy trình viết theo tệp đó không đổi nghĩa khi
sửa nhãn hay đổi chỗ trường. Mã: `apps/office/app/pages/ung-dung/dung-form.vue`, `app/utils/formBuilder.ts`; xem
trước dùng `app/lib/schema-form.js`, bản chép từng byte của `apps/nghi-phep/public/schema-form.js`. e2e
`tests/e2e/dung-form.spec.ts` dựng một form, kiểm tệp tải về và quét axe trang này.

Giới hạn:

- Chỉ quy trình duyệt: timer chỉ là `timeDuration` hằng gắn vào việc người làm (quá hạn thì chuyển bước hay thêm việc,
  không gửi thông báo); không bước tự động, không gửi thư hay gọi API ra ngoài, không quy trình con (#325, để sau khi
  nộp). Điều kiện chỉ so một trường bắt buộc của form với hằng: chuỗi bằng, khác; số, ngày so lớn nhỏ.
- Không trường nhiều giá trị; trường tệp mỗi trường một tệp, tối đa 5 trường tệp một form.
- Đơn vị tách bằng biến `tenantId` và nhóm ứng viên `t:<đơn vị>:…` như quy trình Văn phòng điện tử, không dùng tenant
  của Flowable.
- "Đơn của tôi" đọc lịch sử theo các `processKey` trong bản cài mới nhất, từng trang (`limit` tới 100, `offset` tới
  10 000); chưa lọc theo trạng thái hay ngày.
- Gỡ chỉ tạm dừng quy trình; `--purge-workflow` xóa hẳn mọi đơn của ứng dụng cùng lúc, chưa xóa được theo đơn hay
  theo mốc thời gian.
- Chỉ người gửi hủy được đơn, và chỉ khi đơn còn chờ duyệt; không rút lại đơn đã xong, không ủy quyền.

## 2. Ứng dụng nhận gì từ lõi

| Việc | Lõi làm sẵn | Ứng dụng chỉ cần |
|---|---|---|
| Đăng nhập | SSO và TOTP của Keycloak; một phiên cho mọi ứng dụng | Một client công khai, Authorization Code + PKCE |
| Danh tính, đơn vị, vai trò | Token mang claim `https://hasura.io/jwt/claims` (người dùng, đơn vị, phòng, vai trò) | Giữ 5 mapper của client mẫu |
| Cổng | Cửa duy nhất ra ngoài, kiểm JWT ở biên, giới hạn tốc độ, `X-Request-Id` | Một route tới trang tĩnh của ứng dụng |
| Dữ liệu và quyền | GraphQL tự sinh, quyền theo vai trò và đơn vị đến từng dòng | Bảng trong schema riêng, khai quyền trong metadata |
| Tệp | `POST /api/files`: ClamAV quét, sạch mới vào kho; `GET /api/files/{id}`: tải về nếu được xem | Gọi đúng hai đường đó |
| Sổ kiểm toán | Trigger `core.audit()` ghi chuỗi băm, neo ra kho lạnh, `moc audit verify` kiểm lại | Gắn trigger vào bảng của mình (cách làm tay; ứng dụng cài bằng manifest thì không — 1.4) |
| Quy trình | Flowable của `svc-workflow`: triển khai BPMN đã kiểm, kiểm form, giao việc theo đơn vị, phòng, vai trò, API `/api/workflow/<tên>/…` (1.10) | BPMN và form JSON Schema khai ở `workflow` của manifest |
| Vận hành | Sao lưu và khôi phục cả CSDL, reconciler GitOps dựng lại container theo compose | Một service trong profile `app` |

## 3. Làm tay (tham chiếu)

Cách đã dùng cho Không gian cá nhân: ứng dụng thành một phần của lõi — sửa cấu hình lõi, thêm migration và
metadata vào `db/`. Cách một lệnh ở mục 1 làm đúng các việc này nhưng ghi ra `.moc-apps/` thay vì sửa tệp lõi.


| # | Tệp | Làm gì |
|---|---|---|
| 1 | `platform/keycloak/realm/moc-realm.json` | Chép client `app-office`, đổi `clientId`, `name`, `baseUrl`; `redirectUris` và `post.logout.redirect.uris` chỉ dưới đường của ứng dụng (`${MOC_PUBLIC_URL}/<đường>/*`). Giữ `publicClient`, `pkce.code.challenge.method: S256`, không bật luồng mật khẩu, tài khoản dịch vụ; giữ nguyên `protocolMappers` |
| 2 | `platform/apisix/apisix.yaml` | Một `upstream` tới `<service>:8080`, một route `uris: ["/<đường>", "/<đường>/*"]`, `methods: [GET, HEAD]`, đặt **trước** route bắt mọi đường của `app-office`. Trang tĩnh không cần token; API của ứng dụng đi qua các route có sẵn (`/v1/graphql`, `/api/files`), đã kiểm token |
| 3 | `docker-compose.yml` | Service `<<: *common`, `build: ./apps/<thư mục>` **trên một dòng** (`make install` thay dòng đó bằng `pull_policy: never`), `image: moc/<service>:${MOC_VERSION:-dev}`, `profiles: [app]`, `networks: [apps]` (ghi đè mạng `moc` của `x-common`: container chỉ tới được APISIX; `test_mang_ung_dung.py` liệt kê đúng các service ở mạng này, thêm service mới vào đó). Reconciler và `make up` tự nhận service mới |
| 4 | `apps/<thư mục>/` | Image ghim theo digest, chạy không quyền root, có `HEALTHCHECK`; CSP chặn mã nội tuyến; nhật ký truy cập không ghi chuỗi truy vấn (khối `log_format moc_khong_truy_van`, [`platform/apisix/README.md`](../platform/apisix/README.md)) |
| 5 | `db/migrations/default/<phiên bản>_<tên>/` | `create schema <tên>`; mọi bảng có `tenant_id`; khóa ngoại kèm thuê ước tới bảng của `core`; ràng buộc trong CSDL; trigger `core.audit('<cột khóa>')`. Không sửa gì trong `core`, `office` ([`mo-hinh-du-lieu.md`](mo-hinh-du-lieu.md) §0) |
| 6 | `db/metadata/databases/default/tables/<schema>_<bảng>.yaml`, một dòng `!include` trong `tables.yaml` | Quyền theo vai trò: `set` thuê ước, chủ từ phiên; `filter` theo `X-Hasura-Tenant-Id` và `X-Hasura-User-Id`; chỉ cấp cột cần sửa; không cấp `delete`. Quan hệ chỉ một chiều, từ bảng của ứng dụng về `core` — không thêm quan hệ vào metadata của lõi |
| 7 | Bản cài đang chạy | Realm chỉ nạp từ tệp ở lần khởi động đầu: `python3 scripts/moc.py realm clients` thêm client ứng dụng còn thiếu (`--dry-run` để xem trước; `make seed` cũng gọi). Migration và metadata Hasura tự áp khi khởi động lại |
| 8 | Kiểm thử, tài liệu | Test đơn vị trong `apps/<thư mục>/tests` (thêm vào `make test`), test quyền trong `db/tests/`, màn demo đi qua cổng, kịch bản `tests/e2e/`; sinh lại `docs/api/` (`make api-docs`: schema GraphQL theo vai trò đổi); phạm vi commit mới trong `scripts/check_pr.py` và [`git_flow.md`](git_flow.md) §3.3; `DEPENDENCIES.md`, `CHANGELOG.md` |

Gọi lõi từ ứng dụng trên trình duyệt (cùng gốc với cổng, nên không cần CORS):

```js
// token: access token của client ứng dụng (oidc-client-ts, PKCE)
await fetch('/v1/graphql', { method: 'POST', headers: { Authorization: `Bearer ${token}`,
  'Content-Type': 'application/json' }, body: JSON.stringify({ query, variables }) })
const form = new FormData(); form.append('file', file)            // ClamAV quét trước khi lưu
const stored = await (await fetch('/api/files', { method: 'POST', headers: { Authorization: `Bearer ${token}` },
  body: form })).json()                                              // 201 {id, filename, sha256, …}; 422 infected
await fetch(`/api/files/${stored.id}`, { headers: { Authorization: `Bearer ${token}` } })   // 404 nếu không được xem
```

## 4. Ví dụ làm tay: Không gian cá nhân P.A.R.A

Mỗi người một chỗ cất tệp của riêng mình, xếp theo bốn thư mục của phương pháp P.A.R.A: **Dự án** (việc đang làm,
có hạn), **Lĩnh vực** (trách nhiệm lâu dài), **Tài nguyên** (tư liệu tham khảo), **Lưu trữ** (đã xong, giữ lại). Mở
ở `${MOC_PUBLIC_URL}/ca-nhan/`; đã đăng nhập Văn phòng điện tử thì vào thẳng, không nhập lại mật khẩu. Tải tệp lên
vào thư mục đang mở, chuyển tệp giữa các thư mục, tải về. Clerk, staff, manager, director đều có không gian;
`tenant_admin` thì không (vai trò này không đọc `core.files`).

| Bước | Ở ca-nhan |
|---|---|
| 1 | Client `app-ca-nhan`: `baseUrl` `/ca-nhan/`, chuyển hướng `${MOC_PUBLIC_URL}/ca-nhan/*`, cùng 5 mapper với `app-office` |
| 2 | Upstream và route `app-ca-nhan`: `/ca-nhan`, `/ca-nhan/*`, chỉ `GET`, `HEAD`, không plugin |
| 3 | Service `app-ca-nhan` trong profile `app` |
| 4 | `apps/ca-nhan/`: trang tĩnh JavaScript thuần (không bước biên dịch), phục vụ bằng `nginx-unprivileged` cùng image với app-office; thư viện duy nhất là bản dựng cho trình duyệt của `oidc-client-ts` (cùng phiên bản app-office dùng), lấy từ npm lúc dựng image |
| 5 | Migration `1792281602500_personal_space`: schema `personal`, bảng `personal.items` (`file_id`, `tenant_id`, `owner_id`, `para`, mốc thời gian); trigger `items_guard`; `core.audit('file_id')` |
| 6 | `personal_items.yaml`: clerk, staff, manager, director thêm (`file_id`, `para`), đọc, đổi `para` mục của mình; không ai xóa; quan hệ `file` về `core.files` |
| 7 | `moc realm clients` thêm `app-ca-nhan` vào bản cài dựng trước khi có ứng dụng |
| 8 | `apps/ca-nhan/tests` (20 test, `node --test`), `db/tests/test_ca_nhan.py` (11 test), `make demo-ca-nhan`, `tests/e2e/ca-nhan.spec.ts`, phạm vi commit `ca-nhan` |

Một lần tải lên đi qua những gì lõi đã có:

```
trình duyệt ── POST /api/files ──► APISIX (kiểm JWT) ──► svc-files ── ClamAV ── SeaweedFS
                                                              └── core.files (created_by = sub)
            ── insert_personal_items_one ──► APISIX ──► Hasura (set tenant_id, owner_id từ token)
                                                              └── personal.items ── items_guard ── core.audit()
```

`items_guard` chỉ cho xếp tệp chính người dùng tải lên, cùng đơn vị, không mã hóa (tệp mã hóa thuộc văn bản hạn
chế, đi theo quyền đọc văn bản — F3.7), kể cả khi ghi thẳng CSDL. Tên tệp và mọi chữ trên trang gán bằng
`textContent`; CSP `script-src 'self'`; token giữ trong `sessionStorage` của tab. Người khác cùng đơn vị không thấy
mục, tải về nhận `404`, không xếp được tệp của người khác vào không gian của mình. Sổ kiểm toán ghi mỗi lần xếp,
chuyển; `overview` chỉ giữ `file_id`, lãnh đạo xem sổ không thấy tên thư mục.

Kích thước (đếm dòng, gồm header giấy phép): mã giao diện `public/*.js` 566 dòng, `index.html` 91, `style.css` 117;
nginx và Dockerfile 122; migration 96, metadata 71.

Kiểm trên hệ thống đang chạy: `make demo-ca-nhan` — trang và CSP; đăng nhập Văn phòng điện tử rồi vào Không gian cá
nhân không hỏi lại mật khẩu, token `azp` `app-ca-nhan` mang đủ claim Hasura, PKCE bắt buộc, `redirect_uri` ngoài
`/ca-nhan/` bị từ chối; tải lên, xếp vào Dự án, chuyển sang Lưu trữ, tải về đúng từng byte; tệp EICAR bị chặn;
người khác không với tới; hai dòng sổ kiểm toán.

## 5. Bằng chứng: lõi không đổi khi thêm Không gian cá nhân

Lệnh, chạy ở gốc repo trên nhánh của thay đổi này:

```bash
git diff --stat origin/develop...HEAD -- services/
```

Không in dòng nào. Bản vá được dựng trên commit `34286d7` (develop `1d89f55` cộng các bản vá chưa gộp lúc đó);
`git diff --stat 34286d7 -- services/` cũng không in dòng nào. Cùng lệnh với `apps/office/`, các migration có từ
trước, `db/metadata/databases/default/tables/core_*.yaml`, `office_*.yaml`, `actions.*` cũng trống.

Ngoài `apps/ca-nhan/`, thay đổi chỉ là cấu hình (realm, route, service compose), phần thêm của CSDL (một migration
mới, một tệp metadata mới, một dòng `!include`), công cụ vận hành (`scripts/realm_clients.py`, hai hàm
`clients`, `create_client` của `tenants.Keycloak`, lệnh `moc realm clients`, `make seed` gọi lệnh đó, màn
`scripts/demo_ca_nhan.py`), test và tài liệu.

## 6. Giới hạn của Không gian cá nhân

- **Không xóa tệp.** Lõi không có API xóa tệp, và nguyên tắc dữ liệu là không xóa: tệp không dùng nữa thì chuyển
  sang Lưu trữ.
- Quản trị đơn vị (`tenant_admin`) không có không gian cá nhân.
- Chỉ xếp được tệp tải lên qua Không gian cá nhân hoặc tệp không mã hóa do chính mình tải lên ở Văn phòng điện tử;
  tệp chuyển sang kho lạnh theo hồ sơ nộp lưu thì chưa kiểm việc tải về từ đây.
- Chưa có hạn mức dung lượng cho mỗi người; cỡ tệp tối đa theo `svc-files`.
- Đường dưới `/ca-nhan/` không có tệp thì trả trang chính (ứng dụng một trang).
- Đặt `MOC_OIDC_AUDIENCE` cho `svc-files` thì client mới cũng phải có mapper audience tương ứng.

## 7. Ứng dụng mẫu có quy trình riêng: Đơn nghỉ phép

`apps/nghi-phep` (#301) là ứng dụng thứ tư, dựng để cho thấy một ứng dụng mang quy trình nghiệp vụ của riêng nó mà
không có máy chủ nghiệp vụ, không có bảng nào: nhân viên gửi đơn nghỉ phép, trưởng phòng **của chính phòng người gửi**
duyệt hoặc từ chối kèm ghi chú, người gửi theo dõi kết quả. Mục này chỉ tả ứng dụng; cách lõi nhận mục `workflow` của
manifest, kiểm BPMN và mở API chung là phần lõi của #301 trong tài liệu này. Ứng dụng chỉ chạy khi lõi đã có phần đó.

| Phần | Ở nghi-phep |
|---|---|
| Manifest | [`apps/nghi-phep/app.yaml`](../apps/nghi-phep/app.yaml): `/nghi-phep`, cổng 8080, 64 MiB; `database` chỉ vì manifest bắt buộc (schema trống `nghi_phep`, không migration); `workflow`: một quy trình, hai form |
| Quy trình | [`workflow/don-nghi-phep.bpmn20.xml`](../apps/nghi-phep/workflow/don-nghi-phep.bpmn20.xml), id `nghi-phep.don`: gửi đơn → "Trưởng phòng duyệt" (nhóm `t:${tenantId}:d:${departmentId}:manager`, như bước duyệt cấp phòng của văn bản đi) → cổng rẽ theo `quyetDinh` và `soNgayLam` (đồng ý, quá 3 ngày làm việc → "Hiệu trưởng duyệt", nhóm `t:${tenantId}:director`) → "Đã duyệt" / "Bị từ chối"; timer `P2D` trên bước trưởng phòng chuyển đơn lên Hiệu trưởng (#325). Chỉ sự kiện, việc người làm, cổng rẽ, timer; có sơ đồ BPMN DI |
| Form | `forms/don.json` (loại nghỉ, từ ngày, đến ngày, số ngày làm việc nghỉ, lý do, giấy tờ kèm theo: PDF, JPEG, PNG tới 10 MB, không bắt buộc) và `forms/duyet.json` (quyết định, ghi chú): JSON Schema, kiểm ở trình duyệt bằng `public/schema-form.js` và ở lõi khi nhận |
| Image | Python thư viện chuẩn trên `python:3.13.16-slim` ghim digest (như Bảng tin), không root (10001), chỉ trang tĩnh; bản dựng cho trình duyệt của `oidc-client-ts` lấy từ npm lúc dựng |
| Trang | Đăng nhập Authorization Code + PKCE (client `app-nghi-phep`, `response_mode=fragment`). Ba phần: Gửi đơn (có ô chọn giấy tờ kèm theo); Đơn của tôi (trạng thái, nội dung, quyết định, nút tải giấy tờ; 50 đơn mỗi lần, nút "Xem thêm đơn cũ hơn"; đơn đang chờ có nút "Hủy đơn", hỏi lại trước khi hủy, #325); Việc cần duyệt (chỉ hiện khi có việc, tự làm mới mỗi 30 giây). Lỗi `422` của lõi hiện dưới đúng ô |

Trang gọi `/api/workflow/nghi-phep/…` bằng token của người dùng: lấy form, gửi đơn, xem đơn của mình, xem và làm việc
duyệt của mình. Ai thấy việc nào, dữ liệu có hợp form không, đơn lưu ở đâu là việc của lõi; trang không quyết định
điều gì trong số đó. Chi tiết trang, bảng API: [`apps/nghi-phep/README.md`](../apps/nghi-phep/README.md).

Kiểm không cần hệ thống chạy (trong `make test`): `apps/nghi-phep/tests` — `node --test` (form dựng từ schema; đường
API, đọc câu trả lời, trạng thái đơn; khóa trong app.yaml, BPMN, form khớp nhau; tỉ lệ tương phản màu) và `unittest`
(máy chủ trang trên cổng ngẫu nhiên; BPMN chỉ dùng phần tử được phép, mọi nút tới được kết thúc);
`scripts/tests/test_nghi_phep.py` cho phần thuần của kịch bản dưới đây.

Kiểm trên hệ thống đang chạy: `make demo-quy-trinh` (cần `make seed`), bước CI "Quy trình của ứng dụng qua lõi (make
demo-quy-trinh)" ở phần `luong-chinh` của job `chay-thu`, ngay sau bước của Bảng tin. Kịch bản dùng ba tài khoản mẫu
cùng đơn vị Trường CNTT & TT: chuyên viên `giangvienktpm` và trưởng bộ môn `truongbmktpm` cùng Bộ môn KTPM, tổ trưởng
`totruongdt` ở phòng Đào tạo — để cùng một quy trình cho thấy việc duyệt tới đúng phòng và không tới phòng khác:

1. Bản sao của ứng dụng với BPMN có thêm một `scriptTask` bị từ chối lúc cài, không đổi gì trên hệ thống.
2. Cài; trang `/nghi-phep/` qua APISIX có CSP, `config.json` mang client `app-nghi-phep`.
3. Chuyên viên đăng nhập Văn phòng điện tử rồi vào ứng dụng không hỏi lại mật khẩu; form lõi trả về khớp
   `forms/*.json`.
4. Đơn sai (đến ngày trước từ ngày, loại nghỉ ngoài danh sách) → `422` đúng mã ở đúng ô; đơn đúng → `201`, nằm ở
   "Đơn của tôi" với trạng thái chờ duyệt.
5. Trưởng bộ môn cùng phòng thấy việc duyệt; tổ trưởng phòng khác và chính người gửi không thấy, không làm được.
6. Token của `app-office`, `moc-cli` bị từ chối (`403`); hộp việc của Văn phòng điện tử không lẫn việc nghỉ phép.
7. Quyết định ngoài danh sách → `422`; "Đồng ý" → `204`, quy trình kết thúc với `quyetDinh = dong-y`.
8. Cài lại không đổi gì (cùng container, cùng trạng thái trong `.moc-apps/`, không thêm phiên bản quy trình).
9. Gỡ: trang, container, client mất; API của ứng dụng thôi trả `200`; lịch sử đơn còn trong động cơ quy trình.
10. `git status` trước và sau giống hệt.

Thẻ việc cần duyệt ghi "Người gửi: …" (Đổi, bù lịch giảng: "Người đề nghị: …") lấy từ `initiatorName` của API chung
(#506); tên trống (tài khoản đã khóa, chưa đồng bộ danh bạ) thì thẻ bỏ dòng đó. Giới hạn của ứng dụng mẫu: tối đa hai
bước duyệt (trưởng phòng, rồi Hiệu trưởng khi quá 3 ngày làm việc), không ủy quyền; chỉ hủy được đơn còn chờ
duyệt.

## 8. Sinh từ bảng: Studio, PostgREST và trang `/sinh`

Dùng khi ứng dụng chủ yếu là một bảng dữ liệu của đơn vị: xem danh sách (tìm, lọc, phân trang), thêm, sửa, xóa, xem
báo cáo theo nhóm (8.6), in phiếu (8.7). Không viết manifest, image, client Keycloak, migration hay metadata Hasura.
Thành phần: Studio và postgres-meta của Supabase (profile `studio`, tắt mặc định), PostgREST (dịch vụ `rest`), một
khung bằng SQL của đội và trang `/sinh` ([`architecture.md`](architecture.md) QĐ-014); in phiếu dùng `svc-files` của
lõi.

### 8.1. Các bước

1. Người vận hành nền tảng bật profile `studio` và mở Studio qua đường hầm SSH ([`van-hanh.md`](van-hanh.md) mục
   "Ứng dụng sinh từ bảng").
2. Tạo bảng trong schema `sinh`. Mô tả của bảng (`COMMENT ON TABLE`) là tên ứng dụng trên menu của `/sinh`; mô tả của
   cột (`COMMENT ON COLUMN`) là nhãn ô nhập. Bảng không có mô tả là bảng phụ, không lên menu. Muốn có ô chọn thì cột
   dùng kiểu enum của PostgreSQL (trong Studio: Database → Enumerated Types): OpenAPI của PostgREST chỉ ghi danh sách
   giá trị cho kiểu enum; cột có `CHECK` hiện thành ô chữ.
3. Khung tự thêm cột chuẩn, bật RLS theo đơn vị, gắn sổ kiểm toán (8.2). PostgREST nạp lại lược đồ ngay.
4. Người dùng mở `/sinh/`: dòng đầu của mô tả bảng là tên trên menu, phần còn lại là lời giới thiệu. Danh sách và
   biểu mẫu thêm, sửa dựng từ OpenAPI của `GET /rest/v1/` qua `schema-form.js` (chép từ `apps/nghi-phep`). Danh sách
   mới nhất trước, mỗi trang 50 dòng (`limit`, `offset`, tổng theo `Content-Range` của `Prefer: count=exact`); ô tìm
   so chữ trong mọi cột chữ (`or=(cột.ilike.*chữ*)`), ô lọc so một cột với một giá trị (`eq`); nút Xóa gửi
   `DELETE /rest/v1/<bảng>?id=eq.<id>` sau khi người dùng xác nhận (#659). `make demo-sinh` gửi đúng các yêu cầu đó
   qua cổng và kiểm kết quả. Cột chuẩn và khóa chính một cột không có ô nhập; cột json, mảng chưa có ô. Dòng đầu mô tả
   cột là nhãn, các dòng sau là gợi ý dưới ô. Bảng kiểu cột → ô nhập: [`apps/sinh/README.md`](../apps/sinh/README.md).
   Cột `NOT NULL` không có giá trị mặc định là bắt buộc. Thêm một cột trong Studio rồi quay lại tab `/sinh` thì ô nhập
   mới hiện ngay, chữ đã gõ giữ nguyên; không sửa mã, không khởi động lại dịch vụ nào.

Trang `/sinh` là một ứng dụng cài bằng manifest như mọi ứng dụng khác (`apps/sinh`, client `app-sinh`, schema riêng
rỗng `trang_sinh`, #564): cài một lần bằng `python3 scripts/moc.py app install apps/sinh/app.yaml`; gỡ thì bảng trong
`sinh` vẫn còn. Trang chỉ gửi token của người dùng tới `/rest/v1` qua cổng. Gọi API trực tiếp:
[`api/README.md`](api/README.md) mục 9.

### 8.2. Khung gắn gì vào mỗi bảng

| Mỗi bảng trong `sinh` tự có | Nên người gọi `/rest/v1` không thể |
|---|---|
| Cột `tenant_id`, `created_by`, `created_at`, do trigger `moc_cot_chuan` đặt từ token | Ghi các cột đó: gửi giá trị nào cũng bị thay bằng giá trị từ token, sửa dòng thì giữ giá trị cũ |
| RLS, policy đơn vị `moc_don_vi` dạng RESTRICTIVE theo claim `x-hasura-tenant-id` | Đọc, sửa, xóa dòng của đơn vị khác, kể cả khi gửi `tenant_id` của đơn vị đó. Policy thêm sau không mở được dòng của đơn vị khác |
| Trigger sổ kiểm toán `core.audit()`, như bảng của lõi | Thêm, sửa, xóa mà không để lại dòng sổ trong chuỗi băm |
| Trigger chặn `TRUNCATE` | Xóa dữ liệu của mọi đơn vị trong một lệnh |
| Luật WAF 10091, 10092 ở cổng (khi `MOC_WAF=On`, #588) | `PATCH`, `DELETE` không kèm bộ lọc, tức sửa, xóa mọi dòng của đơn vị: cổng trả `403` |

Token thiếu claim đơn vị thì không thấy dòng nào. Gọi không có token thì nhận `401`: không có vai trò ẩn danh.

Trong Studio, khung hủy các lệnh sau: tắt RLS; xóa hay sửa policy `moc_don_vi`, `moc_mo`; tắt hay xóa trigger của khung;
xóa hay đổi tên cột `tenant_id`, `created_by`, `created_at`; `drop schema sinh`; tạo view, hàm, thủ tục, rule, aggregate
trong `sinh` (view chạy bằng quyền chủ bảng nên vượt RLS, hàm thì lộ ra `/rest/v1/rpc`). `moc_studio` không có quyền
`CREATE` trên database nên không đổi tên được schema `sinh`. Mỗi lệnh DDL thành công, kể cả lệnh xóa bảng,
cột, ghi một dòng sổ (`action = 'ddl'`: lệnh gì, trên đối tượng nào, vai trò CSDL nào; qua Studio luôn là `moc_studio`).
Kiểm: `db/tests/test_sinh.py` (#565); `scripts/kiem_sinh.py` trên hệ thống dựng thật, WAF bật, trong job e2e của CI
(#568).

### 8.3. Mô hình tin cậy: khác `moc app install`

| | Cài bằng manifest (mục 1.4) | Sinh từ bảng |
|---|---|---|
| Lúc chạy SQL | Chỉ lúc cài: migration trong git, một giao dịch, kiểm trước `COMMIT` | Bất cứ lúc nào trong Studio; mỗi câu tự commit; khung kiểm từng lệnh DDL |
| Vai trò CSDL | `moc_appdb_<schema>`, `NOLOGIN`, không mật khẩu | `moc_studio`, đăng nhập bằng mật khẩu trong cấu hình của postgres-meta |
| Ai lọc theo đơn vị | Hasura, theo quyền khai trong manifest | RLS của PostgreSQL, cơ chế mới với lõi, chỉ bảo đảm trên đường `/rest/v1` |
| Hàm, view | Ép `SECURITY DEFINER`, cấm view `security_invoker` | Không tạo được trong `sinh` |
| Ai dùng | Quản trị viên chạy lệnh trên máy chủ | Chỉ người vận hành nền tảng |

**Người dùng Studio được tin trên mọi đơn vị.** Studio nối bằng `moc_studio`, chủ các bảng trong `sinh`. RLS bật nhưng
không `FORCE`, nên chủ bảng vượt RLS: Studio thấy dòng của mọi đơn vị và chạy được SQL trong `sinh`. Vì vậy quản trị
viên của một đơn vị không được dùng Studio, và Studio không mở qua cổng. Schema `sinh` dùng chung: bảng một người tạo
thì mọi đơn vị đều có, mỗi đơn vị chỉ thấy dòng của mình. `moc_studio` không thấy schema `core`, `office`, `personal`.
Hai hàm gắn khung và ghi sổ chạy bằng `moc_harness` (không superuser, không đăng nhập); PostgREST nối bằng
`authenticator`, chỉ chuyển được sang năm vai trò người dùng, không bao giờ sang `moc_studio`.

Ngoại lệ duy nhất: quản trị đơn vị tạo được bảng mới qua hàm hẹp `sinh_tao.tao`, và sửa, gỡ bảng do chính đơn vị
tạo qua `sinh_tao.sua`, `sinh_tao.xoa`, khi người vận hành đã bật công tắc (mục 8.8, 8.10). Các hàm không nhận SQL.

### 8.4. Chọn đường nào

| Cần | Đường |
|---|---|
| Một bảng dữ liệu của đơn vị: danh sách, thêm, sửa, xóa, báo cáo theo nhóm, in phiếu | Mục 8 |
| Quy trình duyệt (BPMN, form) | Manifest có `workflow` (mục 1.10) |
| Máy chủ riêng, nghe sự kiện của lõi, giao diện riêng | Manifest (mục 1) |
| Thành phần đi cùng mọi bản cài của lõi | Làm tay (mục 3) |

### 8.5. Giới hạn

- `sinh_tao.sua` đổi bảng cho mọi đơn vị cùng lúc (bảng dùng chung); dữ liệu của đơn vị khác có thể làm lần sửa bị
  từ chối (8.10). Không lấy lại được bảng đã gỡ bằng `sinh_tao.xoa`.
- Bảng, cột tạo trong Studio không nằm trong git; sổ kiểm toán chỉ ghi lại các lệnh DDL. Chưa có lệnh xuất riêng
  schema `sinh`: dựng lại trên máy khác bằng `moc backup restore` cả CSDL ([`van-hanh.md`](van-hanh.md)).
- Chưa nối quy trình Flowable, tệp đính kèm (`svc-files`), thông báo hay sự kiện của lõi (`core.app_events`) cho bảng
  sinh. Bảng tạo bằng `tao` có duyệt một, hai bước trong khung (8.11).
- Duyệt (8.11): chưa báo cho người duyệt, người duyệt tự lọc dòng chờ mình bằng ô **Chờ tôi duyệt** trên `/sinh`.
  Mọi người có vai của bước trong đơn vị duyệt được, chưa chia theo phòng ban. Dòng còn chờ thì mọi vai trò vẫn sửa
  được ô nghiệp vụ. Kết quả không hoàn lại được, chỉ quản trị đơn vị sửa, xóa được dòng đã có kết quả. Phiên Studio,
  superuser không có claim cũng theo đúng luật này. Bảng có cột `buoc_duyet` phải bật trigger `moc_duyet` (khung từ
  chối lệnh tắt, bỏ trigger).
- Mọi vai trò người dùng có cùng quyền đọc, ghi trong đơn vị (khung cấp `select`, `insert`, `update`, `delete` cho
  cả năm vai trò). Muốn hẹp hơn (vd chỉ lãnh đạo sửa) thì người vận hành thêm trong Studio một policy dạng
  `RESTRICTIVE`: policy permissive thêm sau không thu hẹp được, vì `moc_mo` đã mở cả đơn vị.
- Trang `/sinh/` chỉ xóa từng dòng, và chỉ ở bảng có khóa chính là cột `id` kiểu số nguyên (mặc định của Studio):
  bảng khác không có nút Xóa, trang ghi lý do. Dòng đã xóa không lấy lại được trên trang; sổ kiểm toán ghi lần xóa.
- Ô tìm chỉ so các cột chữ (không enum, ngày, `uuid`, json). Dấu phẩy, ngoặc, nháy kép, `\`, `{}` trong chữ tìm được
  đổi thành ký tự đại diện (không bọc nháy kép vì WAF dễ chặn), nên kết quả có thể thừa dòng chỉ khác ở đúng các ký
  tự đó. Chữ tìm giống câu lệnh SQL có thể bị WAF chặn, trang báo cổng bảo mật chặn.
- Ô lọc so một cột với đúng một giá trị: chưa có khoảng (ngày, số), nhiều giá trị, cột ngày giờ, json, mảng. Cột có
  tên khác chữ thường không dấu, số, `_` không tìm, không lọc được. Tổng số dòng đếm chính xác mỗi lần tải trang, nên
  bảng rất lớn tải chậm hơn.
- Luật cột (8.9): ô liên kết của `/sinh` nạp tối đa 1 000 dòng của bảng đích; bảng đích lớn hơn thì dòng ngoài danh
  sách đó không chọn được trên trang (dòng đang trỏ tới vẫn giữ khi sửa, hiện `#id`). Mẫu in nối các giá trị cột chọn
  nhiều bằng dấu phẩy; cột liên kết vẫn in số `id` của dòng được trỏ tới.
- Cột mảng chỉ đọc, trừ mảng enum có cột thường cùng kiểu enum trong schema `sinh` và cột chọn nhiều có dòng `luat:`
  (8.9); gợi ý dưới ô một thứ tiếng; ô chọn để trống thì không gửi, nên lúc sửa không xóa về trống được
  ([`apps/sinh/README.md`](../apps/sinh/README.md) mục "Chưa làm").
- Báo cáo (8.6): một cột nhóm, một phép tính; chưa lọc theo khoảng ngày hay giá trị trong khai báo, chưa xuất tệp; chỉ
  trên bảng `sinh`, không trên dữ liệu Văn phòng điện tử.
- Mẫu in (8.7): văn bản thuần với chỗ trống, tiêu đề, đoạn; chưa có bảng, ảnh, chữ ký số; khung A4 cố định; chỉ in
  bảng có khóa chính `id` kiểu số nguyên. Mọi vai trò trong đơn vị sửa được khai báo báo cáo và mẫu in.
- Hai kiểu API: Văn phòng điện tử và lõi dùng GraphQL, ứng dụng sinh dùng REST.
- Chặn `PATCH`, `DELETE` không kèm bộ lọc là luật WAF, chỉ có khi `MOC_WAF=On`; ở `DetectionOnly` hay `Off`, một lệnh
  `DELETE` không lọc gọi thẳng API xóa mọi dòng của đơn vị người gọi trong bảng đó. Trang `/sinh` không bao giờ gửi
  lệnh như vậy: `DELETE` không đúng dạng `?id=eq.<id>` thì `rest.js` dừng trước khi gửi.

### 8.6. Báo cáo khai báo bằng dữ liệu

Báo cáo của bảng sinh là một dòng dữ liệu, không phải mã. Bảng `sinh.bao_cao` có sẵn trên menu `/sinh` với tên
**Báo cáo** (migration `1792281604500_sinh_bao_cao`, #589). Bảng tạo bằng vai trò `moc_studio` như bảng tạo trong
Studio, nên khung gắn đơn vị, RLS, sổ kiểm toán như mọi bảng sinh. Người dùng thêm một báo cáo bằng chính biểu mẫu
chung:

| Ô | Điền gì |
|---|---|
| Tên báo cáo | Tên hiện trên danh sách báo cáo |
| Bảng nguồn | Tên bảng trong `sinh`, vd `yeu_cau` |
| Nhóm theo cột | Cột kiểu enum, kiểu ngày (`date`) hoặc thời điểm có múi giờ (`timestamptz`, vd `created_at`) |
| Phép tính | `đếm` (mặc định), `tổng` hoặc `trung bình` |
| Cột số (khi tính tổng, trung bình) | Cột kiểu số; tính tổng, trung bình mà để trống thì CSDL từ chối |
| Kiểu hiện | `bảng`, `cột` (mặc định) hoặc `tròn` |

Mỗi dòng của bảng **Báo cáo** có nút **Xem báo cáo**, mở báo cáo ngay trong thẻ của dòng (#587). Trước khi gọi, trang
kiểm khai báo theo mô tả API: bảng có thật, cột nhóm là enum hay ngày, cột số có kiểu số, tên hai cột chỉ gồm chữ
thường, số, gạch dưới (luật WAF 10093 chỉ cho qua `select` dạng đó). Sai thì báo một câu, không gửi truy vấn. Đúng thì
gọi hàm gộp của PostgREST bằng token của người xem ([`api/README.md`](api/README.md) mục 9):

```text
GET /rest/v1/<bảng>?select=<cột nhóm>,count()
GET /rest/v1/<bảng>?select=<cột nhóm>,<cột số>.sum()
GET /rest/v1/<bảng>?select=<cột nhóm>,<cột số>.avg()
```

RLS lọc trước khi gộp, nên số chỉ gồm dòng của đơn vị người xem. Cột nhóm là enum thì mọi giá trị đều có mặt, theo
thứ tự của enum; giá trị không có dòng nào ghi 0. Cột nhóm là ngày hay thời điểm thì trang cộng theo tháng (thời điểm
tính theo giờ Việt Nam); trung bình theo tháng tính từ tổng và số dòng có giá trị của cột số. Dòng có cột nhóm trống
đứng cuối, ghi "(trống)".

Trang luôn có bảng số (có tiêu đề bảng, tiêu đề cột), đọc được bằng máy đọc màn hình. Kiểu `bảng` chỉ có bảng số;
`cột` thêm thanh CSS; `tròn` thêm biểu đồ tròn (`conic-gradient`) có chú giải, tám màu, từ nhóm thứ chín gộp vào
"Khác". Hai biểu đồ ẩn với máy đọc màn hình vì bảng số đã đủ. Không thêm thư viện biểu đồ. `make seed` có sẵn báo
cáo **Yêu cầu theo trạng thái** (`yeu_cau`, nhóm `trang_thai`, đếm, cột) cho hai đơn vị mẫu.

Mỗi câu lệnh của người dùng qua `/rest/v1` dừng sau 5 giây (`statement_timeout` của năm vai trò người dùng). Báo cáo
quá giờ thì trang báo "Báo cáo chạy quá lâu nên cơ sở dữ liệu đã dừng" (PostgREST trả `500`, mã `57014`).

Kiểm: `apps/sinh/tests/bao-cao.test.js` (kiểm khai báo trên mô tả thật của PostgREST 14.18, dựng truy vấn, cộng theo
tháng, biểu đồ tròn); `db/tests/test_sinh.py` (`bao_cao` do `moc_studio` làm chủ, có RLS và trigger của khung,
khai báo cách ly theo đơn vị, `statement_timeout` của năm vai trò); `scripts/kiem_sinh.py` hàm `reports()`, qua WAF
với token thật: đếm, tổng, trung bình theo nhóm, mỗi đơn vị chỉ thấy số của mình, khai báo cách ly, báo cáo mẫu chạy
và tổng bằng số dòng.

### 8.7. Mẫu in

Bảng `sinh.mau_in` (menu **Mẫu in**, migration `1792281604600_sinh_mau_in`, #594) giữ mẫu phiếu của từng bảng: Tên
mẫu, Bảng, Nội dung mẫu (tối đa 20 000 ký tự). Mẫu là văn bản thuần, không phải HTML. Cú pháp:

- `{{ten_cot}}` là chỗ trống, thay bằng giá trị cột đó của dòng đang in; trong ngoặc có thể có dấu cách
  (`{{ ten_cot }}`). Cột không có hay giá trị rỗng thì để trống, không báo lỗi.
- Giá trị in theo kiểu Việt Nam: ngày `dd/mm/yyyy`, thời điểm `HH:MM dd/mm/yyyy` theo giờ Việt Nam, đúng, sai thành
  Có, Không.
- Dòng trống sang đoạn mới; các dòng liền nhau trong một đoạn giữ ngắt dòng.
- Dòng bắt đầu bằng `# ` là tiêu đề, căn giữa, in đậm.
- Mọi ký tự khác in ra nguyên văn, kể cả `<`, `>`: mẫu không chèn được thẻ, ảnh hay đường dẫn tải về.

Mẫu **Phiếu yêu cầu** cho bảng `yeu_cau` có sẵn từ `make seed` ở hai đơn vị mẫu:

```text
# Phiếu yêu cầu

Tiêu đề: {{tieu_de}}
Hạn xử lý: {{han}}
Trạng thái: {{trang_thai}}

Nội dung: {{noi_dung}}
```

`svc-files` đặt nội dung dưới khung A4 cố định như đầu văn bản của Văn phòng: cơ quan chủ quản, tên đơn vị, quốc hiệu,
tiêu ngữ, địa danh và ngày in; số trang ở góc dưới. Trên `/sinh`, mỗi dòng của bảng có mẫu có nút **In** cạnh nút Sửa;
bảng có nhiều mẫu thì chọn mẫu ở ô **Mẫu in** (#586). Bấm In thì trình duyệt tải về tệp `<bảng>-<id>.pdf`. Gọi thẳng:
`GET /api/sinh/<bảng>/<id>/pdf?mau=<id mẫu>` ([`api/README.md`](api/README.md) mục 9).

Bảng muốn in được phải có khóa chính là cột `id` kiểu số nguyên, vì `svc-files` tìm dòng bằng `id=eq.<id>`. Studio đặt
sẵn cột này khi tạo bảng. Bảng dùng khóa khác (vd `uuid`) thì trang không hiện nút In, còn gọi API thẳng thì nhận
`404`.

An toàn:

- `svc-files` lấy mẫu và dòng qua PostgREST bằng chính token của người in, nên RLS lọc: dòng hay mẫu của đơn vị khác
  ra `404`, như khi không có. Chỉ tên đơn vị ở khung đọc bằng khóa quản trị Hasura, theo đơn vị trong token.
- Chữ của mẫu và mọi giá trị đều qua `html.escape`; thay một lượt, nên giá trị chứa `{{…}}` không bị thay tiếp.
- WeasyPrint chỉ được tải URL `data:`, không theo chuyển hướng: `file:`, `http:` đều bị từ chối, kể cả khi mẫu chứa
  đường dẫn.
- Tối đa 2 bản PDF dựng cùng lúc, ngoài vòng sự kiện; chờ hay dựng quá 20 giây thì `503` kèm `Retry-After`.

Kiểm: `services/svc-files/tests/test_sinh_print.py` (thoát HTML, bộ tải từ chối `file:`, `http:`, dòng của đơn vị khác
`404`, tên bảng sai `400`); `apps/sinh/tests/in.test.js` (đường in, khi nào có nút); `scripts/kiem_sinh.py` qua WAF với
token thật: mẫu có `{{tieu_de}}` lưu được, in ra `application/pdf` bắt đầu bằng `%PDF`, đơn vị khác nhận `404`.

### 8.8. Tạo từ lời mô tả

Quản trị đơn vị (`tenant_admin`) tạo được một bảng `sinh` mới mà không cần Studio: mô tả bằng lời, trợ lý đề xuất đặc
tả, hàm CSDL `sinh_tao.tao` kiểm, xem trước rồi tạo (#637, [`architecture.md`](architecture.md) QĐ-015). Trang
**Tạo ứng dụng** (`/ung-dung/tao-tu-mo-ta`, nút ở Danh mục ứng dụng) làm đủ các bước dưới; cách dùng trang ở
[`tao-ung-dung-tu-mo-ta.md`](tao-ung-dung-tu-mo-ta.md). Gọi thẳng API thì dùng token của quản trị đơn vị:

1. Người vận hành bật công tắc, mặc định tắt ([`van-hanh.md`](van-hanh.md) mục Ứng dụng sinh từ bảng). Chưa bật thì
   mọi lần gọi trả `ok: false` mã `tat`.
2. `POST /api/sinh/tu-van` với `{"lich_su": [{"vai": "nguoi", "noi_dung": "<lời mô tả>"}], "dac_ta": null}`. Trả
   `giai_thich`, `goi_y`, `cau_hoi`, `chua_ho_tro`, `dac_ta` và kết quả xem trước (`ok`, `thao_tac`, `sql`,
   `xem_truoc`, `loi`), cùng các khóa của trợ lý (#661, dưới đây). Hỏi tiếp thì gửi lại cả `lich_su` (vai `nguoi`,
   `tro_ly`, tối đa 40 lượt) cùng `dac_ta` đang có.
3. `POST /rest/v1/rpc/tao` với header `Content-Profile: sinh_tao` và thân `{"dac_ta": …, "mo_ta": "…", "thu": true}`
   để xem trước một đặc tả đã sửa tay: hàm chạy thật trong giao dịch con rồi hủy.
4. Đúng ý thì gọi lại với `"thu": false`. Kết quả `ok: true` kèm `duong_dan` (`/sinh/#/<bảng>`); bảng hiện trên menu
   `/sinh` của mọi đơn vị, mỗi đơn vị chỉ thấy dòng của mình.

Trợ lý hỏi từng bước như người tư vấn (#661): mỗi lượt trả một trong bốn dạng ở `dang` — `hoi` (một câu hỏi, 2–4
`lua_chon` bấm được), `de_xuat` (đặc tả đầu tiên), `bao_thay_doi` (đặc tả đã sửa theo ý người dùng), `cach_tam`
(việc chưa hỗ trợ, ví dụ tệp đính kèm, kèm cách làm tạm như một ô chữ để dán đường dẫn; `lua_chon` luôn là `dong_y`,
`khong`). Trợ lý dùng được luật cột của mục 8.9 và duyệt một, hai bước của mục 8.11: người dùng cần ai đó duyệt thì
đặc tả có `duyet`, không còn ô "Tình trạng duyệt" tự làm (năm tên cột duyệt là tên dành riêng). Lời nhắn ở
`loi_nhan` (cũng là `giai_thich`). Lời dặn mô hình (`TRO_LY` trong `sinh_tu_van.py`):
nói bằng lời thường, không thuật ngữ CSDL; hỏi tối đa 5 câu trước đề xuất đầu tiên, người dùng bảo cứ làm thì đề xuất
luôn và nói rõ điều đã giả định; chỉ đưa cách làm tạm vào đặc tả khi người dùng đồng ý; không hỏi thông tin cá nhân.
Trong một lượt, mô hình được gọi tối đa 4 lần bốn công cụ chỉ đọc:

- `ung_dung_da_co`: ứng dụng trong Danh mục (đọc bằng token người gọi) và bảng `sinh` đơn vị đã tạo còn tồn tại
  (`sinh_tao.da_tao`), lọc theo từ khóa; lượt đầu máy chủ tự chạy cùng `tim_mau` để trợ lý biết trước.
- `tim_mau`: tìm trong thư viện 10 mẫu (`services/svc-files/src/svc_files/sinh_mau.json`: mượn phòng, công tác, đề
  tài NCKH, thiết bị, minh chứng kiểm định, coi thi, góp ý, báo hỏng, đăng ký xe, khen thưởng), so từ khóa bỏ dấu.
  Mượn phòng (một bước), công tác, đề tài NCKH (hai bước) có duyệt; vài mẫu có luật cột (mặc định hôm nay, giới hạn
  số, ngày về sau ngày đi, chọn nhiều thiết bị).
- `kiem_thu`: xem trước một đặc tả qua `sinh_tao.tao` với `thu: true` bằng token người gọi (chế độ sửa: `sinh_tao.sua`).
- `doc_ung_dung`: đọc đặc tả đang chạy của một bảng đơn vị đã tạo (`sinh_tao.dac_ta`, token người gọi).

Chế độ sửa (#662): gửi thêm `"bang": "<tên bảng>"` (luật tên bảng dưới đây, sai thì 422). Máy chủ đọc đặc tả đang
chạy trước khi gọi mô hình; bảng không có hay của đơn vị khác thì trả ngay `ok: false`, `dang` = `hoi` với lỗi của hàm,
không gọi mô hình. Đọc được thì mô hình nhận thêm lời dặn những gì `sinh_tao.sua` đổi được, không đổi được (mục 8.10);
`dac_ta` không gửi thì lấy bản đang chạy; xem trước, `kiem_thu` dùng `sinh_tao.sua` với `thu: true`; `thay_doi` so
với bản đang chạy chứ không với `dac_ta` gửi lên; lượt đầu không tự tìm ứng dụng, mẫu. Lưu bản sửa là
`POST /rest/v1/rpc/sua` với `thu: false` do người dùng gọi.

Cả lượt gói trong 85 giây; hết số lần hay sắp hết giờ thì mô hình phải trả lời ngay. Mô hình trả sai định dạng hai lần
liền thì trợ lý quay về cách cũ (một lần gọi ra thẳng đặc tả, `dang` = `de_xuat`). Đặc tả đề xuất luôn được xem trước
trước khi trả; còn lỗi của đặc tả và còn giờ thì mô hình được sửa một lần. Máy chủ tự tính, không để mô hình viết:
`tom_tat` (thẻ tóm tắt: mục đích, ai nhập, ai xem, các ô thông tin, báo cáo, mẫu in), `thay_doi` (đổi gì so với
`dac_ta` gửi lên),
`du_lieu_mau` (5 dòng ví dụ theo kiểu từng ô). Thêm `da_co` (ứng dụng giống yêu cầu đã có), `mau` (mẫu trợ lý
dựa vào), `buoc` (các bước trợ lý đã làm trong lượt).

Nháp hội thoại lưu trong CSDL theo đúng đơn vị và người trong token, mỗi người tối đa 20 nháp; gọi qua `/rest/v1/rpc/`
với header `Content-Profile: sinh_tao`, chỉ quản trị đơn vị gọi được:

| Hàm | Thân | Trả |
|-----|------|-----|
| `nhap_luu` | `{id?, tieu_de, lich_su, dac_ta?, bang?}`; không `id` là nháp mới | `{ok, id, loi}` |
| `nhap_ds` | `{}` | `{ok, nhap: [{id, tieu_de, cap_nhat, bang}], loi}`, mới nhất trước |
| `nhap_doc` | `{id}` | `{ok, nhap: {id, tieu_de, lich_su, dac_ta, bang, cap_nhat}, loi}` |
| `nhap_xoa` | `{id}` | `{ok, loi}` |
| `da_tao` | `{}` | `{ok, bang: [{bang, nhan, gioi_thieu, luc}], loi}`, bảng đơn vị đã tạo còn tồn tại |

Nháp không có, hay của người khác, đều trả mã `khong_co`; quá 20 nháp trả `qua_han_muc`. `tieu_de` 1–120 ký tự,
`lich_su` 1–40 lượt `{vai, noi_dung}` (nội dung tối đa 4 000 ký tự), `dac_ta` tối đa 80 000 ký tự, `bang` theo luật
tên bảng dưới đây.

Đặc tả `app-spec` v1: `phien_ban` = 1; `bang`, `cot[].ten` chữ thường không dấu, số, `_`, 2–30 ký tự, không có tiền
tố `pg_`, không là từ khóa dành riêng; `bang` khác `rpc`, `cot[].ten` không trùng cột chuẩn (`id`, `tenant_id`,
`created_by`, `created_at`); `nhan` `{vi, en}`;
1–30 cột, kiểu `chu_ngan`, `chu_dai`, `so_nguyen`, `so_thuc`, `dung_sai`, `ngay`, `ngay_gio`, `mot_lua_chon` (2–30 lựa
chọn); `bat_buoc`, `khong_trung`; tối đa 5 báo cáo (mục 8.6) và 3 mẫu in (mục 8.7); luật cột và hai kiểu
`nhieu_lua_chon`, `lien_ket` (mục 8.9), `duyet` (mục 8.11). Lỗi trả trong `loi`, mỗi lỗi có
`duong` (vd `cot[2].ten`), `ma`, `thong_bao`.

Giới hạn:

- Sửa, gỡ bảng đã tạo chỉ trong giới hạn của mục 8.10; việc khác vẫn qua Studio (mục 8.1).
- Trợ lý chỉ đọc và xem trước, không tự tạo, sửa hay gỡ bảng: các việc đó do người dùng gọi.
- Mỗi đơn vị tối đa 3 bảng trong 24 giờ (`toi_da_moi_ngay`); mỗi lần tạo ghi vào `sinh_khung.tao_lan`.
- Lời mô tả qua cùng máy khách với Hỏi đáp: che số giấy tờ, điện thoại, email, số tài khoản, **không che tên người và
  địa chỉ**. Không nhập thông tin cá nhân vào lời mô tả.
- Chưa hỗ trợ: duyệt quá hai bước hay chọn người duyệt theo phòng, quyền xem, sửa khác nhau theo vai trò (RLS theo
  đơn vị), thông báo, tệp đính kèm, trường tính toán.

Kiểm: `db/tests/test_sinh_tao.py` (quyền, công tắc, hạn mức, tên cấm, xem trước không để lại gì, mọi mẫu của thư
viện qua được hàm); `db/tests/test_sinh_tro_ly.py` (nháp chỉ của đúng người, đúng đơn vị; hạn mức; `da_tao`);
`services/svc-files/tests/test_sinh_tu_van.py` (vòng công cụ với mô hình giả theo kịch bản, giới hạn bước, quay về
cách cũ, chế độ sửa với `rpc/sua` giả); `services/svc-files/tests/test_sinh_tro_ly.py` (thư viện mẫu, tóm tắt,
thay đổi, dữ liệu mẫu);
`scripts/kiem_sinh.py` qua WAF với token thật (văn thư bị từ chối,
công tắc không lộ qua `/rest/v1`, mẫu in 13 650 ký tự lọt CRS, form xem trước trùng mô tả PostgREST sau khi tạo);
trang: `apps/office/tests/sinhBuilder.test.ts`, `tests/e2e/sinh-builder.spec.ts` (giả các API, không tạo,
sửa, gỡ bảng thật).

### 8.9. Luật cột và liên kết

`sinh_tao.tao` nhận thêm các khóa tùy chọn trong `cot[]`; đặc tả vẫn `phien_ban: 1` (#663, migration
`1792281605200_sinh_luat_cot`). Mỗi luật thành ràng buộc của PostgreSQL, nên dữ liệu sai bị CSDL từ chối dù gửi qua
`/sinh`, gọi thẳng `/rest/v1` hay sửa trong Studio.

| Khóa | Áp cho | Trong CSDL |
|---|---|---|
| `mac_dinh` | Mọi kiểu trừ `nhieu_lua_chon`, `lien_ket`. `ngay`: `"YYYY-MM-DD"` hoặc `"hom_nay"` (ngày theo giờ Việt Nam); `ngay_gio`: `"bay_gio"`; `mot_lua_chon`: một giá trị trong `lua_chon`; số phải nằm trong `toi_thieu`, `toi_da` | `default` |
| `toi_thieu`, `toi_da` | `so_nguyen` (số nguyên), `so_thuc`; `toi_thieu` ≤ `toi_da` | `check` tên `<cột>_gioi_han` |
| `sau_cot` | `ngay`, `ngay_gio`: tên một cột ngày hay ngày giờ khác của bảng | `check (cột is null or sau_cot is null or cột >= sau_cot)`, tên `<cột>_sau_cot` |
| Kiểu `nhieu_lua_chon` | `lua_chon` 2–30 như `mot_lua_chon` | `text[]`, `check` tên `<cột>_lua_chon`: mọi phần tử thuộc danh sách, không trùng, không rỗng; `bat_buoc` thì ít nhất một |
| Kiểu `lien_ket` | `bang_lien_ket`: một bảng khác do chính đơn vị tạo bằng `tao` (theo `sinh_khung.tao_lan`), còn tồn tại | `bigint`, khóa ngoại `(tenant_id, cột) → (tenant_id, id)` tên `<cột>_lien_ket` |

Bảng mới luôn có `unique (tenant_id, id)`. Bảng đích tạo trước migration này chưa có thì lần tạo bảng liên kết thêm
vào và ghi trong `thao_tac`. PostgreSQL kiểm khóa ngoại bằng quyền chủ bảng, không qua RLS; nhưng `moc_cot_chuan` ép
`tenant_id` theo token, nên một dòng chỉ trỏ được tới dòng cùng đơn vị: gửi `id` của đơn vị khác thì CSDL từ chối như
`id` không có. Dòng đang được trỏ tới thì không xóa được.

Mã lỗi mới của đặc tả: `khong_ap_dung` (khóa không dùng cho kiểu đó), `ngoai_khoang` (`toi_thieu` > `toi_da`, mặc định
ngoài giới hạn), `bang_khong_co` (bảng liên kết không phải của đơn vị, hay là chính bảng đang tạo); sai kiểu, sai lựa
chọn, cột không có vẫn là `kieu_sai`, `lua_chon_sai`, `cot_khong_co`. Báo cáo không nhóm theo cột chọn nhiều; cột chọn
nhiều không đặt `khong_trung`.

OpenAPI của PostgREST không có `CHECK`, nên chú thích của cột có luật thêm một dòng `luat: {json}` ngay sau dòng
`en: …`, vd:

```text
Phương tiện
luat: {"kieu": "nhieu_lua_chon", "lua_chon": ["Xe khách", "Máy bay", "Tàu hỏa"]}
```

`note()` của `/sinh` bỏ dòng này khỏi gợi ý dưới ô. `xem_truoc` của `tao` mang cùng luật dạng JSON Schema: `default`,
`minimum`, `maximum`, `items.enum`, `uniqueItems`, `minItems`; cặp ngày nằm ở `x-moc-range` của gốc như
`schema-form.js`. Trợ lý tạo ứng dụng đề xuất các khóa này (mục 8.8);
thẻ tóm tắt, danh sách thay đổi và dữ liệu mẫu của trợ lý ghi luật bằng lời thường.

Trang `/sinh` đọc dòng `luat:` (`apps/sinh/public/openapi.js`) và vẽ ô theo luật; CSDL vẫn kiểm lại mọi luật:

- Chọn nhiều: các ô đánh dấu theo `lua_chon`, không trùng; `bat_buoc` thì phải chọn ít nhất một.
- `toi_thieu`, `toi_da`: giới hạn của ô số, báo dưới ô trước khi gửi.
- `mac_dinh`: điền sẵn ở form thêm mới; `hom_nay` là ngày hôm nay theo giờ Việt Nam. Ô ngày giờ `bay_gio` để trống,
  CSDL ghi lúc lưu.
- `sau_cot`: hai ô ngày dùng `x-moc-range` của `schema-form.js` (bộ chọn ngày không mời chọn ngày trước); cặp có ô
  ngày giờ thì trang so thời điểm trước khi gửi, báo "Không được trước «ô kia»".
- Liên kết: ô chọn. Trang nạp `id` và cột nhãn (cột chữ đầu tiên) của bảng đích qua `/rest/v1` bằng token người
  dùng, nên chỉ có dòng của đơn vị mình (RLS). Chưa nạp xong hay không nạp được thì vẫn là ô số `id`.
- Danh sách hiện cột chọn nhiều nối bằng dấu phẩy, cột liên kết bằng nhãn của dòng được trỏ tới.

Kiểm: `db/tests/test_sinh_luat.py` (từng khóa sai bị từ chối đúng `duong`, `ma`; dữ liệu vi phạm bị chặn ở vai người
dùng; liên kết không ra khỏi đơn vị; chú thích có dòng `luat:`); `apps/sinh/tests/openapi.test.js` (`note()` bỏ dòng
`luat:`, `duyet:`); `apps/sinh/tests/luat.test.js` (ô theo từng luật, ô liên kết giữ `id` đang dùng, cặp ngày giờ).

### 8.10. Sửa, gỡ ứng dụng đã tạo

Quản trị đơn vị sửa, gỡ được bảng do chính đơn vị mình tạo bằng `tao` (#662, migration `1792281605300_sinh_sua`).
Ba hàm cùng mô hình tin cậy với `tao` (SECURITY DEFINER, chủ `moc_studio`, chỉ `tenant_admin` có EXECUTE, công tắc
`tao_cai_dat` phải bật cho `sua`, `xoa`), gọi như `rpc/tao` với `Content-Profile: sinh_tao`:

| Hàm | Trả | Làm gì |
|---|---|---|
| `rpc/dac_ta` `{"bang"}` | `{ok, dac_ta, loi}` | Đặc tả mới nhất của bảng trong `sinh_khung.tao_lan` |
| `rpc/sua` `{"bang", "dac_ta", "mo_ta", "thu"}` | Như `tao`: `ok, bang, duong_dan, thao_tac, sql, xem_truoc, loi` | So đặc tả mới với bản mới nhất rồi đổi bảng; `thu: true` chạy thật trong giao dịch con rồi hủy |
| `rpc/xoa` `{"bang", "xac_nhan"}` | `{ok, loi}` | Gỡ bảng, kiểu lựa chọn của bảng, báo cáo và mẫu in của bảng; không có `thu` |

"Bảng của đơn vị" là bảng còn tồn tại mà dòng sổ mới nhất của tên đó trong `tao_lan` thuộc đơn vị trong token và
không phải lần gỡ. Đơn vị khác gọi thì nhận `khong_co` như bảng không có. Mỗi lần `sua` (không `thu`), `xoa` ghi một
dòng `tao_lan` với `loai` = `sua`, `xoa` (lần tạo là `tao`); hạn mức tạo chỉ đếm `loai = 'tao'`. Mỗi lệnh DDL vẫn qua
khung và vào sổ kiểm toán như lệnh của Studio.

Bảng trong `sinh` dùng chung cho mọi đơn vị, nên mọi kiểm "đã có dòng", "đã có dữ liệu" dưới đây tính cả dòng của đơn
vị khác.

`sua` cho phép:

- Thêm cột. Cột mới bắt buộc thì cần `mac_dinh`, trừ khi bảng chưa có dòng nào. Cột mới luôn nằm cuối bảng (và cuối
  `xem_truoc`), dù đặc tả đặt ở đâu; đổi thứ tự cột trong đặc tả không đổi thứ tự trong bảng.
- Đổi nhãn, gợi ý, tên và giới thiệu của ứng dụng (chú thích).
- Thêm lựa chọn, giữ thứ tự của đặc tả (`alter type … add value … before/after`). Lựa chọn vừa thêm chưa đặt làm
  `mac_dinh` được trong cùng lần sửa: PostgreSQL chỉ cho dùng giá trị enum mới sau khi giao dịch commit.
- Nới `do_dai_toi_da`; bật, tắt `bat_buoc` (bật chỉ khi không dòng nào để trống ô đó).
- Sửa luật của mục 8.9 (mặc định, giới hạn, `sau_cot`, lựa chọn của ô chọn nhiều, bảng liên kết). Ràng buộc thêm lại
  thì PostgreSQL kiểm mọi dòng đã có: dòng nào không thỏa thì cả lần sửa bị từ chối.
- Thay báo cáo, mẫu in của đơn vị cho bảng: xóa những cái đặc tả cũ đã tạo (theo tên) rồi thêm theo đặc tả mới; báo
  cáo, mẫu in người dùng tự thêm trên `/sinh` giữ nguyên.
- Bỏ cột chưa có giá trị ở dòng nào và không còn báo cáo nào nhóm, tính theo nó; cột lựa chọn thì bỏ cả kiểu.

Còn lại bị từ chối với mã `khong_sua_duoc` và lời giải thích: đổi `bang`, đổi kiểu cột, bỏ, đổi tên hay đổi thứ tự
lựa chọn đã có, thu hẹp độ dài, đổi `khong_trung`, bỏ cột có dữ liệu, dữ liệu đã có không thỏa luật mới. Tối đa 20 lần
sửa mỗi đơn vị trong 24 giờ (`qua_han_muc`).

`xoa` cần `xac_nhan` đúng `nhan.vi` của đặc tả mới nhất (bỏ dấu cách ở hai đầu; sai thì `xac_nhan_sai`). Từ chối
(`khong_xoa_duoc`) khi đơn vị khác đã có dòng trong bảng, hay một bảng khác đang liên kết tới (mục 8.9). Gỡ xong thì
tên bảng trống lại: đơn vị nào tạo lại thì là chủ mới.

Trang Tạo ứng dụng (#662) liệt kê ứng dụng đơn vị đã tạo (`da_tao`) và nháp có `bang`, mỗi mục có nút **Sửa ứng
dụng này**: trang đọc `dac_ta`, xem trước bằng `sua` với `thu: true`, gửi `bang` cho trợ lý; nút tạo thành **Lưu thay
đổi** (`thu: false`). Trao đổi khi sửa không lưu thành nháp. **Gỡ ứng dụng** gọi `xoa` sau khi người dùng gõ đúng tên
ứng dụng; gỡ xóa luôn dữ liệu của đơn vị trong bảng, không có bước xem trước. WAF loại trừ 10037 cho `rpc/sua`
([`platform/apisix/README.md`](../platform/apisix/README.md)); `xoa`, `dac_ta` không có chữ tự do nên không cần.

Kiểm: `db/tests/test_sinh_sua.py` (từng thay đổi được và bị từ chối, xem trước không để lại gì kể cả lựa chọn mới,
đơn vị khác không đọc, sửa, gỡ được, hạn mức, sổ kiểm toán có lệnh DDL).

### 8.11. Duyệt một, hai bước

Đặc tả cho `tao` thêm khóa tùy chọn `duyet` (#664, migration `1792281605400_sinh_duyet`):

```json
"duyet": {"buoc": [{"vai": "manager", "nhan": {"vi": "Trưởng phòng duyệt", "en": "Manager"}},
                   {"vai": "director", "nhan": {"vi": "Giám đốc duyệt"}}]}
```

- Một hoặc hai bước; vai là `manager`, `director` hay `tenant_admin`, hai bước không cùng vai (`vai_trung`).
- Bảng có thêm cột `trang_thai` (enum Chờ duyệt, Đã duyệt, Từ chối), `buoc_duyet`, `y_kien_duyet`, `nguoi_duyet`,
  `luc_duyet`. Năm tên này dành riêng: cột người dùng trùng tên bị từ chối (`ten_danh_rieng`). Chú thích bảng có
  dòng `duyet: {...}` cho trang. Báo cáo nhóm theo `trang_thai` được.
- Trigger `moc_duyet` (`sinh_khung.duyet`) đọc vai, người từ claim của token. Dòng mới luôn Chờ duyệt ở bước 1, máy
  ghi `buoc_duyet`, `nguoi_duyet`, `luc_duyet`. Duyệt là đổi `trang_thai` (kèm `y_kien_duyet` nếu muốn): chỉ vai của
  bước đang chờ, người tạo dòng không tự duyệt, người duyệt không sửa ô khác trong cùng lần. Đã duyệt ở bước 1 của
  hai bước thì sang bước 2, vẫn Chờ duyệt; Từ chối kết thúc.
- Dòng đã có kết quả chỉ quản trị đơn vị sửa, xóa được; kết quả không đổi lại được.
- Duyệt chạy trên động cơ quy trình (migration `1792281605600_sinh_duyet_quy_trinh`): mỗi dòng có một phiên của
  quy trình Flowable dùng chung `sinh-duyet` (`services/svc-workflow/processes/sinh/sinh-duyet.bpmn20.xml`), một hay
  hai việc duyệt, nhóm ứng viên `t:<đơn vị>:<vai của bước>`, businessKey `<đơn vị>:<bảng>:<id>`. CSDL vẫn là nơi
  kiểm: thêm dòng, quyết định một bước, xóa dòng còn chờ thì trigger ghi thêm một dòng vào hàng
  `core.sinh_duyet_viec` trong cùng giao dịch; svc-workflow (`sinh_duyet.py`) đọc hàng theo thứ tự (mỗi
  `MOC_SINH_DUYET_INTERVAL_S` giây, mặc định 3) rồi đưa Flowable theo: khởi chạy phiên, hoàn thành việc của bước vừa
  quyết với người nhận việc là người duyệt, hủy phiên của dòng đã xóa. Flowable chưa lên thì dòng hàng chờ vòng sau.
- Duyệt từ **Việc của tôi** (Action `completeTask`, kết quả `duyet` hay `tu_choi`, `data.y_kien` tùy chọn) hay từ nút
  của `/sinh` (`POST /api/workflow/sinh/duyet/<bảng>/<id>`, token client `app-sinh`): svc-workflow ghi quyết định qua
  PostgREST bằng chính token của người duyệt, nên trigger kiểm như mọi lần ghi, rồi hoàn thành việc trong Flowable
  cùng lượt. Trigger từ chối thì không chạm tới quy trình. Ai ghi thẳng `/rest/v1` cũng qua đúng trigger, quy trình
  theo sau qua hàng.
- Việc đang chờ: người có vai của bước trong đơn vị (trừ người tạo dòng) nhận thông báo `sinh.duyet` ở chuông; việc
  hiện trong **Việc của tôi** của trưởng phòng, lãnh đạo đơn vị (quản trị đơn vị không có hộp việc, duyệt ở `/sinh`).
- Lịch sử duyệt: `GET` cùng đường trả từng bước từ lịch sử Flowable (bước, vai, người, kết quả, ý kiến, lúc nhận,
  lúc xong), cho người đọc được dòng đó qua PostgREST. **Giám sát quy trình** (`/quy-trinh`, lãnh đạo đơn vị) hiện
  phiên của đơn vị mình, vẽ sơ đồ từ BPMN DI (bước đang chờ, bước đã xong) và người làm từng bước.
- Dòng đang chờ từ trước migration được đưa vào hàng lúc nâng cấp, nên cũng có phiên quy trình.
- `sua` thêm duyệt được khi bảng chưa có dòng nào; đổi nhãn bước được; đổi vai, thêm bớt bước hay bỏ duyệt thì
  `khong_sua_duoc`. `xoa` bỏ cả kiểu `<bang>_trang_thai`.

Trên `/sinh` (`apps/sinh/public/duyet.js`), bảng có dòng `duyet:` không có ô cho năm cột duyệt:

- Mỗi dòng có nhãn trạng thái: Chờ duyệt kèm bước N/M và nhãn bước, Đã duyệt hay Từ chối; thêm lần duyệt gần nhất và
  ý kiến nếu có.
- Người có vai của bước đang chờ, không phải người tạo dòng, thấy ô ý kiến (không bắt buộc) và hai nút **Duyệt**,
  **Từ chối**. Mỗi lần bấm là `POST /api/workflow/sinh/duyet/<bảng>/<id>` với `{"ket_qua": "duyet" | "tu_choi",
  "y_kien"?}`. Trigger từ chối thì trang báo nguyên câu của trigger, vd "duyệt: người tạo dòng không tự duyệt".
- Mục **Lịch sử duyệt** của mỗi dòng (mở ra mới tải) liệt kê từng bước: người, kết quả, giờ, ý kiến, hay đang chờ.
- Ô **Chờ tôi duyệt** ở phần tìm, lọc (chỉ hiện khi vai của mình duyệt một bước) lọc dòng `trang_thai` Chờ duyệt,
  `buoc_duyet` là bước của vai mình, `created_by` khác mình.
- Dòng đã có kết quả không có nút Sửa, Xóa, trừ với quản trị đơn vị.
- Vai, người đọc từ claim Hasura của token chỉ để hiện nút; trigger mới là nơi kiểm.

Kiểm: `db/tests/test_sinh_duyet.py` (luồng hai bước, từng lần duyệt bị từ chối, đặc tả sai, khung giữ trigger, sửa
thêm duyệt, hàng việc cho svc-workflow); `services/svc-workflow/tests/test_sinh_duyet.py` (hàng → quy trình, thông
báo, duyệt qua PostgREST, Flowable lỗi, hộp việc, Giám sát quy trình); `apps/sinh/tests/duyet.test.js` (khi nào có
nút, thân yêu cầu duyệt, lịch sử, đường lọc Chờ tôi duyệt, câu của trigger); `apps/office/tests/sinhApproval.test.ts`.
