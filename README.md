# 🏢 HỆ THỐNG QUẢN LÝ NHÀ TRỌ (SOA — API GATEWAY + 5 SERVICES)

- **Frontend**: Flutter Web (Provider, go_router, Material 3), gửi request API qua **API Gateway :8000**
- **Backend**: Django REST Framework + SimpleJWT — 1 Gateway + 5 service, **mỗi service 1 process, 1 port, 1 database**
- **Database**: Microsoft SQL Server (mssql-django) hoặc SQLite (`DB_ENGINE=sqlite`)

---

## 🏛️ KIẾN TRÚC

```
Flutter Web
     │  (chỉ gọi :8000)
     ▼
API Gateway :8000  ── /api/system/health/      (kiểm tra /health/ của 5 service)
     │             ── /api/dashboard/summary/  (tổng hợp số liệu Dashboard)
     │
     ├── /api/auth/*, /api/users/*                               ─► Identity Service        :8001  nhatro_identity_db
     ├── /api/properties/*, /api/rooms/*, /api/maintenance/*,
     │   /api/maintenance-history/*                               ─► Property & Maintenance  :8002  nhatro_property_db
     ├── /api/tenants/*                                          ─► Tenant Service          :8003  nhatro_tenant_db
     ├── /api/contracts/*                                        ─► Contract Service        :8004  nhatro_contract_db
     └── /api/billing/*, /api/notifications/*                    ─► Billing & Notification  :8005  nhatro_billing_db
```

| Service | Port | Trách nhiệm (owner dữ liệu) |
| :--- | :--- | :--- |
| **Identity** | 8001 | Đăng ký, đăng nhập, JWT access/refresh, đăng xuất (blacklist), đổi mật khẩu, tài khoản, role |
| **Property & Maintenance** | 8002 | Nhà trọ (mã, khu vực, trạng thái ACTIVE/INACTIVE/DELETED), phòng (loại, giá, diện tích, số người tối đa/hiện tại, trạng thái), tìm kiếm/lọc/sắp xếp, bảo trì & lịch sử bảo trì |
| **Tenant** | 8003 | Hồ sơ người thuê, liên hệ, lịch sử thuê (**không** quản lý mật khẩu) |
| **Contract** | 8004 | Hợp đồng: tạo, xem, gia hạn (đổi giá không hồi tố), kết thúc + quyết toán, sổ cái tiền cọc, theo dõi hạn / quá hạn |
| **Billing & Notification** | 8005 | Hóa đơn (phòng/điện/nước/dịch vụ), thanh toán, công nợ, thông báo |

**Nguyên tắc SOA đang áp dụng**
- Mỗi service chạy với settings riêng (`backend/config/service_settings/<service>.py`): chỉ cài app của nó và chỉ có database của nó → không thể truy vấn model của service khác.
- **Đồng bộ phòng/khách (Contract → Property/Tenant):** tạo hợp đồng ACTIVE hoặc kích hoạt → phòng `OCCUPIED`, khách `ACTIVE` (gắn `room_id`); quyết toán xong (`TERMINATED`) → phòng `AVAILABLE`, khách `MOVED_OUT` (trừ khi khách còn hợp đồng khác). Phòng đang bảo trì/ngừng hoạt động không bị đổi. Gọi bằng JWT của người dùng sau khi hợp đồng đã commit; nếu lỗi, hợp đồng vẫn lưu và phản hồi có `sync.ok=false` để chạy lại `POST /contracts/{id}/sync/` (idempotent). Chưa có hàng đợi/outbox tự thử lại.
- Liên kết giữa service bằng **ID** (`owner_id`, `room_id`, `tenant_id`, `contract_id`, `user_id`), không có Foreign Key chéo.
- Xác thực **stateless**: Identity ký JWT có claim `role`, `username`, `full_name`, `is_superuser`; các service khác chỉ xác minh chữ ký (cùng `JWT_SIGNING_KEY`), không đọc DB Identity.
- Flutter gửi request API qua Gateway. Khi chạy toàn bộ hệ thống trên loopback, từng service phục vụ trang web qua cổng riêng theo mặc định.
- Gateway xử lý service lỗi: không kết nối được → `503`, quá thời gian → `504` (timeout cấu hình bằng `GATEWAY_CONNECT_TIMEOUT` / `GATEWAY_READ_TIMEOUT`).
- `backend/common/` là thư viện hạ tầng dùng chung (health check, đọc role từ JWT) — không chứa model nghiệp vụ.

**Phân quyền (kiểm tra ở backend)**
- `ADMIN`: toàn bộ dữ liệu. `LANDLORD`: dữ liệu thuộc phạm vi quản lý của mình. `TENANT`: xem phòng đang thuê, báo bảo trì và xem hoặc hủy yêu cầu do mình tạo. Tài khoản `STAFF` cũ có quyền giới hạn như `TENANT`.
- Đăng ký công khai chỉ được chọn `LANDLORD` hoặc `TENANT`. Người dùng không thể tự đổi `role`, `is_active`, `username` qua `/api/auth/me/`.
- `/api/users/`: chỉ `ADMIN` được đổi `role`/`is_active` và xóa tài khoản; `LANDLORD` chỉ được tạo tài khoản `TENANT`.

---

## 🚀 KHỞI CHẠY

### 1. Backend

```bash
cd backend
.\venv\Scripts\Activate.ps1          # hoặc: source venv/bin/activate
pip install -r requirements.txt

# Cấu hình: sao chép .env.example -> .env, đặt SECRET_KEY; khi phát triển đặt DEBUG=True
# (mặc định DEBUG=False; thiếu SECRET_KEY khi DEBUG=False thì service không khởi động)

# (SQL Server) tạo các database từ cấu hình DB_NAME_* trong .env
python scripts/create_db.py

# Migrate DB của từng service + chạy Gateway và 5 service
python run_all_services.py --migrate

# Chỉ nạp dữ liệu mẫu vào DB phát triển mới. Chạy lại có thể đặt lại mật khẩu.
python scripts/seed_data.py
```

Các lần sau chỉ cần `python run_all_services.py` (tùy chọn: `--only identity property`, `--reload`, `--host 0.0.0.0`).
Từ thư mục gốc cũng có thể chạy `python run_all.py` hoặc `.\run_all.bat` (gọi `backend/run_all_services.py`, nhận cùng tham số).

Các lệnh `python scripts/...` chạy từ thư mục `backend/`. Script `scripts/seed_local_demo.py`
dành riêng cho bộ demo cục bộ. Mặc định script chỉ xem trước, chỉ ghi khi có `--apply`.
Không cần chạy các script seed để chuyển thư mục hoặc khởi động lại hệ thống.

Chạy riêng 1 service (ví dụ để debug):

```bash
python manage.py runserver 8002 --settings=config.service_settings.property
cd api_gateway && python manage.py runserver 8000
```

> **Nâng cấp database đang có**: chạy `python run_all_services.py --migrate` một lần. Migration
> `property_service/0002_merge_soa_maintenance_fields` chỉ **thêm cột** (`reported_by_id`, `previous_room_status`,
> `started_at` cho bảo trì; `initial_electric_reading`, `initial_water_reading` cho phòng) và trạng thái phòng `RESERVED`,
> không xóa dữ liệu. Người dùng cần **đăng nhập lại** để nhận JWT có claim `role`.
> Migration `contract_service/0003_one_active_contract_per_room` giới hạn mỗi phòng ở một hợp đồng hiệu lực.
> Nếu phát hiện phòng có hợp đồng trùng, migration sẽ dừng và báo `room_id` để xử lý dữ liệu trước khi chạy lại.

**Identity trên SQL Server.** Khi tạo database mới, Django dùng bản gộp trong
`backend/config/blacklist_migrations/` để tạo khóa `bigint` ngay từ đầu cho SimpleJWT.
Nếu lịch sử dừng ở `token_blacklist.0007` và cấu trúc bảng vẫn khớp với 0007, sao lưu database
rồi chạy `python manage.py migrate token_blacklist --settings=config.service_settings.identity`
từ thư mục `backend`. Bản 0008 dành cho SQL Server tạm gỡ ràng buộc duy nhất trên `token_id`,
đổi kiểu khóa và khôi phục ràng buộc trong cùng giao dịch. Không hạ phiên bản database đã
hoàn tất hoặc dùng `--fake` để bỏ qua lỗi.

### 2. Kiểm tra

```bash
cd backend
python testing/run_tests.py   # test từng service với settings riêng + test Gateway
```

- Trạng thái hệ thống: `http://127.0.0.1:8000/api/system/health/`
- Swagger của từng service: `http://127.0.0.1:800X/api/docs/`

### 3. Frontend Web theo cổng service

Từ thư mục gốc, sau khi đã cài dependencies và migrate database:

```powershell
.\run_all.bat
```

Lệnh cần Flutter trong PATH, build Flutter Web rồi khởi động Gateway và năm service. Mở
[Dashboard](http://127.0.0.1:8000/). Khi chuyển trang, thanh địa chỉ đổi sang cổng của
service, ví dụ [Tài khoản](http://127.0.0.1:8001/accounts) và [Phòng](http://127.0.0.1:8002/rooms).
Các trang dùng cùng phiên Flutter tại Gateway, và các lệnh gọi API vẫn đi qua Gateway.
Cổng lấy từ `GATEWAY_PORT` và cổng trong các biến `*_SERVICE_URL` của `backend/.env`.
Dùng `PROPERTY_SERVICE_URL=http://127.0.0.1:8102` nếu muốn chuyển Nhà trọ và Phòng
sang cổng `8102`. Sau khi khởi động lại backend và tải lại trang, menu sẽ hiển thị
`:8102` và bấm **Nhà trọ** sẽ mở `localhost:8102/properties`. Flutter nhận cổng
lúc chạy từ Gateway, nên các service không cần truyền cổng khi build Flutter.
Dùng cùng một hostname khi mở các cổng để trình duyệt dùng chung phiên.
Khi đổi cổng, trình duyệt tải trang mới và dùng lại JS, CanvasKit, font của cùng lần chạy Gateway.
Khởi động lại Gateway sau mỗi lần build để đổi URL bộ nhớ đệm. HTML luôn được kiểm tra lại.
Chạy một phần bằng `--only` hoặc bind ra LAN vẫn cần `--web` nếu muốn phục vụ giao diện.
Project giữ các cấu hình Flutter Web, Android, iOS và macOS. Các runner desktop Windows và Linux đã được bỏ.

### Chạy Flutter riêng để phát triển giao diện

Để dùng hot reload, chạy `.\run_all.bat --api-only` tại thư mục gốc rồi chạy Flutter riêng.
Khi dùng `--api-only`, phải tắt chuyển cổng ở lệnh Flutter bên dưới để giữ hot reload.
Theo mặc định, Flutter trên cổng ngẫu nhiên chuyển thẳng tới Gateway trước khi đăng nhập.
Gateway chuyển tiếp đường dẫn tới cổng service, ví dụ `localhost:60195/contracts` →
`localhost:8000/contracts` → `localhost:8004/contracts`. Có thể cần đăng nhập lại khi đổi origin.

```bash
cd frontend
flutter pub get
flutter run -d chrome --dart-define=SERVICE_PORT_NAVIGATION=false
# Gateway ở địa chỉ khác:
flutter run -d chrome --dart-define=API_GATEWAY_URL=http://192.168.1.10:8000
flutter analyze && flutter test
```

Ứng dụng yêu cầu **đăng nhập** và tự làm mới access token qua Gateway. Khi Gateway gặp lỗi, giao diện hiển thị
trạng thái lỗi và giữ dữ liệu đã tải trong phiên hiện tại nếu có.

---

## 🔌 ENDPOINT CHÍNH (qua Gateway :8000)

| Nhóm | Endpoint |
| :--- | :--- |
| Hệ thống | `GET /api/system/health/` · `GET /api/dashboard/summary/` (cần token) |
| Auth | `POST /api/auth/login/` · `refresh/` · `register/` · `logout/` · `change-password/` · `GET/PATCH /api/auth/me/` · `/api/users/` |
| Nhà trọ | `/api/properties/?search=&status=&district=&ward=` · `{id}/rooms/` · `{id}/stats/` · `{id}/room_matrix/` · `POST {id}/update_status/` · `summary/` · `DELETE` = xóa mềm nếu còn phòng |
| Phòng | `/api/rooms/?property_id=&status=&min_price=&max_price=&min_area=&max_area=&max_occupants=&floor=&district=&search=&sort=price_asc\|price_desc\|area_asc\|area_desc\|name_asc\|created_desc` · `GET/PATCH {id}/status/` · `{id}/check_rentable/` · `available/` · `occupied/` · `maintenance/` |
| Bảo trì | `/api/maintenance/?status=&priority=&room_id=&property_id=&search=` · `POST {id}/update_status/` · `{id}/start/` · `{id}/record_cost/` · `{id}/complete/` · `{id}/cancel/` · `GET {id}/history/` · `/api/maintenance-history/` |
| Người thuê | `/api/tenants/?search=&status=&room_id=` · `GET/POST {id}/history/` · `summary/` |
| Hợp đồng | `/api/contracts/?status=&room_id=&tenant_id=&search=&overdue=true&expiring_within=&ordering=` · `POST {id}/activate/` · `{id}/extend/` (alias `renew/`) · `{id}/deposits/` (GET sổ cọc, POST thu cọc) · `{id}/terminate/` (khách rời → TERMINATING) · `GET {id}/settlement-preview/` · `POST {id}/settle/` (→ TERMINATED) · `POST {id}/sync/` (chạy lại đồng bộ phòng/khách) · `GET {id}/history/` · `expiring/?days=` · `summary/` |
| Hóa đơn | `/api/billing/invoices/?status=UNPAID\|PAID\|OVERDUE\|DEBT` · `POST {id}/checkout/` · `POST {id}/cancel/` · `GET debt/` · `summary/` · `transfers/` |
| Thông báo | `/api/notifications/?unread=1&category=` · `GET ?scope=all` (ADMIN) · `POST {id}/read/` · `POST read-all/` · `DELETE {id}/` |

`/api/v1/...` vẫn được Gateway chấp nhận (alias của `/api/...`) để tương thích client cũ.

---

## Hóa đơn, chuyển khoản và nhắc hạn

Chạy migration Billing trước khi nâng cấp cả Billing và Contract. Từ thư mục `backend` trên Windows, dùng
`venv\Scripts\python.exe manage.py migrate --settings=config.service_settings.billing`.
Khởi động bản phát triển bằng `venv\Scripts\python.exe run_all_services.py --web`.

Migration Billing `0004_notification_room` lưu phòng tại thời điểm gửi và bổ sung phòng cho thông báo
cũ khi người nhận khớp với người nhận hoặc chủ trọ trên hóa đơn gốc.
Admin lọc theo nhà trọ trên màn hình Thông báo. Các thao tác đánh dấu
đã đọc chỉ áp dụng cho hộp thư cá nhân.

Dashboard lấy `monthly_revenue` từ Billing cho tháng hiện tại và 5 tháng trước theo giờ Việt Nam.
Mỗi tháng cộng `total_amount` của hóa đơn `PAID` theo `paid_at`, gồm phần cọc đã cấn trừ.
Hóa đơn thiếu thời điểm thanh toán không được xếp vào tháng nào.

### Nhận chuyển khoản qua SePay

Mỗi chủ trọ có một cấu hình riêng theo ID tài khoản Identity. Ví dụ, hai chủ trọ có ID 42 và 73
chạy lệnh cấu hình riêng cho từng ID. Trong SePay, chọn đúng một tài khoản nhận tiền cho mỗi webhook
và dùng hai khóa HMAC khác nhau. Đường dẫn lần lượt là `/api/billing/sepay/42/` và
`/api/billing/sepay/73/`. Không lấy số phòng, ID khách thuê hoặc số cuối username làm ID chủ trọ.
Billing chọn người nhận theo `landlord_id` trên hóa đơn đã đối chiếu hợp đồng.
Nếu thiếu cấu hình của chủ trọ đó, hệ thống dừng cấp QR.

**Cấu hình nhanh trên Windows**. Đăng nhập bằng tài khoản chủ trọ và mở **Cài đặt → Nhận tiền qua SePay → Kiểm tra cấu hình**.
Sao chép đường dẫn webhook để tạo webhook tiền vào trên SePay theo bước 3 bên dưới.
Chạy lệnh hiển thị trong giao diện tại thư mục gốc trên máy chủ Billing. Ví dụ với chủ trọ ID 42:

```powershell
.\backend\venv\Scripts\python.exe backend\manage.py configure_sepay 42 --settings=config.service_settings.billing
```

Nhập ngân hàng, số tài khoản thường, tên chủ tài khoản và khóa HMAC riêng của webhook. Xác nhận đúng ID.
Lệnh tự tạo thư mục và lưu tệp `backend/local/sepay/.env.sepay.42.json` được Git bỏ qua. Chỉ cấp quyền đọc cho tài khoản vận hành
Billing. Không gửi tệp hay khóa vào chat. Lệnh từ chối ghi đè. Nhấn **Kiểm tra cấu hình** để đọc lại ngay.
Trạng thái đã cấu hình chỉ xác nhận thông tin cục bộ hợp lệ. Kiểm tra nhật ký giao dịch và webhook trên SePay
để xác nhận kết nối. Không dùng chung webhook, khóa, tài khoản hay cơ sở dữ liệu giữa Test và Live.

Khi dùng ngrok cho hai tài khoản demo trên Windows, chạy `.\run_ngrok.bat` từ thư mục gốc
sau khi Gateway và Billing đã khởi động. Lệnh gọi `backend/scripts/run_ngrok.py` với chính sách
`backend/scripts/ngrok_sepay.yml` để chỉ mở các đường dẫn webhook đã khai báo.

**Cấu hình bằng biến môi trường**. Nếu đặt biến cho chủ trọ, Billing ưu tiên cả nhóm biến của chủ trọ đó.
Khi thiếu một phần, Billing từ chối tạo QR. Chỉ cần chọn một cách lưu cấu hình.

1. Liên kết tài khoản ngân hàng nhận tiền thật với SePay. Bản tích hợp dùng tài khoản thường, số nhận trên QR
   phải trùng `accountNumber` trên webhook. Chưa hỗ trợ ngân hàng yêu cầu số tài khoản ảo riêng cho QR.
2. Trong `backend/.env`, chép nhóm `SEPAY_42_*` từ [.env.example](backend/.env.example) và thay `42`
   bằng `landlord_id` trên hợp đồng. Đặt `BANK` đúng tên `gateway` của SePay và được VietQR hỗ trợ
   (ví dụ `Vietcombank`), `ACCOUNT` là số tài khoản giữ cả số 0 đầu, `HOLDER` là tên người thụ hưởng.
3. Tạo [webhook SePay](https://developer.sepay.vn/vi/sepay-webhooks/tich-hop-webhook) nhận giao dịch
   **tiền vào** của đúng tài khoản trên, gửi JSON qua POST tới
   `https://<ten-mien-gateway>/api/billing/sepay/42/` (thay ID tương ứng, giữ dấu / cuối).
   Chọn [HMAC-SHA256](https://developer.sepay.vn/en/sepay-webhooks/xac-thuc), lưu khóa riêng từng chủ trọ
   vào `SEPAY_42_SECRET` (tối thiểu 16 ký tự, nên dùng khóa ngẫu nhiên từ 32 ký tự). Giữ nguyên nội dung HTTP và hai header
   `X-SePay-Signature`, `X-SePay-Timestamp`. Đồng bộ giờ máy chủ vì chỉ chấp nhận sai lệch tối đa 5 phút.
4. Khởi động lại sau khi đổi cấu hình. Khi triển khai, dùng HTTPS và máy chủ ứng dụng production, tắt
   `DEBUG` và `EXPOSE_TEST_ACCOUNTS`, đặt `ALLOWED_HOSTS`, dùng khóa mạnh cho `SECRET_KEY` và
   `JWT_SIGNING_KEY` nhất quán giữa các service. Không công khai máy chủ phát triển, tài khoản mẫu hay tệp .env.

Nút [Gửi thử](https://developer.sepay.vn/vi/sepay-webhooks/tao-webhook) kiểm tra kết nối bằng dữ liệu mẫu.
Với mẫu có chữ ký hợp lệ và ID giao dịch bằng 0, Billing trả HTTP 200, giữ nguyên hóa đơn và không ghi giao dịch.
Kết quả này chưa xác nhận tài khoản nhận tiền. Chỉ mô phỏng giao dịch có ID dương trong môi trường Test riêng.

Chủ trọ chọn hợp đồng, kỳ thu, nhập điện nước và dịch vụ. Mỗi kỳ chỉ có một hóa đơn chưa hủy cho hợp đồng.
Tiền phòng lấy theo điều khoản có hiệu lực đầu tháng hoặc ngày bắt đầu thuê nếu muộn hơn. Đây là giá tháng,
chưa tự chia theo số ngày ở. Người thuê mở **Hóa đơn của tôi → Thanh toán VietQR**. Khi thiếu cấu hình,
Billing từ chối cấp mã. Khi tạo [ảnh QR](https://developer.sepay.vn/vi/tien-ich-khac/tao-qr-code), Billing
gửi ngân hàng, số tài khoản, số tiền và nội dung chuyển khoản tới vietqr.app. Nếu ảnh không tải được,
người thuê có thể nhập thông tin chuyển khoản hiển thị trên màn hình.

Người thuê cần đối chiếu tên người nhận trong ứng dụng ngân hàng và giữ nguyên nội dung chuyển tiền.
Nút **Kiểm tra** chỉ đọc trạng thái. Billing xác nhận chuyển khoản khi chữ ký, ngân hàng, tài khoản,
mã hóa đơn trên QR và số tiền còn nợ đều khớp. Mỗi ID giao dịch SePay chỉ ghi nhận một lần. Nếu đã
chuyển mà hóa đơn chưa cập nhật, **không chuyển lần nữa**. Chủ trọ xem 100 giao dịch gần nhất tại mục
đối soát, đối chiếu với sao kê và nhật ký webhook SePay. Giao dịch thiếu mã, sai số tiền hoặc đến sau khi
đóng hóa đơn cần xử lý thủ công. Hệ thống không tự hoàn tiền.

### Quyết toán và nhắc hạn

- Contract tạm khóa kỳ thu khi quyết toán. Billing cấn trừ cọc vào hóa đơn có hạn sớm nhất trước, bỏ mã QR
  cũ khi số nợ thay đổi. Số dư sau cấn trừ có thể thanh toán bằng mã mới. Phụ phí quyết toán ngoài hóa đơn
  được theo dõi riêng tại Contract. Nếu đã kết thúc hợp đồng nhưng `sync.billing.status` là `FAILED`,
  khôi phục kết nối rồi gọi `POST /api/contracts/{id}/sync/` bằng tài khoản quản lý. Nếu phiên bị ngắt
  trước khi Contract chốt, có thể thử quyết toán lại sau 5 phút. Không xóa khóa hoặc sửa số nợ trực tiếp.
- `run_all_services.py` khởi động tiến trình nhắc hạn cùng Billing. Nếu triển khai riêng, chạy
  `python manage.py billing_reminders --loop --settings=config.service_settings.billing` liên tục.
  Mỗi 5 phút, tiến trình tìm hóa đơn còn nợ đã qua ngày hết hạn theo giờ Việt Nam. Thông báo trong ứng dụng
  gửi cho chủ trọ và tài khoản người thuê đã liên kết. Ứng dụng cập nhật chuông mỗi phút khi đang mở.
- Để gửi thêm email qua SMTP STARTTLS, đặt `BILLING_EMAIL_ENABLED=True`, điền `EMAIL_HOST`, `EMAIL_PORT`
  (thường là 587), `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` rồi khởi động lại.
  Tài khoản và email người thuê được lấy từ hồ sơ Tenant lúc lập hoặc sửa hóa đơn. Thiếu liên kết tài khoản
  hoặc email thì người thuê không nhận được qua kênh tương ứng. Kiểm tra địa chỉ trước khi bật gửi thật.

---

## 🔑 Đăng nhập nhanh trên máy Dev

Trong màn hình **Đăng nhập**, chọn **chutro1 (LANDLORD)** hoặc **khach1 (TENANT)** để vào tài khoản mẫu.
Chỉ bật tính năng này trên máy phát triển riêng. Người có quyền truy cập cục bộ có thể dùng hai tài khoản mẫu.

### Kiểm tra thanh toán với quyền quản trị hoặc chủ trọ

Trên máy Windows cá nhân, đặt thêm `DEV_PAYMENT_LOGIN=True` trong `backend/.env` để bật ba nút có
biểu tượng khóa. Mặc định tính năng này tắt. Ba tài khoản cần có tệp mật khẩu riêng theo hướng dẫn bên dưới.

| Tài khoản | Nút đăng nhập | Phạm vi |
|---|---|---|
| `admin` | admin (ADMIN) | Quản trị hệ thống |
| `qn_demo_chu1` | Tên và ID chủ trọ thứ nhất | Hóa đơn của chủ trọ thứ nhất |
| `qn_demo_chu2` | Tên và ID chủ trọ thứ hai | Hóa đơn của chủ trọ thứ hai |

Mở ứng dụng qua Gateway trên máy chạy Identity. Khi chọn một trong ba nút, kiểm tra tên đăng nhập
trong hộp thoại **Nhà Trọ - Dev** của Windows. Chỉ chọn **Yes** trong 8 giây nếu bạn vừa yêu cầu
đăng nhập tài khoản đó. Chọn **No** hoặc hết giờ sẽ hủy yêu cầu. Mỗi lần đăng nhập đều cần xác nhận.
Nếu không có màn hình Windows tương tác hoặc khi chạy Flutter ở cổng khác, dùng đăng nhập thủ công.

Các nút này đăng nhập vào dữ liệu hiện tại. Trước khi chuyển tiền, kiểm tra ID chủ trọ, tên người thụ hưởng
và số tiền trên ứng dụng ngân hàng. Sau khi kiểm tra xong, tắt `DEV_PAYMENT_LOGIN` và khởi động lại Identity.

### Cấu hình lần đầu hoặc sau khi đổi mật khẩu

1. Đặt `DEBUG=True` và `EXPOSE_TEST_ACCOUNTS=True` trong `backend/.env`. Đăng nhập nhanh mặc định tắt.
2. Mở PowerShell tại thư mục gốc bằng tài khoản Windows chạy Identity. Nhập mật khẩu **hiện tại**
   của từng tài khoản mẫu khi được hỏi. Lệnh dưới đây chỉ cập nhật cấu hình đăng nhập nhanh trên máy.

   ```powershell
   $loginDir = 'backend/local/dev-login'
   New-Item -ItemType Directory -Path $loginDir -Force | Out-Null
   foreach ($name in 'chutro1', 'khach1') {
       Read-Host "Mật khẩu $name" -AsSecureString |
           ConvertFrom-SecureString |
           Set-Content -LiteralPath "$loginDir/.env.dev-login.$name" -Encoding ascii -NoNewline
   }
   ```

   Để cấu hình ba nút có khóa, chạy lại lệnh trên với danh sách `'admin', 'qn_demo_chu1', 'qn_demo_chu2'`
   trong vòng lặp. Windows mã hóa từng tệp bằng DPAPI. Git bỏ qua các tệp này.
   Riêng hai tài khoản mẫu thông thường, có thể cấp riêng cho
   tiến trình Identity các biến `DEV_LOGIN_CHUTRO1_PASSWORD` và `DEV_LOGIN_KHACH1_PASSWORD`.
   Biến môi trường có ưu tiên cao hơn tệp. Không ghi mật khẩu vào mã nguồn, bản build Flutter hay README.
3. Sau khi đổi biến môi trường hoặc nâng cấp ứng dụng, khởi động lại `.\run_all.bat` và tải lại trang.
   Nếu chỉ cập nhật tệp mật khẩu, tải lại trang đăng nhập. Không chạy lại `scripts/seed_data.py` để đồng bộ
   vì lệnh đó có thể đặt lại mật khẩu của cả tài khoản quản trị.

### Kiểm tra khi nút bị ẩn hoặc không đăng nhập được

- Mở ứng dụng qua `localhost` hoặc `127.0.0.1`. Qua Gateway, `GET /api/auth/test-users/` trả tên,
  tên đăng nhập và vai trò của tài khoản mẫu đang hoạt động, đúng quyền và có cấu hình.
  Nếu danh sách trống, Flutter ẩn phần đăng nhập nhanh.
- Khi bấm nút, Flutter gửi riêng `username` qua `POST /api/auth/test-users/`. Identity xác thực bằng
  mật khẩu đã cấu hình và trả phiên JWT như đăng nhập thường. Mật khẩu không gửi về trình duyệt.
- HTTP 401 có thể do chưa xác nhận, mật khẩu đã đổi hoặc tệp được mã hóa bằng tài khoản Windows khác.
  Đăng nhập thủ công để kiểm tra rồi cập nhật cấu hình ở bước 2. HTTP 404 có thể do đang tắt tính năng
  hoặc truy cập từ ngoài máy. Khi triển khai, đặt `DEBUG`, `EXPOSE_TEST_ACCOUNTS` và `DEV_PAYMENT_LOGIN` thành `False`.

---

## 📁 CẤU TRÚC THƯ MỤC

Giữ `backend/.env` tại chỗ. Khi cập nhật máy đã cài bản cũ, dừng Identity và Billing trước khi
di chuyển các tệp `.env.dev-login.*` vào `backend/local/dev-login/` và `.env.sepay.*.json` vào
`backend/local/sepay/`. Giữ nguyên tên tệp và quyền truy cập. Không ghi đè tệp đích đã có.
Hai service ưu tiên đường dẫn mới và vẫn đọc đường dẫn cũ nếu chưa chuyển. Git bỏ qua `backend/local/`.

```
nhatro_management/
├── run_all.py / run_all.bat         # Lối tắt chạy backend/run_all_services.py
├── run_ngrok.bat                    # Mở webhook SePay cho demo cục bộ
├── backend/
│   ├── api_gateway/                 # API GATEWAY :8000 (Django project riêng, không DB)
│   │   ├── config/                  #   settings (SERVICE_REGISTRY, CORS, timeout), urls
│   │   ├── gateway/                 #   proxy, system health, dashboard aggregation, tests
│   │   └── manage.py
│   ├── common/                      # Hạ tầng dùng chung: /health/, phân quyền theo JWT claims
│   ├── config/
│   │   ├── common.py                # Cấu hình chung (JWT, DRF, DB per service, DEBUG/SECRET_KEY)
│   │   ├── service_settings/        # Settings riêng của 5 service (identity/property/tenant/contract/billing)
│   │   ├── settings.py              # TOOLBOX settings: seed/migrate thủ công (không chạy runtime)
│   │   └── db_router.py             # Router 5 DB cho toolbox settings
│   ├── services/
│   │   ├── identity_service/        # SERVICE 1 :8001
│   │   ├── property_service/        # SERVICE 2 :8002 (Property, Room, Status, Maintenance, History)
│   │   ├── tenant_service/          # SERVICE 3 :8003
│   │   ├── contract_service/        # SERVICE 4 :8004
│   │   └── billing_notification_service/ # SERVICE 5 :8005
│   ├── scripts/
│   │   ├── create_db.py             # Khởi tạo database SQL Server
│   │   ├── seed_data.py             # Dữ liệu mẫu cho cả 5 service
│   │   ├── seed_local_demo.py       # Bộ demo cục bộ
│   │   ├── run_ngrok.py
│   │   └── ngrok_sepay.yml
│   ├── local/                       # Chỉ lưu trên máy vận hành
│   │   ├── dev-login/
│   │   └── sepay/
│   ├── testing/
│   │   ├── sprint_2/                # Bằng chứng và báo cáo cục bộ
│   │   └── run_tests.py             # Test từng service độc lập + Gateway
│   ├── .env / .env.example
│   ├── .coveragerc
│   ├── requirements.txt / requirements-dev.txt
│   ├── manage.py
│   └── run_all_services.py          # Chạy Gateway + 5 service
└── frontend/
    ├── lib/
    │   ├── core/                    # Phân quyền, điều hướng, cấu hình, giao diện dùng chung
    │   ├── features/
    │   │   ├── account/             # Quản lý tài khoản, hồ sơ cá nhân, cài đặt
    │   │   ├── tenant_portal/       # Hồ sơ thuê, phòng, hợp đồng và hóa đơn của khách
    │   │   └── ...                  # Các chức năng khác theo từng nghiệp vụ
    │   ├── shared/
    │   │   ├── layouts/             # Bố cục chính
    │   │   ├── models/              # Dữ liệu nghiệp vụ, dashboard, trạng thái dịch vụ
    │   │   ├── providers/           # AuthProvider quản lý phiên đăng nhập
    │   │   └── services/            # ApiClient và AppDataRepository gọi Gateway
    │   └── main.dart                # Khởi động và định tuyến
    ├── test/                        # Kiểm thử Flutter
    └── web/                         # Tệp khởi động và tài nguyên web
```

## 🧭 LỘ TRÌNH / HẠN CHẾ HIỆN TẠI

- Thao tác ghi bảo trì và thêm lịch sử thuê vẫn tuân theo khóa tính năng Sprint. Để mở các thao tác ghi đã
  khóa, đặt `SPRINT_FEATURE_LOCK=False` ở backend và build Flutter với `--dart-define=SPRINT_FEATURE_LOCK=false`.
- Thông tin CCCD/địa chỉ hiện vẫn nằm trên `User` (Identity) và đồng thời có trong `TenantProfile`; sẽ chuyển hẳn sang Tenant Service.
- Contract đồng bộ phòng, người thuê và quyết toán qua HTTP. Cần xem kết quả từng bước trong `sync` và chạy lại nếu có lỗi.
