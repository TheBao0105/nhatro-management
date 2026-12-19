import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import BillingPeriod, Invoice, InvoiceStatus, Notification, NotificationCategory

logger = logging.getLogger(__name__)


def invoice_notice(invoice, title, content, *, owner=False):
    ids = {invoice.recipient_id}
    if owner:
        ids.add(invoice.landlord_id)
    for uid in ids - {None}:
        Notification.objects.create(user_id=uid, room_id=invoice.room_id, category=NotificationCategory.INVOICE,
                                    reference_id=invoice.pk, title=title, content=content)


def mark_overdue(queryset):
    candidates = queryset.filter(status__in=['UNPAID', 'OVERDUE'], due_date__lt=timezone.localdate(),
                                 reminded_at__isnull=True)
    for pk in list(candidates.values_list('pk', flat=True)):
        with transaction.atomic():
            invoice = candidates.select_for_update().filter(pk=pk).first()
            if not invoice:
                continue
            invoice.status = InvoiceStatus.OVERDUE
            invoice.reminded_at = timezone.now()
            invoice.save(update_fields=['status', 'reminded_at', 'updated_at'])
            invoice_notice(invoice, 'Hóa đơn đã quá hạn',
                           f'{invoice.invoice_code} còn {invoice.amount_due:,.0f} đ, '
                           f'hạn {invoice.due_date:%d/%m/%Y}. Vui lòng kiểm tra mục Hóa đơn.', owner=True)


def dispatch():
    mark_overdue(Invoice.objects.all())
    if not settings.BILLING_EMAIL_ENABLED:
        return
    # Có thể chạy nhiều worker. Chỉ một worker được nhận gửi trong mỗi khoảng 15 phút.
    pending = Invoice.objects.filter(status='OVERDUE', emailed_at__isnull=True).exclude(
        reminder_email='').exclude(contract_id__in=BillingPeriod.objects.exclude(
            reservation='').values('contract_id')).filter(
                Q(email_claimed_at__isnull=True) |
                Q(email_claimed_at__lt=timezone.now() - timedelta(minutes=15)))
    for pk in list(pending.values_list('pk', flat=True)):
        claimed = timezone.now()
        if not pending.filter(pk=pk).update(email_claimed_at=claimed):
            continue
        current = Invoice.objects.filter(pk=pk, email_claimed_at=claimed, status='OVERDUE', emailed_at__isnull=True)
        invoice = current.first()
        if not invoice:
            continue
        try:
            sent = send_mail('Nhắc hạn thanh toán tiền trọ',
                             f'Hóa đơn kỳ {invoice.billing_month}/{invoice.billing_year} đã quá hạn '
                             f'từ ngày {invoice.due_date:%d/%m/%Y}. Vui lòng mở ứng dụng để kiểm tra. '
                             'Nếu đã chuyển khoản, vui lòng không chuyển lại và liên hệ chủ trọ.',
                             settings.DEFAULT_FROM_EMAIL, [invoice.reminder_email])
            if sent:
                current.update(emailed_at=timezone.now())
        except Exception as exc:
            logger.warning('Không gửi được email hóa đơn %s (%s)', pk, type(exc).__name__)
