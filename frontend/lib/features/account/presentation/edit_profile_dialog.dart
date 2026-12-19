import 'package:flutter/material.dart';

import '../../../core/theme/app_typography.dart';
import '../../../core/widgets/app_button.dart';
import '../../../core/widgets/app_text_field.dart';
import '../../../core/widgets/state_views.dart';
import '../../../shared/providers/auth_provider.dart';

Future<void> showEditProfileDialog(BuildContext context, AuthProvider auth, {Key? saveKey}) async {
  final saved = await showDialog<bool>(
    context: context,
    builder: (_) => _EditProfileDialog(auth: auth, saveKey: saveKey),
  );
  if (saved == true && context.mounted) {
    showSuccessToast(context, 'Đã cập nhật thông tin tài khoản.');
  }
}

class _EditProfileDialog extends StatefulWidget {
  final AuthProvider auth;
  final Key? saveKey;

  const _EditProfileDialog({required this.auth, this.saveKey});

  @override
  State<_EditProfileDialog> createState() => _EditProfileDialogState();
}

class _EditProfileDialogState extends State<_EditProfileDialog> {
  final _formKey = GlobalKey<FormState>();
  late final _fields = {
    for (final name in ['first_name', 'last_name', 'email', 'phone_number', 'address'])
      name: TextEditingController(text: widget.auth.user?[name]?.toString().trim() ?? ''),
  };

  @override
  void dispose() {
    for (final controller in _fields.values) {
      controller.dispose();
    }
    super.dispose();
  }

  Future<void> _save() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;
    final error = await widget.auth.updateProfile({
      for (final entry in _fields.entries) entry.key: entry.value.text.trim(),
    });
    if (!mounted) return;
    if (error != null) {
      showErrorToast(context, error);
      return;
    }
    Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Cập nhật hồ sơ cá nhân', style: AppTypography.sectionTitle),
      content: SizedBox(
        width: 480,
        child: Form(
          key: _formKey,
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    Expanded(child: AppTextField(label: 'Họ', controller: _fields['last_name']!)),
                    const SizedBox(width: 12),
                    Expanded(child: AppTextField(label: 'Tên', controller: _fields['first_name']!)),
                  ],
                ),
                const SizedBox(height: 12),
                AppTextField(label: 'Email', controller: _fields['email']!),
                const SizedBox(height: 12),
                AppTextField(label: 'Số điện thoại', controller: _fields['phone_number']!),
                const SizedBox(height: 12),
                AppTextField(label: 'Địa chỉ', controller: _fields['address']!),
              ],
            ),
          ),
        ),
      ),
      actions: [
        AppButton(
          label: 'Hủy',
          variant: AppButtonVariant.outlined,
          onPressed: () => Navigator.pop(context),
        ),
        AppButton(key: widget.saveKey, label: 'Lưu hồ sơ', onPressed: _save),
      ],
    );
  }
}
