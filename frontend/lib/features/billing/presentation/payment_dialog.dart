import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/utils/formatters.dart';
import '../../../shared/models/app_models.dart';
import '../../../shared/services/api_client.dart';
import '../../../shared/services/app_data_repository.dart';

class InvoiceAction extends StatelessWidget {
  final InvoiceItem invoice;
  const InvoiceAction({super.key, required this.invoice});

  @override
  Widget build(BuildContext context) => IconButton(
    tooltip: invoice.outstanding ? 'Chi tiết và thanh toán VietQR' : 'Chi tiết hóa đơn',
    icon: Icon(invoice.outstanding ? Icons.qr_code_2 : Icons.receipt_long_outlined),
    onPressed: () {
      final repo = context.read<AppDataRepository>();
      showDialog<void>(
        context: context,
        builder: (_) => _InvoiceDialog(invoice: invoice, repo: repo),
      );
    },
  );
}

class _InvoiceDialog extends StatefulWidget {
  final InvoiceItem invoice;
  final AppDataRepository repo;
  const _InvoiceDialog({required this.invoice, required this.repo});

  @override
  State<_InvoiceDialog> createState() => _InvoiceDialogState();
}

class _InvoiceDialogState extends State<_InvoiceDialog> {
  Timer? timer;
  Map<String, dynamic>? payment;
  String? message;
  bool busy = false;
  bool closed = false;
  bool paid = false;

  @override
  void dispose() {
    timer?.cancel();
    super.dispose();
  }

  Future<void> load({bool refresh = false}) async {
    if (busy || closed) return;
    setState(() => busy = true);
    final item = widget.invoice;
    try {
      final result = await widget.repo.invoicePayment(item.id, refresh: refresh);
      if (!mounted) return;
      if (!refresh) {
        if (result['amount'] != item.amountDue) {
          closed = true;
          message = 'Số tiền đã thay đổi. Hãy mở lại hóa đơn.';
          await widget.repo.syncWithBackend();
          return;
        }
        payment = result;
        message = null;
        timer = Timer.periodic(const Duration(seconds: 6), (t) {
          if (t.tick > 100) {
            t.cancel();
            if (mounted) setState(() => message = 'Đã tạm dừng cập nhật. Chọn Kiểm tra để xem trạng thái.');
          } else {
            load(refresh: true);
          }
        });
      } else {
        paid = result['status'] == 'PAID';
        if (paid || result['status'] == 'CANCELLED' || result['payment_ref'] != payment?['reference']) {
          timer?.cancel();
          closed = true;
          payment = null;
          message = paid ? 'Đã thanh toán thành công.' : 'Hóa đơn đã thay đổi. Không chuyển tiền theo mã cũ.';
          await widget.repo.syncWithBackend();
        } else {
          message = 'Chưa nhận được xác nhận. Nếu đã chuyển tiền, vui lòng không chuyển lần nữa.';
        }
      }
    } on ApiException catch (error) {
      message = error.message;
    } catch (_) {
      message = 'Không thể lấy thông tin thanh toán. Vui lòng tải lại hóa đơn.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget line(String title, num value) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 4),
    child: Row(
      children: [
        Expanded(child: Text(title)),
        Text(AppFormatters.currency(value)),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    final i = widget.invoice;
    final p = payment;
    return AlertDialog(
      title: Text('Hóa đơn ${i.code}'),
      content: SizedBox(
        width: 410,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('${i.roomName} · ${i.billingMonth} · Hạn ${i.dueDate}'),
              const Divider(),
              line('Tiền phòng', i.roomFee),
              line('Điện · ${i.electricityNew - i.electricityOld} kWh', i.electricityCost),
              line('Nước · ${i.waterNew - i.waterOld} m³', i.waterCost),
              line('Dịch vụ khác', i.otherServiceCost),
              line('Tổng cộng', i.totalAmount),
              if (i.depositCredit > 0) line('Đã trừ từ cọc', i.depositCredit),
              if (i.outstanding && !closed) line('Cần thanh toán', i.amountDue),
              if (i.status == 'PAID')
                Text(switch (i.paymentMethod) {
                  'SEPAY' => 'Đã nhận chuyển khoản qua SePay',
                  'DEPOSIT' => 'Đã thanh toán bằng tiền cọc',
                  _ => 'Đã thanh toán',
                }),
              if (i.status == 'CANCELLED') const Text('Hóa đơn đã hủy'),
              if (p != null) ...[
                const Divider(),
                if (p['qr'] is String)
                  Center(
                    child: Image.memory(
                      base64Decode(p['qr'] as String),
                      width: 240,
                      errorBuilder: (_, error, stack) =>
                          const Text('Không tải được QR. Xem thông tin bên dưới.'),
                    ),
                  ),
                SelectableText('${p['bank']} · ${p['account']}\n${p['holder']}'),
                const SizedBox(height: 8),
                const Text('Nội dung chuyển khoản'),
                SelectableText('${p['description']}', style: const TextStyle(fontWeight: FontWeight.bold)),
                const Text('Kiểm tra người nhận và chuyển đúng số tiền, giữ nguyên nội dung.'),
              ],
              if (message != null)
                Padding(
                  padding: const EdgeInsets.only(top: 12),
                  child: Text(
                    message!,
                    style: TextStyle(color: paid ? Colors.green.shade800 : Colors.deepOrange.shade800),
                  ),
                ),
              if (busy) const LinearProgressIndicator(),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Đóng')),
        if (i.outstanding && !closed)
          FilledButton(
            onPressed: busy ? null : () => load(refresh: p != null),
            child: Text(p == null ? 'Thanh toán VietQR' : 'Kiểm tra'),
          ),
      ],
    );
  }
}
