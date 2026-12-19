/// Các thao tác hiển thị trên giao diện. Backend luôn kiểm tra quyền riêng.
/// Khi thay đổi khóa bảo trì trên server, build lại với cùng giá trị
/// bằng --dart-define=SPRINT_FEATURE_LOCK=false hoặc true.
class SprintFeatures {
  SprintFeatures._();

  static const bool locked = bool.fromEnvironment('SPRINT_FEATURE_LOCK', defaultValue: true);

  /// Hợp đồng: tạo / sửa / xóa / kích hoạt / gia hạn / chấm dứt. Đã mở (backend Contract Service không còn khóa).
  static const bool contractWrite = true;

  /// Hóa đơn: tạo / sửa / lấy mã chuyển khoản / hủy.
  static const bool invoiceWrite = true;

  /// Thông báo: tạo mới (đánh dấu đã đọc vẫn mở).
  static const bool notificationCreate = true;

  /// Bảo trì: mọi API ghi (trang Bảo trì cũng đang ẩn khỏi menu).
  static const bool maintenanceWrite = !locked;
}
