"""Đối soát hóa đơn với sổ cọc. Chỉ Contract Service được gửi lệnh đã ký."""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from common.auth import IsManagerRole, get_user_id, is_admin
from .models import BillingPeriod, Invoice
from .reminders import invoice_notice


@api_view(['POST'])
@permission_classes([IsAuthenticated, IsManagerRole])
@transaction.atomic
def settlement(request):
    if not isinstance(request.data, dict) or not isinstance(request.data.get('command'), str):
        raise PermissionDenied()
    try:
        payload = signing.loads(request.data['command'], key=settings.JWT_SIGNING_KEY,
                                salt='billing.settlement.v1', max_age=60)
    except (KeyError, TypeError, ValueError, signing.BadSignature):
        raise PermissionDenied()
    if payload['actor'] != get_user_id(request.user):
        raise PermissionDenied()
    cid, owner = payload['contract'], payload['owner']
    if not is_admin(request.user) and get_user_id(request.user) != owner:
        raise PermissionDenied()
    period, _ = BillingPeriod.objects.select_for_update().get_or_create(contract_id=cid)
    action = payload['action']
    if action == 'release':
        if period.reservation == payload['token']:
            period.reservation = ''
            period.reserved_at = None
            period.save()
        return Response({'ok': True})
    if period.closed:
        if action == 'finish':
            return Response({'ok': True})
        return Response({'error': 'Hợp đồng đã quyết toán.'}, status=409)
    invoices = list(Invoice.objects.select_for_update().filter(
        contract_id=cid, status__in=['UNPAID', 'OVERDUE']).order_by('due_date', 'pk'))
    if any(i.landlord_id != owner for i in invoices):
        raise ValidationError('Có hóa đơn không khớp chủ hợp đồng. Cần đối soát.')
    if action == 'reserve':
        if period.reservation and period.reservation != payload['token']:
            # Chỉ Contract mới được thu hồi phiên cũ sau khi khóa và đọc lại hợp đồng.
            if period.reserved_at and timezone.now() - period.reserved_at > timedelta(minutes=5):
                return Response({'ok': True, 'stale_token': period.reservation})
            return Response({'error': 'Đang có phiên quyết toán. Kiểm tra đồng bộ Billing.'}, status=409)
        period.reservation = payload['token']
        period.reserved_at = timezone.now()
        period.save()
        return Response({'ok': True, 'balance': str(sum(i.amount_due for i in invoices))})
    if action != 'finish' or not period.reservation:
        return Response({'error': 'Không có kỳ đối soát đang mở.'}, status=409)
    # Cấn trừ hóa đơn đến hạn sớm nhất trước. Phần cọc còn lại dành cho phụ phí của hợp đồng.
    credit = Decimal(payload['offset'])
    for invoice in invoices:
        if credit <= 0:
            break
        applied = min(credit, invoice.amount_due)
        invoice.deposit_credit += applied
        credit -= applied
        invoice.payment_ref = None
        if invoice.amount_due == 0:
            invoice.paid_at = timezone.now()
            invoice.status = 'PAID'
            invoice.payment_method = 'DEPOSIT'
        invoice.save()
        invoice_notice(invoice, 'Đã cấn trừ tiền cọc',
                       f'{invoice.invoice_code} trừ {applied:,.0f} đ từ cọc, còn {invoice.amount_due:,.0f} đ.',
                       owner=True)
    period.closed = True
    period.reservation = ''
    period.reserved_at = None
    period.save()
    return Response({'ok': True})
