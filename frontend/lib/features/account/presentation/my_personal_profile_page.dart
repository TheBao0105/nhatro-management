import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/constants/app_colors.dart';
import '../../../core/constants/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../core/utils/formatters.dart';
import '../../../core/widgets/app_button.dart';
import '../../../core/widgets/app_table.dart';
import '../../../core/widgets/page_header.dart';
import '../../../core/widgets/read_only_fields.dart';
import '../../../core/widgets/status_badge.dart';
import '../../../shared/providers/auth_provider.dart';
import 'edit_profile_dialog.dart';

/// Hồ sơ cá nhân: hiển thị thông tin người dùng; nút "Sửa hồ sơ" mở thẳng hộp thoại "Cập nhật hồ sơ cá nhân".
///
/// Dữ liệu lấy từ [AuthProvider.user]. `AuthProvider.updateProfile` gán lại `_user` rồi
/// `notifyListeners()`, nên trang này (dùng `context.watch`) tự cập nhật ngay khi lưu thành công.
class MyPersonalProfilePage extends StatelessWidget {
  const MyPersonalProfilePage({super.key});

  static String _s(Map<String, dynamic> user, String key) {
    final v = user[key];
    return v == null ? '' : '$v'.trim();
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final user = auth.user ?? const <String, dynamic>{};

    final firstName = _s(user, 'first_name');
    final lastName = _s(user, 'last_name');
    final email = _s(user, 'email');
    final phone = _s(user, 'phone_number');
    final address = _s(user, 'address');
    final updatedAt = _s(user, 'updated_at');

    final initial = auth.displayName.isNotEmpty ? auth.displayName[0].toUpperCase() : 'U';
    final hasPersonalInfo = [firstName, lastName, email, phone, address].any((e) => e.isNotEmpty);

    return Column(
      key: const Key('my_personal_profile_page'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        PageHeader(
          title: 'Hồ sơ cá nhân',
          subtitle: 'Thông tin cá nhân của bạn. Bấm "Sửa hồ sơ" để cập nhật.',
          actions: [
            AppButton(
              key: const Key('my_personal_profile_edit'),
              label: 'Sửa hồ sơ',
              icon: Icons.edit_outlined,
              variant: AppButtonVariant.outlined,
              onPressed: () => showEditProfileDialog(context, auth, saveKey: const Key('my_personal_profile_save')),
            ),
          ],
        ),
        AppSurfaceCard(
          key: const Key('my_personal_profile_card'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  CircleAvatar(
                    radius: 28,
                    backgroundColor: AppColors.primaryLight,
                    child: Text(
                      initial,
                      style: AppTypography.titleLg.copyWith(color: AppColors.primary),
                    ),
                  ),
                  const SizedBox(width: AppSpacing.lg),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          spacing: AppSpacing.sm,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            Text(
                              auth.displayName,
                              key: const Key('my_personal_profile_name'),
                              style: AppTypography.sectionTitle,
                            ),
                            RoleBadge(role: auth.roleDisplay),
                          ],
                        ),
                        const SizedBox(height: AppSpacing.xxs),
                        Text('@${_s(user, 'username')}', style: AppTypography.caption),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: AppSpacing.lg),
              const Divider(color: AppColors.border, height: 1),
              const SizedBox(height: AppSpacing.md),
              const Text('Thông tin cá nhân', style: AppTypography.sectionTitle),
              const SizedBox(height: AppSpacing.sm),
              InfoRow('Tên đăng nhập', _s(user, 'username')),
              InfoRow('Họ', lastName),
              InfoRow('Tên', firstName),
              InfoRow('Email', email),
              InfoRow('Số điện thoại', phone),
              InfoRow('Địa chỉ', address),
              if (updatedAt.isNotEmpty) InfoRow('Cập nhật lần cuối', AppFormatters.dateStr(updatedAt)),
              if (!hasPersonalInfo) ...[
                const SizedBox(height: AppSpacing.md),
                Container(
                  key: const Key('my_personal_profile_empty_hint'),
                  width: double.infinity,
                  padding: const EdgeInsets.all(AppSpacing.md),
                  decoration: BoxDecoration(
                    color: AppColors.primaryLight,
                    borderRadius: BorderRadius.circular(AppSpacing.inputRadius),
                    border: Border.all(color: AppColors.primaryBorder),
                  ),
                  child: Row(
                    children: [
                      const Icon(Icons.info_outline_rounded, size: 16, color: AppColors.primary),
                      const SizedBox(width: AppSpacing.sm),
                      Expanded(
                        child: Text(
                          'Bạn chưa cập nhật thông tin cá nhân. Bấm Sửa hồ sơ để bổ sung.',
                          style: AppTypography.caption.copyWith(color: AppColors.primary),
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ],
          ),
        ),
      ],
    );
  }
}