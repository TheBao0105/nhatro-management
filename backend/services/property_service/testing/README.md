# Kiểm thử Property Service

Bộ test kiểm tra nghiệp vụ nhà trọ, phòng và bảo trì, gồm phân quyền JWT, tìm kiếm, lọc và sắp xếp. Kết quả gần nhất được lưu trong [báo cáo HTML](evidence/TEST_EXECUTION_REPORT.html).

## Cách chạy

Cài `backend/requirements-dev.txt` vào môi trường Python. Chạy từ thư mục gốc với PowerShell.

```powershell
.\backend\venv\Scripts\python.exe .\backend\services\property_service\testing\run_tests.py
```

Runner chạy bộ Django của Property bằng SQLite thử nghiệm, đo độ bao phủ theo `backend/.coveragerc` rồi tạo báo cáo. Dùng `--output-dir <thư-mục>` nếu muốn ghi kết quả ra một thư mục khác.

Nếu chỉ cần chạy một nhóm, truyền một trong các cờ `--unit-only`, `--api-only` hoặc `--sprint1-only` cho collector. Lệnh dưới đây chạy riêng nhóm unit.

```powershell
$env:DB_ENGINE = 'sqlite'
.\backend\venv\Scripts\python.exe .\backend\services\property_service\testing\tools\collect_results.py --unit-only
```

## Mã test và báo cáo

| Mục | Nội dung |
|---|---|
| `unit_tests/` | Kiểm tra model, serializer, phân quyền và logic gọi trực tiếp. Các test cần ORM dùng database SQLite thử nghiệm. |
| `api_tests/` | Kiểm tra request HTTP bằng DRF `APIClient`, gồm xác thực, phân quyền, dữ liệu trả về và trạng thái trong database. |
| `run_tests.py` | Chạy một lần toàn bộ test, xuất log và báo cáo coverage dạng văn bản và HTML. |
| `tools/collect_results.py` | Thu thập kết quả thực thi cho từng test và xuất báo cáo HTML, JUnit XML, JSON và Markdown. |
| `evidence/TEST_EXECUTION_REPORT.html` | Báo cáo HTML được lưu trong repo. Kết quả Flutter được kiểm tra riêng với `flutter test`. |
| `evidence/junit-report.xml`, `evidence/coverage/`, `evidence/coverage_full_service2.txt`, `evidence/test-execution.log` | Đầu ra phụ do runner tạo khi chạy. |
| `reports/results.json`, `reports/UNIT_TEST_CASES.md` | Dữ liệu máy đọc và danh mục test do collector tạo khi chạy. |

Các đầu ra phụ được Git bỏ qua. Các tài liệu viết tay trong [reports/](reports/) lưu lịch sử kiểm thử và xử lý lỗi, nên số liệu trong đó phản ánh từng đợt chạy trước đây.

Khi bổ sung test, đặt test gọi trực tiếp trong `unit_tests/` và test qua API trong `api_tests/`. Ghi mã test hoặc mốc Sprint trong docstring theo cách các test cùng nhóm đang dùng. Nếu một test thuộc Sprint sau, thêm nhãn `[Ngoài Sprint 1]` để collector nhận diện.
