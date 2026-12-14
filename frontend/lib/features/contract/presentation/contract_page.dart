import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../../core/config/sprint_features.dart';
import '../../../core/constants/app_colors.dart';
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
import 'contract_dialogs.dart';

class ContractPage extends StatefulWidget {
  const ContractPage({super.key});

  @override
  State<ContractPage> createState() => _ContractPageState();
}

class _ContractPageState extends State<ContractPage> {
  final _searchCtrl = TextEditingController();
  String _statusFilter = 'ALL';
  int _page = 1;
  static const int _pageSize = 6;

  @override
  void dispose() {
    _searchCtrl.dispose();
    super.dispose();
  }

  void _openContractForm([ContractItem? existing]) {
    final repo = context.read<AppDataRepository>();
    final formKey = GlobalKey<FormState>();
    final codeCtrl = TextEditingController(
      text: existing?.code ?? 'HD-${DateTime.now().year}-${(repo.contracts.length + 1).toString().padLeft(3, '0')}',
    );
    final now = DateTime.now();
    String ymd(DateTime d) =>
        '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';
    final startCtrl = TextEditingController(text: existing?.startDate ?? ymd(now));
    final endCtrl = TextEditingController(
        text: existing?.endDate ?? ymd(DateTime(now.year + 1, now.month, now.day)));
    final rentCtrl = TextEditingController(text: existing == null ? '' : '${existing.rentPrice.toInt()}');
    final depCtrl = TextEditingController(text: existing == null ? '' : '${existing.depositAmount.toInt()}');
    // Phòng cho thuê được: chặn phòng bảo trì / ngừng hoạt động (BR-02); khi sửa vẫn giữ phòng hiện tại.
    final rooms = repo.rooms
        .where((r) => r.id == existing?.roomId || (r.isRentable && r.status != 'MAINTENANCE' && r.status != 'INACTIVE'))
        .toList();
    final dateRe = RegExp(r'^\d{4}-\d{2}-\d{2}$');
    final billDayCtrl = TextEditingController(text: '${existing?.billingDayOfMonth ?? 5}');
    final termsCtrl = TextEditingController(text: existing?.termsAndConditions ?? '');
    int? selectedRoomId = existing?.roomId;
    int? selectedTenantId = existing?.tenantId;
    String status = existing?.status ?? 'ACTIVE';

    showDialog(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => AlertDialog(
          title: Text(
            existing == null ? 'Tạo hợp đồng thuê mới' : 'Cập nhật hợp đồng',
            style: AppTypography.sectionTitle,
          ),
          content: SizedBox(
            width: 560,
            child: Form(
              key: formKey,
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: AppTextField(
                            label: 'Mã hợp đồng',
                            controller: codeCtrl,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: existing == null
                              ? LabeledSelect<String>(
                                  label: 'Trạng thái khởi tạo',
                                  value: status == 'DRAFT' ? 'DRAFT' : 'ACTIVE',
                                  options: const [
                                    AppSelectOption(value: 'ACTIVE', label: 'ACTIVE — Hiệu lực ngay'),
                                    AppSelectOption(value: 'DRAFT', label: 'DRAFT — Bản nháp'),
                                  ],
                                  onChanged: (v) => setModalState(() => status = v ?? 'ACTIVE'),
                                )
                              : AppTextField(
                                  label: 'Ngày thu tiền (1–28)',
                                  controller: billDayCtrl,
                                  isNumber: true,
                                ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: LabeledSelect<int?>(
                            label: 'Người thuê *',
                            value: repo.tenants.any((t) => t.id == selectedTenantId)
                                ? selectedTenantId
                                : null,
                            options: [
                              const AppSelectOption<int?>(value: null, label: 'Chọn người thuê...'),
                              for (final t in repo.tenants)
                                AppSelectOption<int?>(value: t.id, label: t.fullName),
                            ],
                            onChanged: (v) => setModalState(() => selectedTenantId = v),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: LabeledSelect<int?>(
                            label: 'Phòng thuê *',
                            value: rooms.any((r) => r.id == selectedRoomId)
                                ? selectedRoomId
                                : null,
                            options: [
                              const AppSelectOption<int?>(value: null, label: 'Chọn phòng...'),
                              for (final r in rooms)
                                AppSelectOption<int?>(
                                  value: r.id,
                                  label: '${r.name} — ${r.propertyName}',
                                ),
                            ],
                            onChanged: (v) => setModalState(() {
                              selectedRoomId = v;
                              final r = rooms.where((x) => x.id == v).firstOrNull;
                              if (existing == null && r != null) {
                                rentCtrl.text = '${r.rentPrice.toInt()}';
                                if (depCtrl.text.isEmpty) depCtrl.text = '${r.rentPrice.toInt()}';
                              }
                            }),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: AppTextField(
                            label: 'Ngày bắt đầu (YYYY-MM-DD)',
                            controller: startCtrl,
                            requiredField: true,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: AppTextField(
                            label: 'Ngày kết thúc (YYYY-MM-DD)',
                            controller: endCtrl,
                            requiredField: true,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: AppTextField(
                            label: 'Giá thuê (VNĐ/tháng)',
                            controller: rentCtrl,
                            requiredField: true,
                            isNumber: true,
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: AppTextField(
                            label: 'Tiền đặt cọc (VNĐ)',
                            controller: depCtrl,
                            requiredField: true,
                            isNumber: true,
                          ),
                        ),
                      ],
                    ),
                    if (existing == null) ...[
                      const SizedBox(height: 12),
                      AppTextField(
                        label: 'Ngày thu tiền hàng tháng (1–28)',
                        controller: billDayCtrl,
                        isNumber: true,
                      ),
                    ],
                    const SizedBox(height: 12),
                    if (existing != null && existing.status != 'DRAFT') ...[
                      Text(
                        'Hợp đồng đã hiệu lực: chỉ sửa được điều khoản và ngày thu tiền. '
                        'Muốn đổi thời hạn / giá thuê hãy dùng Gia hạn.',
                        style: AppTypography.caption,
                      ),
                      const SizedBox(height: 12),
                    ],
                    AppTextField(
                      label: 'Điều khoản hợp đồng',
                      controller: termsCtrl,
                      maxLines: 2,
                    ),
                  ],
                ),
              ),
            ),
          ),
          actions: [
            AppButton(
              label: 'Hủy',
              variant: AppButtonVariant.outlined,
              onPressed: () => Navigator.pop(ctx),
            ),
            AppButton(
              label: existing == null ? 'Tạo hợp đồng' : 'Lưu thay đổi',
              onPressed: () async {
                if (!formKey.currentState!.validate()) return;
                if (existing == null && (selectedRoomId == null || selectedTenantId == null)) {
                  showErrorToast(context, 'Chọn người thuê và phòng thuê.');
                  return;
                }
                if (!dateRe.hasMatch(startCtrl.text.trim()) || !dateRe.hasMatch(endCtrl.text.trim())) {
                  showErrorToast(context, 'Ngày phải theo định dạng YYYY-MM-DD.');
                  return;
                }
                if (endCtrl.text.trim().compareTo(startCtrl.text.trim()) <= 0) {
                  showErrorToast(context, 'Ngày kết thúc phải sau ngày bắt đầu.');
                  return;
                }
                final room = selectedRoomId != null
                    ? repo.rooms.where((r) => r.id == selectedRoomId).firstOrNull
                    : null;
                final tenant = selectedTenantId != null
                    ? repo.tenants.where((t) => t.id == selectedTenantId).firstOrNull
                    : null;
                final rent = double.tryParse(rentCtrl.text.trim()) ?? 0;
                final dep = double.tryParse(depCtrl.text.trim()) ?? 0;
                if (rent <= 0) {
                  showErrorToast(context, 'Giá thuê phải lớn hơn 0.');
                  return;
                }
                final billDayRaw = int.tryParse(billDayCtrl.text.trim()) ?? 5;
                if (billDayRaw < 1 || billDayRaw > 28) {
                  showErrorToast(context, 'Ngày thu tiền phải trong khoảng 1–28.');
                  return;
                }
                final billDay = billDayRaw;

                final item = ContractItem(
                  id: existing?.id ?? DateTime.now().millisecondsSinceEpoch,
                  roomId: selectedRoomId,
                  tenantId: selectedTenantId,
                  code: codeCtrl.text.trim(),
                  tenantName: tenant?.fullName ?? existing?.tenantName ?? '—',
                  roomName: room?.name ?? existing?.roomName ?? '—',
                  propertyName: room?.propertyName ?? existing?.propertyName ?? '',
                  startDate: startCtrl.text.trim(),
                  endDate: endCtrl.text.trim(),
                  rentPrice: rent,
                  depositAmount: dep,
                  billingDayOfMonth: billDay,
                  status: existing?.status ?? status,
                  termsAndConditions: termsCtrl.text.trim(),
                );
                final err = existing == null
                    ? await repo.addContract(item)
                    : await repo.updateContract(item);
                if (!ctx.mounted || !mounted) return;
                if (err != null) {
                  showErrorToast(context, err);
                  return;
                }
                Navigator.pop(ctx);
                if (existing == null && status == 'ACTIVE') {
                  final created = repo.contracts.where((c) => c.code == item.code).firstOrNull;
                  _showSyncWarning(created);
                }
                showSuccessToast(
                  context,
                  existing == null
                      ? 'Đã tạo hợp đồng "${codeCtrl.text.trim()}"'
                      : 'Đã cập nhật hợp đồng "${codeCtrl.text.trim()}"',
                );
              },
            ),
          ],
        ),
      ),
    );
  }

  /// Hợp đồng đã lưu nhưng đồng bộ Property/Tenant lỗi: báo rõ và cho chạy lại.
  void _showSyncWarning(ContractItem? item) {
    final repo = context.read<AppDataRepository>();
    final warning = repo.lastSyncWarning;
    if (warning == null) return;
    showErrorToast(context, warning);
    if (item == null) return;
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Chưa đồng bộ phòng / khách', style: AppTypography.sectionTitle),
        content: Text(warning, style: AppTypography.body),
        actions: [
          AppButton(label: 'Để sau', variant: AppButtonVariant.outlined, onPressed: () => Navigator.pop(ctx)),
          AppButton(
            label: 'Đồng bộ lại',
            onPressed: () async {
              final err = await repo.resyncContract(item.id);
              if (!ctx.mounted) return;
              Navigator.pop(ctx);
              if (err != null) {
                showErrorToast(context, err);
              } else if (repo.lastSyncWarning != null) {
                showErrorToast(context, repo.lastSyncWarning!);
              } else {
                showSuccessToast(context, 'Đã đồng bộ phòng và khách');
              }
            },
          ),
        ],
      ),
    );
  }

  Future<void> _activateContract(ContractItem item) async {
    final err = await context.read<AppDataRepository>().activateContract(item.id);
    if (!mounted) return;
    if (err != null) {
      showErrorToast(context, err);
      return;
    }
    showSuccessToast(context, 'Đã kích hoạt hợp đồng ${item.code}');
    _showSyncWarning(item);
  }

  void _openExtendDialog(ContractItem item) {
    final formKey = GlobalKey<FormState>();
    final endCtrl = TextEditingController();
    final priceCtrl = TextEditingController(text: '${item.currentRent.toInt()}');
    final fromCtrl = TextEditingController();
    final noteCtrl = TextEditingController();
    final dateRe = RegExp(r'^\d{4}-\d{2}-\d{2}$');

    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Gia hạn hợp đồng: ${item.code}', style: AppTypography.sectionTitle),
        content: SizedBox(
          width: 460,
          child: Form(
            key: formKey,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Hết hạn hiện tại: ${item.endDate} · giá hiện tại: ${AppFormatters.currency(item.currentRent)}',
                      style: AppTypography.caption),
                  if (item.terms.length > 1) ...[
                    const SizedBox(height: 8),
                    Text('Lịch sử giá thuê', style: AppTypography.bodyBold),
                    for (final t in item.terms)
                      Text(
                        '${t.effectiveFrom} → ${t.effectiveTo.isEmpty ? 'nay' : t.effectiveTo}: ${AppFormatters.currency(t.monthlyRent)}',
                        style: AppTypography.caption,
                      ),
                  ],
                  const SizedBox(height: 12),
                  AppTextField(
                    label: 'Ngày kết thúc mới (YYYY-MM-DD)',
                    controller: endCtrl,
                    requiredField: true,
                    validator: (v) {
                      final t = (v ?? '').trim();
                      if (!dateRe.hasMatch(t)) return 'Định dạng YYYY-MM-DD';
                      if (t.compareTo(item.endDate) <= 0) return 'Phải sau ngày kết thúc hiện tại';
                      return null;
                    },
                  ),
                  const SizedBox(height: 12),
                  AppTextField(label: 'Giá thuê mới (VNĐ/tháng)', controller: priceCtrl, isNumber: true),
                  const SizedBox(height: 12),
                  AppTextField(
                    label: 'Giá mới áp dụng từ (để trống = ngay sau ngày hết hạn cũ)',
                    controller: fromCtrl,
                    validator: (v) {
                      final t = (v ?? '').trim();
                      if (t.isEmpty) return null;
                      if (!dateRe.hasMatch(t)) return 'Định dạng YYYY-MM-DD';
                      return null;
                    },
                  ),
                  const SizedBox(height: 12),
                  AppTextField(label: 'Ghi chú gia hạn', controller: noteCtrl),
                ],
              ),
            ),
          ),
        ),
        actions: [
          AppButton(label: 'Hủy', variant: AppButtonVariant.outlined, onPressed: () => Navigator.pop(ctx)),
          AppButton(
            label: 'Xác nhận gia hạn',
            onPressed: () async {
              if (!(formKey.currentState?.validate() ?? false)) return;
              final newPrice = double.tryParse(priceCtrl.text.trim());
              final err = await context.read<AppDataRepository>().extendContract(
                    item.id,
                    newEndDate: endCtrl.text.trim(),
                    // Chỉ gửi giá khi thực sự thay đổi để không tạo mốc giá thừa.
                    rentalPrice: (newPrice != null && newPrice != item.currentRent) ? newPrice : null,
                    rentEffectiveFrom: fromCtrl.text.trim(),
                    note: noteCtrl.text.trim(),
                  );
              if (!ctx.mounted || !mounted) return;
              if (err != null) {
                showErrorToast(context, err);
                return;
              }
              Navigator.pop(ctx);
              showSuccessToast(context, 'Đã gia hạn hợp đồng ${item.code}');
            },
          ),
        ],
      ),
    );
  }

  /// Bước 1: khách rời đi -> TERMINATING (phòng vẫn giữ). Bước 2: quyết toán cọc / công nợ.
  void _openTerminateDialog(ContractItem item) {
    final dateCtrl = TextEditingController();
    final reasonCtrl = TextEditingController();

    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Chấm dứt hợp đồng: ${item.code}', style: AppTypography.sectionTitle),
        content: SizedBox(
          width: 440,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Hợp đồng chuyển sang "Đang quyết toán". Sau đó bạn quyết toán tiền cọc và công nợ để hoàn tất.',
                style: AppTypography.caption,
              ),
              const SizedBox(height: 12),
              AppTextField(label: 'Ngày kết thúc (YYYY-MM-DD, để trống = hôm nay)', controller: dateCtrl),
              const SizedBox(height: 12),
              AppTextField(label: 'Lý do kết thúc hợp đồng', controller: reasonCtrl, maxLines: 2),
            ],
          ),
        ),
        actions: [
          AppButton(label: 'Hủy', variant: AppButtonVariant.outlined, onPressed: () => Navigator.pop(ctx)),
          AppButton(
            label: 'Chấm dứt & quyết toán',
            variant: AppButtonVariant.danger,
            onPressed: () async {
              final res = await context.read<AppDataRepository>().terminateContractDetailed(
                    item.id,
                    terminatedAt: dateCtrl.text.trim(),
                    reason: reasonCtrl.text.trim(),
                  );
              if (!ctx.mounted || !mounted) return;
              if (!res.ok) {
                showErrorToast(context, res.error!);
                return;
              }
              Navigator.pop(ctx);
              showSuccessToast(context, 'Hợp đồng ${item.code} đang quyết toán');
              // Đợi hộp thoại chấm dứt đóng xong rồi mới mở hộp thoại quyết toán (tránh đẩy route mới
              // trong lúc route cũ còn đang chạy hiệu ứng đóng).
              await Future<void>.delayed(const Duration(milliseconds: 300));
              if (!mounted) return;
              await _openSettle(item);
            },
          ),
        ],
      ),
    );
  }

  Future<void> _openSettle(ContractItem item) async {
    final done = await showSettleDialog(context, item);
    if (!mounted) return;
    if (done) {
      showSuccessToast(context, 'Đã quyết toán hợp đồng ${item.code}');
      _showSyncWarning(item);
    }
  }

  /// Mở hộp thoại ngay; lịch sử được tải bên trong (đang tải / lỗi + Thử lại / 403 / rỗng / dữ liệu).
  void _openContractHistoryDialog(ContractItem item) {
    final repo = context.read<AppDataRepository>();
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Lịch sử hợp đồng: ${item.code}', style: AppTypography.sectionTitle),
        content: SizedBox(
          width: 520,
          child: HistoryLoader<ContractEventItem>(
            load: () => repo.fetchContractHistory(item.id),
            what: 'lịch sử hợp đồng',
            emptyText: 'Chưa có sự kiện nào.',
            builder: (_, events) => ConstrainedBox(
                      constraints: const BoxConstraints(maxHeight: 280),
                      child: ListView.separated(
                        shrinkWrap: true,
                        itemCount: events.length,
                        separatorBuilder: (_, _) => const Divider(height: 1),
                        itemBuilder: (_, idx) {
                          final e = events[idx];
                          return ListTile(
                            dense: true,
                            contentPadding: EdgeInsets.zero,
                            title: Text(e.eventTypeDisplay, style: AppTypography.bodyBold),
                            subtitle: Text(
                              '${e.oldEndDate.isNotEmpty ? '${e.oldEndDate} → ' : ''}${e.newEndDate}${e.note.isNotEmpty ? ' · ${e.note}' : ''}',
                              style: AppTypography.caption,
                            ),
                            trailing: Text(
                              e.createdAt.length > 10 ? e.createdAt.substring(0, 10) : e.createdAt,
                              style: AppTypography.captionSm,
                            ),
                          );
                        },
                      ),
                    ),
          ),
        ),
        actions: [
          AppButton(
            label: 'Đóng',
            variant: AppButtonVariant.outlined,
            onPressed: () => Navigator.pop(ctx),
          ),
        ],
      ),
    );
  }

  Future<void> _confirmDelete(ContractItem item) async {
    final confirmed = await ConfirmDialog.show(
      context,
      title: 'Xóa hợp đồng thuê',
      message: 'Bạn có chắc chắn muốn xóa hợp đồng "${item.code}" của khách ${item.tenantName}?',
    );
    if (!confirmed || !mounted) return;
    final err = await context.read<AppDataRepository>().deleteContract(item.id);
    if (!mounted) return;
    if (err != null) {
      showErrorToast(context, err);
      return;
    }
    showSuccessToast(context, 'Đã xóa hợp đồng "${item.code}"');
  }

  @override
  Widget build(BuildContext context) {
    final repo = context.watch<AppDataRepository>();
    final query = _searchCtrl.text.trim().toLowerCase();

    final filtered = repo.contracts.where((c) {
      final matchesStatus = _statusFilter == 'ALL' ||
          (_statusFilter == 'EXPIRING'
              ? c.expiryState == 'EXPIRING_SOON'
              : _statusFilter == 'OVERDUE'
                  ? c.isOverdue
                  : _statusFilter == 'DEBT'
                      ? c.endedWithDebt
                      : c.status == _statusFilter);
      final matchesQuery = query.isEmpty ||
          c.code.toLowerCase().contains(query) ||
          c.tenantName.toLowerCase().contains(query) ||
          c.roomName.toLowerCase().contains(query);
      return matchesStatus && matchesQuery;
    }).toList();

    // Sau khi xóa / lọc, số trang có thể giảm: không để trang hiện tại vượt quá trang cuối.
    final pageCount = filtered.isEmpty ? 1 : (filtered.length + _pageSize - 1) ~/ _pageSize;
    final page = _page.clamp(1, pageCount);
    final start = ((page - 1) * _pageSize).clamp(0, filtered.length);
    final end = (page * _pageSize).clamp(0, filtered.length);
    final paged = filtered.sublist(start, end);
    final hasFilter = query.isNotEmpty || _statusFilter != 'ALL';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        PageHeader(
          title: 'Quản lý hợp đồng',
          subtitle: 'Quản lý thời hạn hợp đồng, tiền đặt cọc và gia hạn thuê phòng.',
          actions: [
                        if (SprintFeatures.contractWrite)
              AppButton(
                label: '+ Tạo hợp đồng',
                onPressed: () => _openContractForm(),
              ),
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
                hintText: 'Tìm theo mã hợp đồng, người thuê, phòng...',
                onChanged: (_) => setState(() => _page = 1),
              ),
              AppSelect<String>(
                label: 'Trạng thái',
                value: _statusFilter,
                options: const [
                  AppSelectOption(value: 'ALL', label: 'Tất cả trạng thái'),
                  AppSelectOption(value: 'DRAFT', label: 'Bản nháp'),
                  AppSelectOption(value: 'ACTIVE', label: 'Đang hiệu lực'),
                  AppSelectOption(value: 'EXTENDED', label: 'Đã gia hạn'),
                  AppSelectOption(value: 'EXPIRING', label: 'Sắp hết hạn'),
                  AppSelectOption(value: 'OVERDUE', label: 'Quá hạn chưa xử lý'),
                  AppSelectOption(value: 'TERMINATING', label: 'Đang quyết toán'),
                  AppSelectOption(value: 'TERMINATED', label: 'Đã thanh lý'),
                  AppSelectOption(value: 'DEBT', label: 'Kết thúc còn công nợ'),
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
          state: repo.sectionState(DataSection.contracts),
          isSyncing: repo.isSyncing,
          lastSyncError: repo.lastSyncError,
          hasData: repo.contracts.isNotEmpty,
          what: 'danh sách hợp đồng',
          keyPrefix: 'contract_list',
          onRetry: repo.syncWithBackend,
          empty: EmptyState(
            key: const Key('contract_list_empty'),
            icon: Icons.description_outlined,
            title: 'Chưa có hợp đồng nào',
            subtitle: 'Hệ thống chưa có hợp đồng thuê nào trong phạm vi quản lý của bạn.',
            actionLabel: SprintFeatures.contractWrite ? '+ Tạo hợp đồng' : null,
            onAction: SprintFeatures.contractWrite ? () => _openContractForm() : null,
          ),
          noMatch: filtered.isNotEmpty
              ? null
              : EmptyState(
                  key: const Key('contract_list_no_match'),
                  icon: Icons.search_off_rounded,
                  title: 'Không có hợp đồng nào phù hợp',
                  subtitle: 'Không có hợp đồng nào khớp với từ khóa hoặc bộ lọc hiện tại.',
                  actionLabel: hasFilter ? 'Đặt lại bộ lọc' : null,
                  onAction: hasFilter
                      ? () => setState(() {
                            _searchCtrl.clear();
                            _statusFilter = 'ALL';
                            _page = 1;
                          })
                      : null,
                ),
          builder: (_) => AppSurfaceCard(
            padding: EdgeInsets.zero,
            child: Column(
              children: [
                AppTable<ContractItem>(
                  items: paged,
                  columns: [
                    AppTableColumn(
                      label: 'MÃ HỢP ĐỒNG',
                      width: 130,
                      cellBuilder: (c) => CodeBadge(c.code),
                    ),
                    AppTableColumn(
                      label: 'NGƯỜI THUÊ',
                      flex: 2,
                      cellBuilder: (c) => Text(c.tenantName, style: AppTypography.bodySemiBold),
                    ),
                    AppTableColumn(
                      label: 'PHÒNG',
                      flex: 2,
                      cellBuilder: (c) => Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(c.roomName, style: AppTypography.bodyMedium),
                          Text(
                            c.propertyName,
                            style: AppTypography.caption,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ],
                      ),
                    ),
                    AppTableColumn(
                      label: 'NGÀY BẮT ĐẦU',
                      width: 125,
                      cellBuilder: (c) => Text(c.startDate, style: AppTypography.body),
                    ),
                    AppTableColumn(
                      label: 'NGÀY KẾT THÚC',
                      width: 125,
                      cellBuilder: (c) => Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(c.endDate, style: AppTypography.body),
                          if (c.daysRemaining != null && c.isRunning)
                            Text(
                              c.isOverdue ? 'Quá hạn ${c.overdueDays} ngày' : 'Còn ${c.daysRemaining} ngày',
                              style: AppTypography.captionSm.copyWith(
                                color: c.isOverdue
                                    ? AppColors.error
                                    : (c.expiryState == 'EXPIRING_SOON' ? AppColors.warningText : null),
                              ),
                            ),
                        ],
                      ),
                    ),
                    AppTableColumn(
                      label: 'TIỀN ĐẶT CỌC',
                      width: 190,
                      cellBuilder: (c) => Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(AppFormatters.currency(c.depositAmount), style: AppTypography.bodySemiBold),
                          Text(
                            '${depositStatusLabel(c.depositStatus)} · giữ ${AppFormatters.currency(c.depositBalance)}',
                            style: AppTypography.captionSm,
                          ),
                        ],
                      ),
                    ),
                    AppTableColumn(
                      label: 'TRẠNG THÁI',
                      width: 140,
                      cellBuilder: (c) => Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          StatusBadge.fromContractStatus(c.displayStatus),
                          if (c.status == 'TERMINATED' && c.endedWithDebt)
                            Text('Còn công nợ', style: AppTypography.captionSm.copyWith(color: AppColors.error)),
                        ],
                      ),
                    ),
                    AppTableColumn(
                      label: 'THAO TÁC',
                      // Khi khóa Sprint chỉ còn nút Lịch sử -> không giữ chỗ cho các nút ghi đang ẩn.
                      width: SprintFeatures.contractWrite ? 290 : 90,
                      alignment: Alignment.centerRight,
                      cellBuilder: (c) => Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          if (SprintFeatures.contractWrite && c.status == 'DRAFT')
                            IconButton(
                              tooltip: 'Kích hoạt hợp đồng',
                              icon: const Icon(
                                Icons.play_circle_outline_rounded,
                                size: 18,
                                color: AppColors.success,
                              ),
                              onPressed: () => _activateContract(c),
                            ),
                          if (SprintFeatures.contractWrite && c.status == 'TERMINATING')
                            IconButton(
                              tooltip: 'Quyết toán',
                              icon: const Icon(Icons.price_check_rounded, size: 18, color: AppColors.success),
                              onPressed: () => _openSettle(c),
                            ),
                          IconButton(
                            tooltip: 'Tiền đặt cọc',
                            icon: const Icon(Icons.savings_outlined, size: 18, color: AppColors.secondary),
                            onPressed: () => showDepositDialog(context, c),
                          ),
                          if (SprintFeatures.contractWrite && c.isRunning) ...[
                            IconButton(
                              tooltip: 'Gia hạn hợp đồng',
                              icon: const Icon(
                                Icons.event_repeat_rounded,
                                size: 18,
                                color: AppColors.secondary,
                              ),
                              onPressed: () => _openExtendDialog(c),
                            ),
                            IconButton(
                              tooltip: 'Thanh lý / Kết thúc',
                              icon: const Icon(
                                Icons.cancel_outlined,
                                size: 18,
                                color: AppColors.warningText,
                              ),
                              onPressed: () => _openTerminateDialog(c),
                            ),
                          ],
                          IconButton(
                            tooltip: 'Lịch sử hợp đồng',
                            icon: const Icon(
                              Icons.history_rounded,
                              size: 18,
                              color: AppColors.textSecondary,
                            ),
                            onPressed: () => _openContractHistoryDialog(c),
                          ),
                          if (SprintFeatures.contractWrite &&
                              c.status != 'TERMINATING' &&
                              c.status != 'TERMINATED') ...[
                            IconButton(
                              tooltip: 'Chỉnh sửa',
                              icon: const Icon(
                                Icons.edit_outlined,
                                size: 18,
                                color: AppColors.textSecondary,
                              ),
                              onPressed: () => _openContractForm(c),
                            ),
                            IconButton(
                              tooltip: 'Xóa',
                              icon: const Icon(
                                Icons.delete_outline_rounded,
                                size: 18,
                                color: AppColors.error,
                              ),
                              onPressed: () => _confirmDelete(c),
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

