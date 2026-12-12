"""
Quy tắc nghiệp vụ THUẦN của Contract Service (không import Django) để dễ kiểm thử.

Tham chiếu SRS: BR-03 (dữ liệu hợp đồng), BR-09 (tiền cọc khi chấm dứt), BR-15 (tính theo ngày ở),
BR-18 (hợp đồng quá hạn), FR-13 (theo dõi quá hạn / sắp hết hạn).
"""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal('0.00')
CENT = Decimal('0.01')

# Trạng thái hạn hợp đồng (chỉ có nghĩa với hợp đồng đang chạy: ACTIVE / EXTENDED)
EXPIRY_OVERDUE = 'OVERDUE'
EXPIRY_SOON = 'EXPIRING_SOON'
EXPIRY_OK = 'OK'

# Trạng thái tiền cọc
DEPOSIT_NONE = 'NONE'          # hợp đồng không yêu cầu cọc
DEPOSIT_UNPAID = 'UNPAID'      # yêu cầu cọc nhưng chưa thu
DEPOSIT_PARTIAL = 'PARTIAL'    # đã thu một phần
DEPOSIT_HELD = 'HELD'          # đã thu đủ, đang giữ
DEPOSIT_SETTLED = 'SETTLED'    # đã quyết toán (không còn cọc đang giữ)


def money(value):
    """Chuẩn hóa về Decimal 2 chữ số thập phân (làm tròn half-up)."""
    return Decimal(str(value if value not in (None, '') else 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def expiry_info(end_date, today, expiring_days, running=True):
    """
    Thông tin theo dõi thời hạn (FR-13, BR-18).
    - days_remaining: số ngày còn lại tới end_date (âm nếu đã qua).
    - Hợp đồng đã qua end_date nhưng vẫn đang chạy -> OVERDUE (KHÔNG tự kết thúc, BR-18).
    Hợp đồng không còn chạy (nháp / đang quyết toán / đã kết thúc) -> expiry_state = None.
    """
    days_remaining = (end_date - today).days
    info = {'days_remaining': days_remaining, 'is_overdue': False, 'overdue_days': 0, 'expiry_state': None}
    if not running:
        return info
    if days_remaining < 0:
        info.update(is_overdue=True, overdue_days=-days_remaining, expiry_state=EXPIRY_OVERDUE)
    elif days_remaining <= expiring_days:
        info['expiry_state'] = EXPIRY_SOON
    else:
        info['expiry_state'] = EXPIRY_OK
    return info


def final_period(start_date, departure_date):
    """
    Kỳ tính tiền cuối khi trả phòng (BR-15): ngày nhận phòng được tính, ngày trả phòng KHÔNG tính.
    Trả về (period_start, billable_days). Kỳ là tháng dương lịch chứa ngày rời.
    """
    period_start = max(start_date, departure_date.replace(day=1))
    return period_start, max((departure_date - period_start).days, 0)


def deposit_totals(entries):
    """
    entries: iterable các cặp (entry_type, amount). Trả về dict received/offset/refunded/balance.
    balance = đã thu − đã khấu trừ − đã hoàn  (tiền cọc đang giữ).
    """
    received = offset = refunded = ZERO
    for entry_type, amount in entries:
        amount = money(amount)
        if entry_type == 'RECEIPT':
            received += amount
        elif entry_type == 'OFFSET':
            offset += amount
        elif entry_type == 'REFUND':
            refunded += amount
    return {'received': received, 'offset': offset, 'refunded': refunded,
            'balance': received - offset - refunded}


def deposit_status(required, totals):
    """Trạng thái tiền cọc của một hợp đồng."""
    required = money(required)
    if totals['offset'] > 0 or totals['refunded'] > 0:
        return DEPOSIT_SETTLED if totals['balance'] <= 0 else DEPOSIT_HELD
    if totals['received'] <= 0:
        return DEPOSIT_NONE if required <= 0 else DEPOSIT_UNPAID
    if totals['received'] < required:
        return DEPOSIT_PARTIAL
    return DEPOSIT_HELD


def plan_settlement(deposit_balance, total_charges):
    """
    Quyết toán khi chấm dứt (BR-09): cọc được trừ vào các khoản còn nợ;
    dư thì hoàn lại cho khách, thiếu thì thu thêm.
        offset    = min(cọc đang giữ, tổng khoản phải trả)
        refund    = cọc đang giữ − offset
        extra_due = tổng khoản phải trả − offset   (> 0 nghĩa là khách còn nợ)
    """
    balance = max(money(deposit_balance), ZERO)
    charges = max(money(total_charges), ZERO)
    offset = min(balance, charges)
    return {'offset': offset, 'refund': balance - offset, 'extra_due': charges - offset,
            'deposit_balance': balance, 'total_charges': charges}


def next_extension_rent_start(old_end_date):
    """Giá mới của lần gia hạn chỉ được áp dụng từ ngày sau khi hết hạn cũ (không sửa giá hồi tố)."""
    return old_end_date + timedelta(days=1)
