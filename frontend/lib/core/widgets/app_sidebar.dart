import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import '../auth/role_access.dart';
import '../constants/api_constants.dart';
import '../constants/app_colors.dart';
import '../constants/app_spacing.dart';
import '../constants/soa_services.dart';
import '../theme/app_typography.dart';
import '../../shared/models/system_health_model.dart';

class AppSidebar extends StatelessWidget {
  final String currentLocation;
  final int unreadNotifications;

  /// Trạng thái thực tế từ GET /api/system/health/ (null = chưa kiểm tra).
  final int? servicesUp;
  final int? servicesTotal;
  final bool gatewayUp;
  final SystemHealth? health;

  /// Vai trò người dùng: menu theo [RoleAccess.menuFor] (null / không xác định = menu TENANT).
  final String? role;

  const AppSidebar({
    super.key,
    required this.currentLocation,
    this.unreadNotifications = 0,
    this.servicesUp,
    this.servicesTotal,
    this.gatewayUp = false,
    this.health,
    this.role,
  });

  (Color, String, String) get _soaStatus {
    if (servicesTotal == null) {
      return (AppColors.textMuted, 'Kiến trúc SOA', 'Chưa kiểm tra trạng thái');
    }
    if (!gatewayUp) {
      return (AppColors.error, 'API Gateway DOWN', 'Không kết nối được ${ApiConstants.gatewayLabel}');
    }
    final allUp = servicesUp == servicesTotal;
    return (
      allUp ? AppColors.success : AppColors.warning,
      allUp ? 'Kiến trúc SOA Active' : 'Hệ thống suy giảm',
      'Gateway ${ApiConstants.gatewayLabel} · $servicesUp/$servicesTotal service UP',
    );
  }

  Widget _menuTile(BuildContext context, RoleMenuItem item) {
    return _SidebarTile(
      item: item,
      active: _isActive(item.route),
      port: SoaServices.forRoute(item.route)?.portFor(health),
      badgeCount: item.route == RoleAccess.notifications && unreadNotifications > 0
          ? unreadNotifications
          : null,
      onTap: () {
        if (Scaffold.maybeOf(context)?.isDrawerOpen ?? false) {
          Navigator.of(context).pop();
        }
        context.go(item.route);
      },
    );
  }

  bool _isActive(String route) {
    if (route == RoleAccess.home) return currentLocation == RoleAccess.home;
    return currentLocation == route || currentLocation.startsWith('$route/');
  }

  @override
  Widget build(BuildContext context) {
    final (soaColor, soaTitle, soaSubtitle) = _soaStatus;
    return Container(
      width: AppSpacing.sidebarWidth,
      decoration: const BoxDecoration(
        color: AppColors.sidebarBackground,
        border: Border(right: BorderSide(color: AppColors.border)),
        boxShadow: AppSpacing.shadowLevel1,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // Brand Logo Header
          Container(
            height: AppSpacing.topBarHeight,
            padding: const EdgeInsets.symmetric(horizontal: AppSpacing.xl),
            decoration: const BoxDecoration(
              border: Border(bottom: BorderSide(color: AppColors.border)),
            ),
            child: Row(
              children: [
                Container(
                  width: 36,
                  height: 36,
                  decoration: BoxDecoration(
                    color: AppColors.primary,
                    borderRadius: BorderRadius.circular(AppSpacing.badgeRadius),
                  ),
                  child: const Icon(
                    Icons.apartment_rounded,
                    color: AppColors.surface,
                    size: 20,
                  ),
                ),
                const SizedBox(width: AppSpacing.md),
                Expanded(
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Nhatro Pro',
                        style: AppTypography.titleMd.copyWith(
                          color: AppColors.textHeadingStrong,
                        ),
                        overflow: TextOverflow.ellipsis,
                      ),
                      const Text(
                        'Enterprise SOA Platform',
                        style: AppTypography.captionSm,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),

          // Navigation Menu
          Expanded(
            child: ListView(
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.md,
                vertical: AppSpacing.lg,
              ),
              children: [
                for (final item in RoleAccess.menuFor(role)) _menuTile(context, item),
                const Padding(
                  padding: EdgeInsets.symmetric(
                    vertical: AppSpacing.md,
                    horizontal: AppSpacing.sm,
                  ),
                  child: Divider(color: AppColors.border, height: 1),
                ),
                for (final item in RoleAccess.accountMenu) _menuTile(context, item),
              ],
            ),
          ),

          // Footer SOA Architecture status
          Container(
            margin: const EdgeInsets.all(AppSpacing.md),
            padding: const EdgeInsets.all(AppSpacing.md),
            decoration: BoxDecoration(
              color: AppColors.background,
              borderRadius: BorderRadius.circular(AppSpacing.inputRadius),
              border: Border.all(color: AppColors.border),
            ),
            child: Row(
              children: [
                Container(
                  width: 8,
                  height: 8,
                  decoration: BoxDecoration(
                    color: soaColor,
                    shape: BoxShape.circle,
                  ),
                ),
                const SizedBox(width: AppSpacing.sm),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        soaTitle,
                        style: AppTypography.labelSm.copyWith(
                          color: AppColors.textPrimary,
                        ),
                      ),
                      Text(
                        soaSubtitle,
                        style: AppTypography.captionSm,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _SidebarTile extends StatefulWidget {
  final RoleMenuItem item;
  final int? port;
  final int? badgeCount;
  final bool active;
  final VoidCallback onTap;

  const _SidebarTile({
    required this.item,
    required this.port,
    required this.badgeCount,
    required this.active,
    required this.onTap,
  });

  @override
  State<_SidebarTile> createState() => _SidebarTileState();
}

class _SidebarTileState extends State<_SidebarTile> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final bg = widget.active
        ? AppColors.primaryLight
        : (_hovered ? AppColors.background : Colors.transparent);
    final fg = widget.active ? AppColors.primary : AppColors.textSecondary;
    final textColor = widget.active ? AppColors.primary : AppColors.textPrimary;

    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.xs),
      child: MouseRegion(
        onEnter: (_) => setState(() => _hovered = true),
        onExit: (_) => setState(() => _hovered = false),
        cursor: SystemMouseCursors.click,
        child: GestureDetector(
          onTap: widget.onTap,
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 140),
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.md,
              vertical: 10,
            ),
            decoration: BoxDecoration(
              color: bg,
              borderRadius: BorderRadius.circular(AppSpacing.inputRadius),
              border: widget.active
                  ? Border.all(color: AppColors.primaryBorder)
                  : null,
            ),
            child: Row(
              children: [
                Icon(widget.item.icon, size: 20, color: fg),
                const SizedBox(width: AppSpacing.md),
                Expanded(
                  child: Text(
                    widget.item.label,
                    style: AppTypography.bodyMedium.copyWith(
                      color: textColor,
                      fontWeight: widget.active ? FontWeight.w600 : FontWeight.w500,
                    ),
                  ),
                ),
                if (widget.badgeCount != null)
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                    decoration: BoxDecoration(
                      color: AppColors.error,
                      borderRadius: BorderRadius.circular(AppSpacing.pillRadius),
                    ),
                    child: Text(
                      '${widget.badgeCount}',
                      style: AppTypography.captionSm.copyWith(
                        color: AppColors.surface,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                if (widget.port != null) ...[
                  if (widget.badgeCount != null) const SizedBox(width: AppSpacing.xs),
                  Text(
                    ':${widget.port}',
                    style: AppTypography.captionSm.copyWith(
                      fontFamily: 'monospace',
                      color: widget.active ? AppColors.primary : AppColors.textMuted,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

