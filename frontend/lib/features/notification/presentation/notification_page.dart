import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../../core/auth/role_access.dart';
import '../../../core/config/sprint_features.dart';
import '../../../core/widgets/app_select.dart';
import '../../../core/widgets/confirm_dialog.dart';
import '../../../shared/models/app_models.dart';
import '../../../shared/providers/auth_provider.dart';
import '../../../core/constants/app_colors.dart';
import '../../../core/constants/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../core/widgets/app_button.dart';
import '../../../core/widgets/app_table.dart';
import '../../../core/widgets/page_header.dart';
import '../../../core/widgets/state_views.dart';
import '../../../core/widgets/status_badge.dart';
import '../../../shared/services/app_data_repository.dart';

class NotificationPage extends StatefulWidget {
  const NotificationPage({super.key});

  @override
  State<NotificationPage> createState() => _NotificationPageState();
}

class _NotificationPageState extends State<NotificationPage> {
  bool _personal = false;
  int _property = -1;

  Future<void> _delete(AppDataRepository repo, NotificationItem notice) async {
    final generation = repo.sessionGeneration;
    final confirmed = await ConfirmDialog.show(
      context,
      title: 'Xóa thông báo',
      message: 'Xóa “${notice.title}” khỏi hộp thư của tài khoản #${notice.userId}?',
    );
    if (!confirmed || !mounted || generation != repo.sessionGeneration) return;
    final error = await repo.deleteNotification(notice.id);
    if (!mounted || generation != repo.sessionGeneration) return;
    if (error == null) {
      showSuccessToast(context, 'Đã xóa thông báo.');
    } else {
      showErrorToast(context, error);
    }
  }

  Future<void> _compose(BuildContext context, AppDataRepository repo) async {
    final generation = repo.sessionGeneration;
    final recipients = {for (final t in repo.tenants) if (t.userId != null) t.id: t};
    if (recipients.isEmpty) {
      showErrorToast(context, 'Chưa có người thuê liên kết tài khoản.');
      return;
    }
    int? target;
    String title = '', content = '';
    bool busy = false;
    await showDialog<void>(context: context, builder: (ctx) => StatefulBuilder(
      builder: (_, update) => AlertDialog(
        title: const Text('Gửi thông báo'),
        content: SizedBox(width: 420, child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
          AppSelect<int?>(width: null, label: 'Người nhận và phòng', value: target,
            options: [for (final r in recipients.entries)
              AppSelectOption<int?>(
                value: r.key,
                label: [
                  '${r.value.fullName} (#${r.value.userId})',
                  if (r.value.propertyName.isNotEmpty) r.value.propertyName,
                  r.value.currentRoom,
                ].join(' · '),
              )],
            onChanged: (id) => update(() => target = id)),
          TextField(maxLength: 200, decoration: const InputDecoration(labelText: 'Tiêu đề'),
            onChanged: (s) => title = s.trim()),
          TextField(maxLines: 4, decoration: const InputDecoration(labelText: 'Nội dung'),
            onChanged: (s) => content = s.trim()),
        ]))),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Đóng')),
          FilledButton(onPressed: busy ? null : () async {
            if (target == null || title.isEmpty || content.isEmpty) {
              showErrorToast(ctx, 'Chọn người nhận, nhập tiêu đề và nội dung.');
              return;
            }
            update(() => busy = true);
            if (generation != repo.sessionGeneration) {
              Navigator.pop(ctx);
              return;
            }
            final tenant = recipients[target]!;
            final error = await repo.sendNotification(tenant.userId!, title, content, roomId: tenant.roomId);
            if (!ctx.mounted || !context.mounted) return;
            if (error != null) {
              update(() => busy = false);
              showErrorToast(ctx, error);
              return;
            }
            Navigator.pop(ctx);
            showSuccessToast(context, 'Đã gửi thông báo trong ứng dụng.');
          }, child: const Text('Gửi')),
        ],
      ),
    ));
  }

  @override
  Widget build(BuildContext context) {
    final repo = context.watch<AppDataRepository>();
    final auth = context.watch<AuthProvider?>();
    final admin = auth?.isAdmin == true;
    final managing = admin && !_personal;
    final state = managing ? repo.managedNoticeState : repo.sectionState(DataSection.notifications);
    final notices = managing ? repo.managedNotifications : repo.notifications;
    final rooms = <int, RoomItem>{
      if (managing) for (final r in repo.rooms) r.id: r,
    };
    final properties = {for (final r in rooms.values) r.propertyId: r.propertyName};
    final names = {
      if (managing) for (final t in repo.tenants) (t.userId, t.roomId): t.fullName,
    };
    final filter = managing && (_property == 0 || properties.containsKey(_property)) ? _property : -1;
    final items = filter == -1
        ? notices
        : notices.where((n) => (rooms[n.roomId]?.propertyId ?? 0) == filter).toList();
    final roomState = repo.sectionState(DataSection.rooms);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        PageHeader(
          title: 'Thông báo',
          subtitle: managing
              ? 'Quản lý thông báo của tất cả tài khoản theo nhà trọ.'
              : 'Hóa đơn, nhắc quá hạn và thông báo từ người quản lý.',
          actions: [
            IconButton(onPressed: repo.syncWithBackend, tooltip: 'Làm mới', icon: const Icon(Icons.refresh)),
            if (SprintFeatures.notificationCreate && RoleAccess.isManager(auth?.role))
              AppButton(
                label: 'Gửi thông báo',
                onPressed: repo.sectionState(DataSection.tenants).isLoaded ? () => _compose(context, repo) : null,
              ),
            if (!managing) AppButton(
              label: 'Đánh dấu tất cả đã đọc',
              icon: Icons.done_all_rounded,
              variant: AppButtonVariant.outlined,
              onPressed: repo.unreadNotificationCount == 0
                  ? null
                  : () async {
                      final err = await repo.markAllNotificationsRead();
                      if (!context.mounted) return;
                      if (err != null) {
                        showErrorToast(context, err);
                        return;
                      }
                      showSuccessToast(context, 'Đã đánh dấu tất cả thông báo là đã đọc');
                    },
            ),
          ],
        ),
        if (admin) ...[
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              ChoiceChip(
                label: const Text('Toàn hệ thống'),
                selected: managing,
                onSelected: (_) => setState(() => _personal = false),
              ),
              ChoiceChip(
                label: Text('Của tôi (${repo.unreadNotificationCount} chưa đọc)'),
                selected: !managing,
                onSelected: (_) => setState(() => _personal = true),
              ),
            ],
          ),
          const SizedBox(height: 16),
          if (managing) ...[
            AppSelect<int>(
              width: null,
              label: 'Nhà trọ',
              value: filter,
              options: [
                const AppSelectOption(value: -1, label: 'Tất cả nhà trọ'),
                for (final p in properties.entries)
                  AppSelectOption(value: p.key, label: '${p.value} (#${p.key})'),
                const AppSelectOption(value: 0, label: 'Chưa xác định nhà trọ'),
              ],
              onChanged: (value) => setState(() => _property = value ?? -1),
            ),
            if (roomState.isError || roomState.isForbidden)
              const Text('Không tải được danh sách phòng. Thông tin nhà trọ có thể chưa đầy đủ.'),
            const SizedBox(height: 16),
          ],
        ],
        SectionListGate(
          state: state,
          isSyncing: repo.isSyncing || state.status == LoadStatus.notLoaded,
          lastSyncError: repo.lastSyncError,
          hasData: notices.isNotEmpty,
          what: 'danh sách thông báo',
          keyPrefix: 'notification_list',
          onRetry: repo.syncWithBackend,
          empty: const EmptyState(
            key: Key('notification_list_empty'),
            icon: Icons.notifications_none_rounded,
            title: 'Chưa có thông báo mới',
            subtitle: 'Tất cả hoạt động hệ thống sẽ được hiển thị tại đây.',
          ),
          noMatch: items.isEmpty
              ? const EmptyState(
                  title: 'Không có thông báo phù hợp',
                  subtitle: 'Hãy chọn nhà trọ khác hoặc xem tất cả nhà trọ.',
                )
              : null,
          builder: (_) => AppSurfaceCard(
            padding: EdgeInsets.zero,
            child: ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: items.length,
              separatorBuilder: (_, _) => const Divider(height: 1),
              itemBuilder: (context, index) {
                final n = items[index];
                final room = rooms[n.roomId];
                final name = names[(n.userId, n.roomId)];
                final location = room == null
                    ? (roomState.isLoading ? 'Đang tải nhà trọ…' : 'Chưa xác định nhà trọ')
                    : '${room.propertyName} · ${room.name}';
                return InkWell(
                  onTap: managing ? null : () async {
                    final err = await repo.markNotificationRead(n.id);
                    if (!context.mounted) return;
                    if (err != null) showErrorToast(context, err);
                  },
                  child: Container(
                    padding: EdgeInsets.all(managing ? 12 : 20),
                    color: n.isRead ? AppColors.surface : AppColors.primaryLight.withValues(alpha: 0.45),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Container(
                          width: 40,
                          height: 40,
                          decoration: BoxDecoration(
                            color: n.isRead ? AppColors.surfaceMuted : AppColors.primaryLight,
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Icon(
                            switch (n.category) {
                              'BILLING' || 'INVOICE' => Icons.receipt_long_outlined,
                              'CONTRACT' => Icons.description_outlined,
                              'MAINTENANCE' => Icons.build_outlined,
                              _ => Icons.notifications_none_rounded,
                            },
                            size: 20,
                            color: n.isRead ? AppColors.textSecondary : AppColors.primary,
                          ),
                        ),
                        const SizedBox(width: AppSpacing.lg),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Wrap(
                                spacing: 8,
                                runSpacing: 4,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: [
                                  Text(
                                    n.title,
                                    style: n.isRead ? AppTypography.bodyMedium : AppTypography.bodySemiBold,
                                  ),
                                  StatusBadge(
                                    label: n.isRead ? 'Đã đọc' : 'Mới',
                                    type: n.isRead ? BadgeType.neutral : BadgeType.info,
                                  ),
                                ],
                              ),
                              const SizedBox(height: 4),
                              if (managing) ...[
                                Text(location, style: AppTypography.bodySemiBold),
                                Text("Người nhận: ${name ?? 'Tài khoản'} #${n.userId}", style: AppTypography.caption),
                                const SizedBox(height: 6),
                              ],
                              Text(n.message, style: AppTypography.body),
                              const SizedBox(height: 6),
                              Text(n.createdAt, style: AppTypography.caption),
                            ],
                          ),
                        ),
                        if (managing)
                          IconButton(
                            tooltip: 'Xóa thông báo',
                            icon: const Icon(Icons.delete_outline_rounded, color: AppColors.error),
                            onPressed: () => _delete(repo, n),
                          ),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
        ),
      ],
    );
  }
}

