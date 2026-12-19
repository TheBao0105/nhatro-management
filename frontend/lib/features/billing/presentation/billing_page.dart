import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/config/sprint_features.dart';
import '../../../core/constants/app_colors.dart';
import 'payment_dialog.dart';
import '../../../core/constants/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../core/utils/formatters.dart';
import '../../../core/widgets/app_button.dart';
import '../../../core/widgets/app_search_bar.dart';
import '../../../core/widgets/app_select.dart';
import '../../../core/widgets/app_table.dart';
import '../../../core/widgets/app_text_field.dart';
import '../../../core/widgets/confirm_dialog.dart';
import '../../../core/widgets/page_header.dart';
import '../../../core/widgets/pagination_widget.dart';
import '../../../core/widgets/state_views.dart';
import '../../../core/widgets/status_badge.dart';
import '../../../shared/models/app_models.dart';
import '../../../shared/services/app_data_repository.dart';

class BillingPage extends StatefulWidget {
  const BillingPage({super.key});

  @override
  State<BillingPage> createState() => _BillingPageState();
}

class _BillingPageState extends State<BillingPage> {
  final _searchCtrl = TextEditingController();
  String _monthFilter = 'ALL';
  String _statusFilter = 'ALL';
  int _page = 1;
  static const int _pageSize = 6;

  @override
  void dispose() {
    _searchCtrl.dispose();
    super.dispose();
  }

  void _openInvoiceForm([InvoiceItem? existing]) {
    final repo = context.read<AppDataRepository>();
    final formKey = GlobalKey<FormState>();
    final now = DateTime.now();
    final contracts = repo.contracts.where((c) => c.isRunning || c.status == 'TERMINATING').toList();
    if (contracts.isEmpty) {
      showErrorToast(context, 'Cần hợp đồng đang thuê hoặc chờ quyết toán để lập hóa đơn.');
      return;
    }
    ContractItem? selected = contracts.where((c) => c.id == existing?.contractId).firstOrNull;
    final monthCtrl = TextEditingController(text: '${existing?.month ?? now.month}');
    final yearCtrl = TextEditingController(text: '${existing?.year ?? now.year}');
    final roomFeeCtrl = TextEditingController(text: '${existing?.roomFee ?? 0}');
    final elecOldCtrl = TextEditingController(text: '${existing?.electricityOld ?? 0}');
    final elecNewCtrl = TextEditingController(text: '${existing?.electricityNew ?? 0}');
    final elecPriceCtrl = TextEditingController(text: '${existing?.electricityUnitPrice ?? 0}');
    final waterOldCtrl = TextEditingController(text: '${existing?.waterOld ?? 0}');
    final waterNewCtrl = TextEditingController(text: '${existing?.waterNew ?? 0}');
    final waterPriceCtrl = TextEditingController(text: '${existing?.waterUnitPrice ?? 0}');
    final otherFeeCtrl = TextEditingController(text: '${existing?.otherServiceCost ?? 0}');
    final dueCtrl = TextEditingController(text: existing?.dueDate ?? '');
    bool saving = false;

    void updatePeriod() {
      final c = selected;
      final month = int.tryParse(monthCtrl.text);
      final year = int.tryParse(yearCtrl.text);
      if (c == null || month == null || year == null || year < 1 || year > 9999 || month < 1 || month > 12) {
        return;
      }
      final first = DateTime(year, month).toIso8601String().split('T').first;
      final day = first.compareTo(c.startDate) < 0 ? c.startDate : first;
      final term = c.terms
          .where(
            (t) =>
                t.effectiveFrom.compareTo(day) <= 0 &&
                (t.effectiveTo.isEmpty || t.effectiveTo.compareTo(day) >= 0),
          )
          .firstOrNull;
      roomFeeCtrl.text = '${term?.monthlyRent ?? c.rentPrice}';
      dueCtrl.text = DateTime(year, month, c.billingDayOfMonth).toIso8601String().split('T').first;
    }

    if (existing == null) {
      monthCtrl.addListener(updatePeriod);
      yearCtrl.addListener(updatePeriod);
    }

    double calcTotal() {
      final rf = double.tryParse(roomFeeCtrl.text.trim()) ?? 0;
      final eOld = int.tryParse(elecOldCtrl.text.trim()) ?? 0;
      final eNew = int.tryParse(elecNewCtrl.text.trim()) ?? 0;
      final eP = double.tryParse(elecPriceCtrl.text.trim()) ?? 0;
      final wOld = int.tryParse(waterOldCtrl.text.trim()) ?? 0;
      final wNew = int.tryParse(waterNewCtrl.text.trim()) ?? 0;
      final wP = double.tryParse(waterPriceCtrl.text.trim()) ?? 0;
      final other = double.tryParse(otherFeeCtrl.text.trim()) ?? 0;
      final eCost = (eNew > eOld ? (eNew - eOld) : 0) * eP;
      final wCost = (wNew > wOld ? (wNew - wOld) : 0) * wP;
      return rf + eCost + wCost + other;
    }

    showDialog(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => AlertDialog(
          title: Text(
            existing == null ? 'Lập hóa đơn mới' : 'Cập nhật hóa đơn',
            style: AppTypography.sectionTitle,
          ),
          content: SizedBox(
            width: 600,
            child: Form(
              key: formKey,
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (existing == null) ...[
                      AppSelect<int?>(
                        label: 'Hợp đồng · phòng · người thuê',
                        width: null,
                        value: selected?.id,
                        options: [
                          const AppSelectOption<int?>(value: null, label: 'Chọn hợp đồng'),
                          for (final c in contracts)
                            AppSelectOption<int?>(
                              value: c.id,
                              label: '${c.code} · ${c.roomName} · ${c.tenantName}',
                            ),
                        ],
                        onChanged: (id) => setModalState(() {
                          selected = contracts.where((c) => c.id == id).firstOrNull;
                          updatePeriod();
                        }),
                      ),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: AppTextField(
                              label: 'Tháng (1–12)',
                              controller: monthCtrl,
                              requiredField: true,
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: AppTextField(label: 'Năm', controller: yearCtrl, requiredField: true),
                          ),
                        ],
                      ),
                    ] else
                      Text(
                        '${existing.code} · ${existing.roomName} · ${existing.tenantName} · ${existing.billingMonth}',
                      ),
                    const SizedBox(height: 12),
                    ValueListenableBuilder<TextEditingValue>(
                      valueListenable: roomFeeCtrl,
                      builder: (_, value, child) =>
                          Text('Giá thuê đầu kỳ: ${AppFormatters.currency(double.tryParse(value.text))}'),
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Expanded(
                          child: AppTextField(
                            label: 'Phí dịch vụ khác (VNĐ)',
                            controller: otherFeeCtrl,
                            isNumber: true,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: AppTextField(
                            label: 'Hạn thanh toán (YYYY-MM-DD)',
                            controller: dueCtrl,
                            requiredField: true,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Expanded(
                          child: AppTextField(
                            label: 'Điện số cũ (kWh)',
                            controller: elecOldCtrl,
                            isNumber: true,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: AppTextField(
                            label: 'Điện số mới (kWh)',
                            controller: elecNewCtrl,
                            isNumber: true,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: AppTextField(
                            label: 'Đơn giá điện',
                            controller: elecPriceCtrl,
                            isNumber: true,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Expanded(
                          child: AppTextField(
                            label: 'Nước số cũ (m³)',
                            controller: waterOldCtrl,
                            isNumber: true,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: AppTextField(
                            label: 'Nước số mới (m³)',
                            controller: waterNewCtrl,
                            isNumber: true,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: AppTextField(
                            label: 'Đơn giá nước',
                            controller: waterPriceCtrl,
                            isNumber: true,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 14),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: AppColors.primaryLight,
                        borderRadius: BorderRadius.circular(AppSpacing.badgeRadius),
                        border: Border.all(color: AppColors.primaryBorder),
                      ),
                      child: Wrap(
                        alignment: WrapAlignment.spaceBetween,
                        children: [
                          TextButton.icon(
                            onPressed: () => setModalState(() {}),
                            icon: const Icon(Icons.calculate_outlined, size: 16),
                            label: const Text('Tính lại tạm tính'),
                          ),
                          Text(
                            'Tổng dự kiến: ${AppFormatters.currency(calcTotal())}',
                            style: AppTypography.titleMd.copyWith(color: AppColors.primary),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          actions: [
            AppButton(label: 'Hủy', variant: AppButtonVariant.outlined, onPressed: () => Navigator.pop(ctx)),
            AppButton(
              label: existing == null ? 'Lập hóa đơn' : 'Lưu thay đổi',
              onPressed: () async {
                if (saving || !formKey.currentState!.validate()) return;
                final contract = selected;
                final month = int.tryParse(monthCtrl.text.trim());
                final year = int.tryParse(yearCtrl.text.trim());
                final due = DateTime.tryParse(dueCtrl.text.trim());
                if (contract == null ||
                    month == null ||
                    month < 1 ||
                    month > 12 ||
                    year == null ||
                    year < 1 ||
                    year > 9999 ||
                    due == null ||
                    due.toIso8601String().split('T').first != dueCtrl.text.trim()) {
                  showErrorToast(ctx, 'Kiểm tra hợp đồng, tháng, năm và hạn thanh toán YYYY-MM-DD.');
                  return;
                }
                for (final ctrl in [elecOldCtrl, elecNewCtrl, waterOldCtrl, waterNewCtrl]) {
                  if ((int.tryParse(ctrl.text.trim()) ?? -1) < 0) {
                    showErrorToast(ctx, 'Chỉ số điện nước cần là số nguyên không âm.');
                    return;
                  }
                }
                final eOld = int.tryParse(elecOldCtrl.text.trim()) ?? 0;
                final eNew = int.tryParse(elecNewCtrl.text.trim()) ?? 0;
                final wOld = int.tryParse(waterOldCtrl.text.trim()) ?? 0;
                final wNew = int.tryParse(waterNewCtrl.text.trim()) ?? 0;
                if (eNew < eOld || wNew < wOld) {
                  showErrorToast(context, 'Chỉ số điện/nước mới không được nhỏ hơn chỉ số cũ.');
                  return;
                }

                final rf = double.tryParse(roomFeeCtrl.text.trim()) ?? 0;
                final ePrice = double.tryParse(elecPriceCtrl.text.trim()) ?? 0;
                final wPrice = double.tryParse(waterPriceCtrl.text.trim()) ?? 0;
                final other = double.tryParse(otherFeeCtrl.text.trim()) ?? 0;
                final eCost = (eNew - eOld) * ePrice;
                final wCost = (wNew - wOld) * wPrice;
                final total = rf + eCost + wCost + other;

                final item = InvoiceItem(
                  id: existing?.id ?? DateTime.now().millisecondsSinceEpoch,
                  roomId: contract.roomId,
                  tenantId: contract.tenantId,
                  contractId: contract.id,
                  code: existing?.code ?? '',
                  tenantName: contract.tenantName,
                  roomName: contract.roomName,
                  propertyName: contract.propertyName,
                  month: month,
                  year: year,
                  billingMonth: '$month/$year',
                  roomFee: rf,
                  electricityOld: eOld,
                  electricityNew: eNew,
                  electricityUnitPrice: ePrice,
                  electricityCost: eCost,
                  waterOld: wOld,
                  waterNew: wNew,
                  waterUnitPrice: wPrice,
                  waterCost: wCost,
                  otherServiceCost: other,
                  totalAmount: total,
                  dueDate: dueCtrl.text.trim(),
                  status: existing?.status ?? 'UNPAID',
                );

                saving = true;
                final err = existing == null ? await repo.addInvoice(item) : await repo.updateInvoice(item);
                saving = false;
                if (!ctx.mounted || !mounted) return;
                if (err != null) {
                  showErrorToast(context, err);
                  return;
                }
                Navigator.pop(ctx);
                showSuccessToast(context, existing == null ? 'Đã lập hóa đơn' : 'Đã cập nhật hóa đơn');
              },
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _showTransfers(AppDataRepository repo) async {
    final future = repo.bankTransfers();
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('100 giao dịch SePay gần nhất'),
        content: SizedBox(
          width: 520,
          child: FutureBuilder<List<Map<String, dynamic>>>(
            future: future,
            builder: (_, snapshot) {
              if (snapshot.hasError) return const Text('Không tải được giao dịch. Hãy kiểm tra kết nối.');
              if (!snapshot.hasData) return const Center(child: CircularProgressIndicator());
              final rows = snapshot.data!;
              if (rows.isEmpty) return const Text('Chưa có chuyển khoản nào.');
              return ListView.builder(
                shrinkWrap: true,
                itemCount: rows.length,
                itemBuilder: (_, index) {
                  final r = rows[index];
                  final invoice = repo.invoices.where((i) => i.id == r['invoice_id']).firstOrNull;
                  final reason = switch (r['outcome']) {
                    'CONFIRMED' => 'Đã ghi nhận',
                    'CLOSED' => 'Hóa đơn đã đóng',
                    'AMOUNT_MISMATCH' => 'Sai số tiền',
                    _ => 'Không khớp mã',
                  };
                  return ListTile(
                    leading: Icon(
                      r['outcome'] == 'CONFIRMED' ? Icons.check_circle_outline : Icons.warning_amber,
                    ),
                    title: Text(
                      '${invoice?.code ?? 'Chưa khớp'} · ${AppFormatters.currency(num.tryParse('${r['amount']}'))}',
                    ),
                    subtitle: SelectableText('$reason · GD #${r['event_id']} · ${r['reference']}'),
                  );
                },
              );
            },
          ),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Đóng'))],
      ),
    );
  }

  Future<void> _cancelInvoice(InvoiceItem item) async {
    final confirmed = await ConfirmDialog.show(
      context,
      title: 'Hủy hóa đơn',
      message: 'Bạn có chắc chắn muốn hủy hóa đơn "${item.code}"?',
    );
    if (!confirmed || !mounted) return;
    final err = await context.read<AppDataRepository>().cancelInvoice(item.id);
    if (!mounted) return;
    if (err != null) {
      showErrorToast(context, err);
      return;
    }
    showSuccessToast(context, 'Đã hủy hóa đơn ${item.code}');
  }

  @override
  Widget build(BuildContext context) {
    final repo = context.watch<AppDataRepository>();
    final query = _searchCtrl.text.trim().toLowerCase();

    final filtered = repo.invoices.where((i) {
      final matchesMonth = _monthFilter == 'ALL' || i.billingMonth == _monthFilter;
      final matchesStatus = _statusFilter == 'ALL' || i.status == _statusFilter;
      final matchesQuery =
          query.isEmpty ||
          i.code.toLowerCase().contains(query) ||
          i.tenantName.toLowerCase().contains(query) ||
          i.roomName.toLowerCase().contains(query);
      return matchesMonth && matchesStatus && matchesQuery;
    }).toList();

    // Sau khi xóa / lọc, số trang có thể giảm: không để trang hiện tại vượt quá trang cuối.
    final pageCount = filtered.isEmpty ? 1 : (filtered.length + _pageSize - 1) ~/ _pageSize;
    final page = _page.clamp(1, pageCount);
    final start = ((page - 1) * _pageSize).clamp(0, filtered.length);
    final end = (page * _pageSize).clamp(0, filtered.length);
    final paged = filtered.sublist(start, end);
    final hasFilter = query.isNotEmpty || _monthFilter != 'ALL' || _statusFilter != 'ALL';

    // Bộ lọc tháng lấy từ kỳ thu THẬT của các hóa đơn đã tải (mới nhất trước), không cố định.
    final months = <String, (int, int)>{
      for (final i in repo.invoices)
        if (i.billingMonth.isNotEmpty) i.billingMonth: (i.year, i.month),
    };
    final monthKeys = months.keys.toList()
      ..sort((a, b) {
        final (ya, ma) = months[a]!;
        final (yb, mb) = months[b]!;
        return ya != yb ? yb.compareTo(ya) : mb.compareTo(ma);
      });
    // Tháng đang chọn không còn trong dữ liệu (vd. sau khi tải lại) -> vẫn giữ để không lỗi lựa chọn.
    if (_monthFilter != 'ALL' && !months.containsKey(_monthFilter)) monthKeys.insert(0, _monthFilter);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        PageHeader(
          title: 'Hóa đơn',
          subtitle: 'Quản lý hóa đơn tiền thuê phòng, điện, nước và theo dõi công nợ hàng tháng.',
          actions: [
            TextButton.icon(
              icon: const Icon(Icons.account_balance_outlined),
              label: const Text('Đối soát'),
              onPressed: () => _showTransfers(repo),
            ),
            IconButton(tooltip: 'Làm mới', icon: const Icon(Icons.refresh), onPressed: repo.syncWithBackend),
            if (SprintFeatures.invoiceWrite)
              AppButton(label: '+ Lập hóa đơn', onPressed: () => _openInvoiceForm()),
          ],
        ),

        AppSurfaceCard(
          padding: const EdgeInsets.all(16),
          child: Wrap(
            spacing: AppSpacing.md,
            runSpacing: AppSpacing.md,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              AppSearchBar(
                controller: _searchCtrl,
                hintText: 'Tìm theo mã hóa đơn, người thuê, phòng...',
                onChanged: (_) => setState(() => _page = 1),
              ),
              AppSelect<String>(
                label: 'Tháng',
                width: 165,
                value: _monthFilter,
                options: [
                  const AppSelectOption(value: 'ALL', label: 'Tất cả các tháng'),
                  for (final m in monthKeys) AppSelectOption(value: m, label: 'Tháng $m'),
                ],
                onChanged: (v) => setState(() {
                  _monthFilter = v ?? 'ALL';
                  _page = 1;
                }),
              ),
              AppSelect<String>(
                label: 'Trạng thái',
                width: 190,
                value: _statusFilter,
                options: const [
                  AppSelectOption(value: 'ALL', label: 'Tất cả trạng thái'),
                  AppSelectOption(value: 'PAID', label: 'Đã thanh toán'),
                  AppSelectOption(value: 'UNPAID', label: 'Chưa thanh toán'),
                  AppSelectOption(value: 'OVERDUE', label: 'Quá hạn'),
                  AppSelectOption(value: 'CANCELLED', label: 'Đã hủy'),
                ],
                onChanged: (v) => setState(() {
                  _statusFilter = v ?? 'ALL';
                  _page = 1;
                }),
              ),
            ],
          ),
        ),

        const SizedBox(height: AppSpacing.lg),

        SectionListGate(
          state: repo.sectionState(DataSection.invoices),
          isSyncing: repo.isSyncing,
          lastSyncError: repo.lastSyncError,
          hasData: repo.invoices.isNotEmpty,
          what: 'danh sách hóa đơn',
          keyPrefix: 'invoice_list',
          onRetry: repo.syncWithBackend,
          empty: EmptyState(
            key: const Key('invoice_list_empty'),
            icon: Icons.receipt_long_outlined,
            title: 'Chưa có hóa đơn nào',
            subtitle: 'Hệ thống chưa có hóa đơn nào trong phạm vi quản lý của bạn.',
            actionLabel: SprintFeatures.invoiceWrite ? '+ Lập hóa đơn' : null,
            onAction: SprintFeatures.invoiceWrite ? () => _openInvoiceForm() : null,
          ),
          noMatch: filtered.isNotEmpty
              ? null
              : EmptyState(
                  key: const Key('invoice_list_no_match'),
                  icon: Icons.search_off_rounded,
                  title: 'Chưa có hóa đơn nào phù hợp',
                  subtitle: 'Không có hóa đơn nào khớp với tháng, trạng thái hoặc từ khóa đã chọn.',
                  actionLabel: hasFilter ? 'Đặt lại bộ lọc' : null,
                  onAction: hasFilter
                      ? () => setState(() {
                          _searchCtrl.clear();
                          _monthFilter = 'ALL';
                          _statusFilter = 'ALL';
                          _page = 1;
                        })
                      : null,
                ),
          builder: (_) => AppSurfaceCard(
            padding: EdgeInsets.zero,
            child: Column(
              children: [
                AppTable<InvoiceItem>(
                  items: paged,
                  columns: [
                    AppTableColumn(label: 'MÃ HÓA ĐƠN', width: 145, cellBuilder: (i) => CodeBadge(i.code)),
                    AppTableColumn(
                      label: 'NGƯỜI THUÊ',
                      cellBuilder: (i) => Text(i.tenantName, style: AppTypography.bodySemiBold),
                    ),
                    AppTableColumn(
                      label: 'PHÒNG',
                      cellBuilder: (i) => Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(i.roomName, style: AppTypography.bodyMedium),
                          Text(i.propertyName, style: AppTypography.caption, overflow: TextOverflow.ellipsis),
                        ],
                      ),
                    ),
                    AppTableColumn(
                      label: 'THÁNG',
                      width: 105,
                      cellBuilder: (i) => Text(i.billingMonth, style: AppTypography.bodyMedium),
                    ),
                    AppTableColumn(
                      label: 'SỐ TIỀN',
                      width: 145,
                      cellBuilder: (i) =>
                          Text(AppFormatters.currency(i.displayAmount), style: AppTypography.bodySemiBold),
                    ),
                    AppTableColumn(
                      label: 'HẠN THANH TOÁN',
                      width: 135,
                      cellBuilder: (i) => Text(i.dueDate, style: AppTypography.body),
                    ),
                    AppTableColumn(
                      label: 'TRẠNG THÁI',
                      width: 150,
                      cellBuilder: (i) => StatusBadge.fromInvoiceStatus(i.status),
                    ),
                    AppTableColumn(
                      label: 'THAO TÁC',
                      width: 144,
                      alignment: Alignment.centerRight,
                      cellBuilder: (i) => Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          InvoiceAction(invoice: i),
                          if (i.outstanding && i.depositCredit == 0) ...[
                            if (!i.hasPaymentRef)
                              IconButton(
                                tooltip: 'Chỉnh sửa',
                                icon: const Icon(Icons.edit_outlined, size: 18),
                                onPressed: () => _openInvoiceForm(i),
                              ),
                            IconButton(
                              tooltip: 'Hủy hóa đơn',
                              icon: const Icon(Icons.block_rounded, size: 18),
                              onPressed: () => _cancelInvoice(i),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                ),
                PaginationWidget(
                  currentPage: page,
                  totalItems: filtered.length,
                  pageSize: _pageSize,
                  onPageChanged: (p) => setState(() => _page = p),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
