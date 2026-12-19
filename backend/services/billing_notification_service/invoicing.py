from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import get_random_string
from rest_framework.exceptions import ValidationError

from common.auth import get_user_id, is_admin
from common.service_client import auth_header_from_user, fetch_detail, room_accessible

from .models import Invoice
from .payments import lock_period
from .reminders import invoice_notice, mark_overdue


def billing_contacts(user, invoice):
    auth = auth_header_from_user(user)
    contract = fetch_detail('contract', 'contracts', auth, invoice.contract_id)
    if contract.get('status') not in ('ACTIVE', 'EXTENDED', 'TERMINATING'):
        raise ValidationError('Chỉ lập hóa đơn cho hợp đồng đang thuê hoặc đang quyết toán.')
    owner = contract.get('landlord_id')
    if not owner or (not is_admin(user) and owner != get_user_id(user)):
        raise ValidationError('Không xác định được chủ hợp đồng.')
    if (invoice.room_id, invoice.tenant_id) != (contract.get('room_id'), contract.get('tenant_id')):
        raise ValidationError('Phòng và người thuê phải khớp hợp đồng.')
    if not room_accessible(auth, invoice.room_id):
        raise ValidationError('Không truy cập được phòng của hợp đồng.')
    tenant = fetch_detail('tenant', 'tenants', auth, invoice.tenant_id)
    if tenant.get('landlord_id') != owner:
        raise ValidationError('Người thuê và hợp đồng không cùng chủ quản lý.')
    start = date.fromisoformat(contract['start_date'])
    end = date.fromisoformat(contract.get('terminated_at') or contract['end_date'])
    period = date(invoice.billing_year, invoice.billing_month, 1)
    if not start.replace(day=1) <= period <= end:
        raise ValidationError('Kỳ thu nằm ngoài thời gian thuê.')
    day = max(start, period).isoformat()
    rate = next((t['monthly_rent'] for t in contract.get('terms', [])
                 if t['effective_from'] <= day and (not t['effective_to'] or day <= t['effective_to'])),
                contract['rental_price'])
    if invoice.room_fee != Decimal(str(rate)):
        raise ValidationError(f'Tiền phòng theo hợp đồng đầu kỳ là {rate} đ. Hãy tải lại hợp đồng.')
    return owner, tenant.get('user_id'), tenant.get('email') or ''


def save_invoice(user, serializer):
    old = serializer.instance
    data = serializer.validated_data
    if old:
        for field in ('contract_id', 'tenant_id', 'room_id', 'invoice_code', 'billing_month', 'billing_year'):
            if field in data and data[field] != getattr(old, field):
                raise ValidationError('Không đổi mã, liên kết hoặc kỳ thu. Hãy hủy và lập hóa đơn mới.')
        for key, value in data.items():
            setattr(old, key, value)
        invoice = old
    else:
        invoice = Invoice(**data)
        if not invoice.invoice_code:
            invoice.invoice_code = 'HDN' + get_random_string(10, '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ')
    invoice.electricity_cost = invoice.water_cost = Decimal(0)
    invoice.calculate()
    if (not 0 < invoice.total_amount < 10**10 or
            any(v != v.to_integral_value() for v in (invoice.total_amount, invoice.room_fee,
                invoice.electricity_cost, invoice.water_cost, invoice.other_service_cost))):
        raise ValidationError('Các khoản phải là số nguyên VNĐ và tổng từ 1 đến 9.999.999.999 đ.')
    invoice.landlord_id, invoice.recipient_id, invoice.reminder_email = billing_contacts(user, invoice)
    with transaction.atomic():
        lock_period(invoice.contract_id, issuing=True)
        if old:
            locked = Invoice.objects.select_for_update().get(pk=old.pk)
            if locked.status not in ('UNPAID', 'OVERDUE') or locked.updated_at != old.updated_at:
                raise ValidationError('Hóa đơn đã thay đổi, vui lòng tải lại.')
            if locked.payment_ref or locked.deposit_credit:
                raise ValidationError('Hóa đơn đã phát hành mã chuyển khoản hoặc cấn trừ cọc, không thể sửa.')
        duplicate = Invoice.objects.filter(contract_id=invoice.contract_id, billing_year=invoice.billing_year,
                                           billing_month=invoice.billing_month).exclude(status='CANCELLED')
        if duplicate.exclude(pk=invoice.pk).exists():
            raise ValidationError('Hợp đồng đã có hóa đơn trong kỳ thu này.')
        invoice.status = 'UNPAID'
        invoice.reminded_at = invoice.emailed_at = invoice.email_claimed_at = None
        invoice.save()
        serializer.instance = invoice
        invoice_notice(invoice, 'Cập nhật hóa đơn' if old else 'Hóa đơn mới',
                       f'{invoice.invoice_code} · {invoice.billing_month}/{invoice.billing_year} · '
                       f'{invoice.total_amount:,.0f} đ · hạn {invoice.due_date:%d/%m/%Y}.')
        if invoice.due_date < timezone.localdate():
            mark_overdue(Invoice.objects.filter(pk=invoice.pk))
            invoice.refresh_from_db()
