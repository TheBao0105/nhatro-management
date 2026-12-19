"""VietQR cho từng chủ trọ và đối soát giao dịch vào qua SePay."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from decimal import Decimal

import requests
from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework.exceptions import ValidationError

from common.service_client import DependencyUnavailable
from .models import BankTransfer, BillingPeriod, Invoice, Notification
from .reminders import invoice_notice


def local_config_path(landlord_id):
    filename = f'.env.sepay.{int(landlord_id)}.json'
    path = settings.BASE_DIR / 'local' / 'sepay' / filename
    legacy = settings.BASE_DIR / filename
    return legacy if not path.exists() and legacy.is_file() else path


def valid_account(values):
    return (isinstance(values, dict)
            and all(isinstance(values.get(key), str) and values[key].strip()
                    and values[key].isprintable() for key in ('bank', 'account', 'holder', 'secret'))
            and len(values['secret']) >= 16
            and bool(re.fullmatch(r'[A-Za-z0-9]{1,19}', values['account'])))


def account_for(landlord_id):
    if not landlord_id or landlord_id < 1:
        return None
    prefix = f'SEPAY_{landlord_id}_'
    values = {key.lower(): os.getenv(prefix + key, '').strip()
              for key in ('BANK', 'ACCOUNT', 'HOLDER', 'SECRET')}
    # Never mix a partial environment configuration with a different bank account.
    if not any(values.values()):
        try:
            values = json.loads(local_config_path(landlord_id).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
    return values if valid_account(values) else None


def lock_period(contract_id, *, issuing=False):
    if contract_id:
        period, _ = BillingPeriod.objects.select_for_update().get_or_create(contract_id=contract_id)
        if period.reservation or (issuing and period.closed):
            raise ValidationError('Hợp đồng đang đối soát hoặc đã khóa kỳ thu.')


def checkout(invoice):
    account = account_for(invoice.landlord_id)
    if not account:
        raise DependencyUnavailable('Chủ trọ chưa cấu hình tài khoản nhận tiền SePay.')
    with transaction.atomic():
        lock_period(invoice.contract_id)
        current = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if (current.landlord_id, current.contract_id, current.tenant_id) != (
                invoice.landlord_id, invoice.contract_id, invoice.tenant_id):
            raise ValidationError('Thông tin hóa đơn đã thay đổi. Hãy tải lại.')
        amount = current.amount_due
        if amount <= 0 or amount != amount.to_integral_value():
            raise ValidationError('Hóa đơn không còn nợ hoặc số tiền không phải số nguyên VNĐ.')
        if not current.payment_ref:
            current.payment_ref = 'NTR' + secrets.token_hex(8).upper()
            current.save(update_fields=['payment_ref'])
        ref = current.payment_ref
    # Chỉ gửi dữ liệu chuyển khoản tới dịch vụ QR. Không gửi JWT, email hoặc khóa webhook.
    params = dict(acc=account['account'], bank=account['bank'], amount=int(amount),
                  des='SEVQR ' + ref, template='compact')
    image = None
    try:
        r = requests.get('https://vietqr.app/img', params=params, timeout=(2, 4))
        if r.ok and r.headers.get('Content-Type', '').startswith('image/') and len(r.content) <= 1000000:
            image = base64.b64encode(r.content).decode('ascii')
    except requests.RequestException:
        pass  # Vẫn hiển thị thông tin chuyển khoản thủ công.
    if (not Invoice.objects.filter(pk=current.pk, payment_ref=ref, landlord_id=current.landlord_id,
                                   total_amount=current.total_amount, deposit_credit=current.deposit_credit,
                                   status__in=['UNPAID', 'OVERDUE']).exists()
            or account_for(current.landlord_id) != account
            or BillingPeriod.objects.filter(contract_id=current.contract_id).exclude(reservation='').exists()):
        raise ValidationError('Hóa đơn đã thay đổi hoặc đang đối soát. Hãy tải lại trước khi chuyển tiền.')
    return dict(bank=account['bank'], account=account['account'], holder=account['holder'],
                amount=int(amount), description=params['des'], qr=image, reference=ref)


def verified(request, secret):
    timestamp = request.headers.get('X-SePay-Timestamp', '')
    signature = request.headers.get('X-SePay-Signature', '')
    if not re.fullmatch('[0-9]{10}', timestamp) or abs(time.time() - int(timestamp)) > 300:
        return False
    message = timestamp.encode('ascii') + b'.' + request.body
    expected = 'sha256=' + hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


@csrf_exempt
@require_POST
def sepay_webhook(request, landlord_id):
    account = account_for(landlord_id)
    if not account or not verified(request, account['secret']):
        return JsonResponse({'success': False}, status=401)
    try:
        data = json.loads(request.body, parse_float=Decimal)
        if not isinstance(data, dict):
            raise ValueError
        event_id = str(data['id'])
        amount = Decimal(str(data['transferAmount']))
        if (not re.fullmatch('[0-9]{1,32}', event_id) or not amount.is_finite()
                or not 0 < amount < 10**18 or amount != amount.to_integral_value()):
            raise ValueError
    except (KeyError, ValueError, ArithmeticError):
        return JsonResponse({'success': False}, status=400)
    # SePay "Gửi thử" có thể dùng ID 0 và tài khoản mẫu. Không ghi sổ
    # kể cả khi nội dung và số tiền tình cờ khớp một hóa đơn thật.
    if int(event_id) == 0 or data.get('transferType') != 'in':
        return JsonResponse({'success': True})
    if (str(data.get('accountNumber')) != account['account']
            or str(data.get('gateway')).casefold() != account['bank'].casefold()):
        return JsonResponse({'success': False}, status=400)
    refs = re.findall(r'NTR[A-F0-9]{16}(?![A-F0-9])', str(data.get('content', '')).upper())
    ref = refs[0] if len(refs) == 1 else ''
    with transaction.atomic():
        query = Invoice.objects.filter(landlord_id=landlord_id, payment_ref=ref)
        candidate = query.first() if ref else None
        if candidate and candidate.contract_id:
            period, _ = BillingPeriod.objects.select_for_update().get_or_create(contract_id=candidate.contract_id)
            if period.reservation:
                # SePay sẽ gửi lại sau khi Contract chốt số tiền cấn trừ.
                return JsonResponse({'success': False}, status=503)
        invoice = query.select_for_update().first() if candidate else None
        outcome = 'UNMATCHED'
        if invoice:
            if invoice.amount_due <= 0:
                outcome = 'CLOSED'
            elif invoice.amount_due != amount:
                outcome = 'AMOUNT_MISMATCH'
            else:
                outcome = 'CONFIRMED'
        transfer, created = BankTransfer.objects.get_or_create(
            event_id=event_id, defaults=dict(landlord_id=landlord_id, invoice=invoice,
                                             reference=ref, amount=amount, outcome=outcome))
        if not created:
            same = (transfer.landlord_id, transfer.reference, transfer.amount) == (landlord_id, ref, amount)
            return JsonResponse({'success': same}, status=200 if same else 409)
        if outcome == 'CONFIRMED':
            invoice.status = 'PAID'
            invoice.payment_method = 'SEPAY'
            invoice.paid_at = timezone.now()
            invoice.save(update_fields=['status', 'payment_method', 'paid_at', 'updated_at'])
            invoice_notice(invoice, 'Đã nhận chuyển khoản',
                           f'{invoice.invoice_code} đã nhận {amount:,.0f} đ qua SePay. Mã GD {event_id}.', owner=True)
        else:
            Notification.objects.create(user_id=landlord_id, category='INVOICE',
                                        room_id=invoice.room_id if invoice else None,
                                        reference_id=invoice.pk if invoice else None,
                                        title='Cần đối soát chuyển khoản',
                                        content=f'SePay #{event_id} · {amount:,.0f} đ · {ref or "Thiếu mã"} '
                                                f'({outcome}). Chưa tự động ghi nhận thanh toán.')
    return JsonResponse({'success': True})
