/// Validator dùng chung cho form (trả về thông báo lỗi, hoặc null nếu hợp lệ).
class AppValidators {
  AppValidators._();

  static final _idCardPattern = RegExp(r'^[0-9]{12}$');
  static final _phonePattern = RegExp(r'^[0-9]{9}$');

  /// CCCD/CMND: bắt buộc,  12 chữ số (không chữ, không ký tự đặc biệt).
  static String? idCard(String? value) {
    final v = value?.trim() ?? '';
    if (v.isEmpty) return 'Vui lòng nhập CCCD/CMND';
    if (!_idCardPattern.hasMatch(v)) return 'Sai hoặc không đạt yêu cầu của CCCD/CMND';
    return null;
  }

  /// Số điện thoại: bắt buộc,  9 chữ số (không mã vùng, không chữ/ký tự đặc biệt).
  static String? phone(String? value) {
    final v = value?.trim() ?? '';
    if (v.isEmpty) return 'Vui lòng nhập số điện thoại';
    if (!_phonePattern.hasMatch(v)) return 'Sai hoặc không đạt yêu cầu của số điện thoại';
    return null;
  }
}