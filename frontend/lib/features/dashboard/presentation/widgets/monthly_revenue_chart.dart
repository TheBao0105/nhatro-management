import 'package:flutter/material.dart';
import '../../../../core/constants/app_colors.dart';
import '../../../../core/theme/app_typography.dart';
import '../../../../core/utils/formatters.dart';
import '../../../../core/widgets/app_table.dart';
import '../../../../shared/models/app_models.dart';

class MonthlyRevenueChart extends StatelessWidget {
  final List<MonthlyRevenuePoint> points;

  const MonthlyRevenueChart({super.key, required this.points});

  @override
  Widget build(BuildContext context) {
    final maxVal = points.fold<double>(0, (max, p) => p.amountInMillions > max ? p.amountInMillions : max);

    return AppSurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('Doanh thu theo tháng', style: AppTypography.sectionTitle),
          const SizedBox(height: 4),
          const Text(
            'Tổng giá trị hóa đơn đã thanh toán theo ngày thanh toán · Triệu đồng',
            style: AppTypography.caption,
          ),
          const SizedBox(height: 24),
          SizedBox(
            height: 150,
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                for (int i = 0; i < points.length; i++)
                  Expanded(
                    child: _BarColumn(
                      point: points[i],
                      ratio: maxVal > 0 ? (points[i].amountInMillions / maxVal).clamp(0.0, 1.0).toDouble() : 0.0,
                      isLatest: i == points.length - 1,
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

class _BarColumn extends StatelessWidget {
  final MonthlyRevenuePoint point;
  final double ratio;
  final bool isLatest;

  const _BarColumn({
    required this.point,
    required this.ratio,
    required this.isLatest,
  });

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: '${point.monthLabel} · ${AppFormatters.currency(point.amountInMillions * 1000000)}',
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 3),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.end,
          children: [
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                point.amountInMillions > 0 && point.amountInMillions < 0.05
                    ? '<0.1'
                    : point.amountInMillions.toStringAsFixed(1),
                style: AppTypography.caption.copyWith(
                  fontSize: 11,
                  fontWeight: isLatest ? FontWeight.w700 : FontWeight.w500,
                  color: isLatest ? AppColors.primary : AppColors.textSecondary,
                ),
              ),
            ),
            const SizedBox(height: 6),
            Expanded(
              child: Align(
                alignment: Alignment.bottomCenter,
                child: FractionallySizedBox(
                  heightFactor: ratio,
                  widthFactor: 0.62,
                  child: Container(
                    decoration: BoxDecoration(
                      color: isLatest
                          ? AppColors.primary
                          : AppColors.primary.withValues(alpha: 0.22),
                      borderRadius: const BorderRadius.vertical(top: Radius.circular(6)),
                    ),
                  ),
                ),
              ),
            ),
            const SizedBox(height: 8),
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                point.monthLabel,
                style: AppTypography.captionMedium.copyWith(
                  color: isLatest ? AppColors.textPrimary : AppColors.textSecondary,
                  fontWeight: isLatest ? FontWeight.w700 : FontWeight.w500,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
