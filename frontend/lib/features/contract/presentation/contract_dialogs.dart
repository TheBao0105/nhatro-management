import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../../core/constants/app_colors.dart';
import '../../../core/theme/app_typography.dart';
import '../../../core/utils/formatters.dart';
import '../../../core/widgets/app_button.dart';
import '../../../core/widgets/app_select.dart';
import '../../../core/widgets/app_text_field.dart';
import '../../../core/widgets/state_views.dart';
import '../../../shared/models/app_models.dart';
import '../../../shared/services/api_client.dart';
import '../../../shared/services/app_data_repository.dart';

/// Dòng "nhãn — giá trị" dùng trong các hộp thoại tiền cọc / quyết toán.
class _KV extends StatelessWidget {
  final String label;
  final String value;
  final bool bold;
  final Color? color;
  const _KV(this.label, this.value, {this.bold = false, this.color});

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(
          children: [
            Expanded(child: Text(label, style: AppTypography.body)),
            Text(
              value,
              style: (bold ? AppTypography.bodyBold : AppTypography.bodySemiBold).copyWith(color: color),
            ),
          ],
        ),
      );
}

/// Ô chọn có nhãn nằm PHÍA TRÊN (giống AppTextField) để đặt cạnh ô nhập mà không bị lệch hàng.
class LabeledSelect<T> extends StatelessWidget {
  final String label;
  final T value;
  final List<AppSelectOption<T>> options;
  final ValueChanged<T?> onChanged;
  const LabeledSelect({
    super.key,
    required this.label,
    required this.value,
    required this.options,
    required this.onChanged,
  });

  @override
  Widget build(BuildContext context) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            label,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: AppTypography.captionMedium.copyWith(
              color: AppColors.textPrimary,
              fontWeight: FontWeight.w600,
            ),
          ),
          const SizedBox(height: 6),
          AppSelect<T>(width: null, value: value, options: options, onChanged: onChanged),
        ],
      );
}

String depositStatusLabel(String status) => switch (status) {
      'UNPAID' => 'Chưa thu',
      'PARTIAL' => 'Thu một phần',
      'HELD' => 'Đang giữ',
      'SETTLED' => 'Đã tất toán',
      _ => 'Không có cọc',
    };

/// Ghi lại một khoản thu cọc. `operationId` sinh MỘT lần cho mỗi lần mở hộp thoại: bấm lại do lỗi
/// mạng sẽ không tạo khoản thu thứ hai (backend chống trùng theo operation_id).
Future<void> showDepositDialog(BuildContext context, ContractItem item) {
  final repo = context.read<AppDataRepository>();
  final amountCtrl = TextEditingController();
  final noteCtrl = TextEditingController();
  final operationId = 'dep-${item.id}-${DateTime.now().microsecondsSinceEpoch}';
  String method = 'CASH';
  bool saving = false;
  int reload = 0;

  return showDialog(
    context: context,
    builder: (ctx) => StatefulBuilder(
      builder: (ctx, setState) => AlertDialog(
        title: Text('Tiền đặt cọc: ${item.code}', style: AppTypography.sectionTitle),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                FutureBuilder<DepositLedger>(
                  key: ValueKey(reload),
                  future: repo.fetchContractDeposits(item.id),
                  builder: (_, snap) {
                    if (snap.connectionState != ConnectionState.done) {
                      return const Padding(
                        padding: EdgeInsets.all(16),
                        child: Center(child: CircularProgressIndicator()),
                      );
                    }
                    if (snap.hasError) {
                      return Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            snap.error is ApiException
                                ? (snap.error as ApiException).message
                                : 'Không tải được sổ tiền cọc.',
                            style: AppTypography.body.copyWith(color: AppColors.error),
                          ),
                          const SizedBox(height: 8),
                          AppButton(
                            label: 'Thử lại',
                            compact: true,
                            variant: AppButtonVariant.outlined,
                            onPressed: () => setState(() => reload++),
                          ),
                        ],
                      );
                    }
                    final l = snap.data!;
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        _KV('Tiền cọc theo hợp đồng', AppFormatters.currency(l.agreed)),
                        _KV('Đã thu', AppFormatters.currency(l.received)),
                        _KV('Đã khấu trừ', AppFormatters.currency(l.offset)),
                        _KV('Đã hoàn', AppFormatters.currency(l.refunded)),
                        _KV('Đang giữ', AppFormatters.currency(l.balance), bold: true),
                        _KV('Trạng thái', depositStatusLabel(l.status)),
                        if (l.remainingToCollect > 0)
                          _KV('Còn phải thu', AppFormatters.currency(l.remainingToCollect),
                              color: AppColors.warningText),
                        const Divider(height: 20),
                        Text('Sổ giao dịch', style: AppTypography.bodyBold),
                        const SizedBox(height: 4),
                        if (l.entries.isEmpty)
                          Text('Chưa có giao dịch tiền cọc.', style: AppTypography.caption)
                        else
                          ConstrainedBox(
                            constraints: const BoxConstraints(maxHeight: 160),
                            child: ListView.separated(
                              shrinkWrap: true,
                              itemCount: l.entries.length,
                              separatorBuilder: (_, _) => const Divider(height: 1),
                              itemBuilder: (_, i) {
                                final e = l.entries[i];
                                final sign = e.entryType == 'RECEIPT' ? '+' : '−';
                                return ListTile(
                                  dense: true,
                                  contentPadding: EdgeInsets.zero,
                                  title: Text(e.entryTypeDisplay, style: AppTypography.bodyMedium),
                                  subtitle: Text(
                                    '${e.entryDate}${e.note.isNotEmpty ? ' · ${e.note}' : ''}',
                                    style: AppTypography.caption,
                                  ),
                                  trailing: Text(
                                    '$sign ${AppFormatters.currency(e.amount)}',
                                    style: AppTypography.bodySemiBold,
                                  ),
                                );
                              },
                            ),
                          ),
                      ],
                    );
                  },
                ),
                if (item.status == 'ACTIVE' || item.status == 'EXTENDED' || item.status == 'DRAFT') ...[
                  const Divider(height: 24),
                  Text('Ghi nhận thu cọc', style: AppTypography.bodyBold),
                  const SizedBox(height: 8),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(
                        child: AppTextField(label: 'Số tiền (VNĐ)', controller: amountCtrl, isNumber: true),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: LabeledSelect<String>(
                          label: 'Hình thức',
                          value: method,
                          options: const [
                            AppSelectOption(value: 'CASH', label: 'Tiền mặt'),
                            AppSelectOption(value: 'BANK_TRANSFER', label: 'Chuyển khoản'),
                          ],
                          onChanged: (v) => setState(() => method = v ?? 'CASH'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  AppTextField(label: 'Ghi chú', controller: noteCtrl),
                ],
              ],
            ),
          ),
        ),
        actions: [
          AppButton(
            label: 'Đóng',
            variant: AppButtonVariant.outlined,
            onPressed: () => Navigator.pop(ctx),
          ),
          if (item.status == 'ACTIVE' || item.status == 'EXTENDED' || item.status == 'DRAFT')
            AppButton(
              label: 'Ghi nhận thu cọc',
              isLoading: saving,
              onPressed: () async {
                final amount = double.tryParse(amountCtrl.text.trim()) ?? 0;
                if (amount <= 0) {
                  showErrorToast(ctx, 'Nhập số tiền thu lớn hơn 0.');
                  return;
                }
                setState(() => saving = true);
                final err = await repo.receiveDeposit(
                  item.id,
                  amount: amount,
                  operationId: operationId,
                  method: method,
                  note: noteCtrl.text.trim(),
                );
                if (!ctx.mounted) return;
                setState(() => saving = false);
                if (err != null) {
                  showErrorToast(ctx, err);
                  return;
                }
                showSuccessToast(ctx, 'Đã ghi nhận thu cọc ${AppFormatters.currency(amount)}');
                Navigator.pop(ctx);
              },
            ),
        ],
      ),
    ),
  );
}

/// Quyết toán hợp đồng đang ở trạng thái TERMINATING: xem trước (cọc / công nợ / khấu trừ / hoàn),
/// khai báo khoản phải trừ thêm, hoặc kết thúc kèm công nợ tồn (bắt buộc ghi lý do).
/// Trả về true khi hợp đồng đã được quyết toán xong.
Future<bool> showSettleDialog(BuildContext context, ContractItem item) async {
  final repo = context.read<AppDataRepository>();
  final chargesCtrl = TextEditingController(text: '0');
  final chargesNoteCtrl = TextEditingController();
  final reasonCtrl = TextEditingController();
  bool endWithDebt = false;
  bool saving = false;
  bool settled = false;
  int reload = 0;
  Future<SettlementPreview> future = repo.fetchSettlementPreview(item.id);

  double charges() => double.tryParse(chargesCtrl.text.trim()) ?? 0;

  await showDialog(
    context: context,
    barrierDismissible: false,
    builder: (ctx) => StatefulBuilder(
      builder: (ctx, setState) => AlertDialog(
        title: Text('Quyết toán hợp đồng: ${item.code}', style: AppTypography.sectionTitle),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Expanded(
                      child: AppTextField(
                        label: 'Khoản phải trừ thêm (hư hỏng, phí khác)',
                        controller: chargesCtrl,
                        isNumber: true,
                      ),
                    ),
                    const SizedBox(width: 8),
                    AppButton(
                      label: 'Tính lại',
                      variant: AppButtonVariant.outlined,
                      onPressed: () => setState(() {
                        reload++;
                        future = repo.fetchSettlementPreview(item.id, additionalCharges: charges());
                      }),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                AppTextField(label: 'Ghi chú khoản phải trừ (bắt buộc nếu > 0)', controller: chargesNoteCtrl),
                const Divider(height: 24),
                FutureBuilder<SettlementPreview>(
                  key: ValueKey(reload),
                  future: future,
                  builder: (_, snap) {
                    if (snap.connectionState != ConnectionState.done) {
                      return const Padding(
                        padding: EdgeInsets.all(16),
                        child: Center(child: CircularProgressIndicator()),
                      );
                    }
                    if (snap.hasError) {
                      return Text(
                        snap.error is ApiException
                            ? (snap.error as ApiException).message
                            : 'Không tải được bản xem trước quyết toán.',
                        style: AppTypography.body.copyWith(color: AppColors.error),
                      );
                    }
                    final p = snap.data!;
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        _KV('Tiền cọc đang giữ', AppFormatters.currency(p.depositBalance)),
                        _KV('Công nợ hóa đơn (Billing)', AppFormatters.currency(p.billingDebt)),
                        _KV('Khoản phải trừ thêm', AppFormatters.currency(p.additionalCharges)),
                        _KV('Tổng phải trừ', AppFormatters.currency(p.totalCharges), bold: true),
                        const Divider(height: 16),
                        _KV('Khấu trừ vào cọc', AppFormatters.currency(p.offset)),
                        _KV('Hoàn lại cho khách', AppFormatters.currency(p.refund), bold: true),
                        _KV('Khách còn phải trả', AppFormatters.currency(p.extraDue),
                            bold: true, color: p.hasDebt ? AppColors.error : null),
                        if (p.hasDebt) ...[
                          const SizedBox(height: 8),
                          Text(
                            'Cọc không đủ bù công nợ. Cần thu thêm rồi quyết toán lại, '
                            'hoặc chọn kết thúc kèm công nợ tồn bên dưới.',
                            style: AppTypography.caption.copyWith(color: AppColors.warningText),
                          ),
                          CheckboxListTile(
                            contentPadding: EdgeInsets.zero,
                            controlAffinity: ListTileControlAffinity.leading,
                            title: Text('Kết thúc với công nợ tồn', style: AppTypography.bodyMedium),
                            value: endWithDebt,
                            onChanged: (v) => setState(() => endWithDebt = v ?? false),
                          ),
                          if (endWithDebt)
                            AppTextField(label: 'Lý do (bắt buộc)', controller: reasonCtrl),
                        ],
                      ],
                    );
                  },
                ),
              ],
            ),
          ),
        ),
        actions: [
          AppButton(
            label: 'Để sau',
            variant: AppButtonVariant.outlined,
            onPressed: saving ? null : () => Navigator.pop(ctx),
          ),
          AppButton(
            label: 'Xác nhận quyết toán',
            isLoading: saving,
            onPressed: () async {
              if (charges() > 0 && chargesNoteCtrl.text.trim().isEmpty) {
                showErrorToast(ctx, 'Cần ghi chú cho khoản phải trừ thêm.');
                return;
              }
              if (endWithDebt && reasonCtrl.text.trim().isEmpty) {
                showErrorToast(ctx, 'Kết thúc với công nợ tồn bắt buộc ghi lý do.');
                return;
              }
              setState(() => saving = true);
              final res = await repo.settleContract(
                item.id,
                additionalCharges: charges(),
                additionalChargesNote: chargesNoteCtrl.text.trim(),
                endWithDebt: endWithDebt,
                debtReason: reasonCtrl.text.trim(),
              );
              if (!ctx.mounted) return;
              setState(() => saving = false);
              if (!res.ok) {
                // 409 WAITING: còn công nợ chưa bù được -> giữ hộp thoại để chủ trọ chọn bước tiếp theo.
                showErrorToast(ctx, res.error!);
                setState(() {
                  reload++;
                  future = repo.fetchSettlementPreview(item.id, additionalCharges: charges());
                });
                return;
              }
              settled = true;
              Navigator.pop(ctx);
            },
          ),
        ],
      ),
    ),
  );
  // Không dispose controller ở đây: hộp thoại còn đang chạy hiệu ứng đóng và vẫn dựng các ô nhập
  // bằng chính các controller này (dispose sớm gây lỗi assertion của framework). GC sẽ thu dọn.
  return settled;
}
