"""Giữ nguyên số nợ trong khoảng từ đọc số dư tới khi Contract commit quyết toán."""
import logging
from contextlib import contextmanager
from decimal import Decimal
from time import monotonic
from uuid import uuid4

from django.conf import settings
from django.core import signing
from django.db import transaction
from rest_framework.exceptions import APIException

from common.auth import get_user_id
from common.service_client import DependencyUnavailable, auth_header_from_user, send_json
from .integrations import Conflict
from .models import Contract, ContractStatus

logger = logging.getLogger(__name__)


def command(user, contract, action, **params):
    payload = dict(actor=get_user_id(user), contract=contract.pk, owner=contract.landlord_id,
                   action=action, **params)
    signed = signing.dumps(payload, key=settings.JWT_SIGNING_KEY, salt='billing.settlement.v1')
    response, _ = send_json('billing', 'POST', '/api/billing/settlement/',
                            auth_header_from_user(user), {'command': signed})
    if response.status_code == 409:
        raise Conflict('Kỳ thu đang được đối soát hoặc đã chốt. Kiểm tra đồng bộ hóa đơn.')
    if response.status_code == 200:
        try:
            data = response.json()
            if data.get('ok') is True:
                return data
        except (ValueError, AttributeError):
            pass
    raise DependencyUnavailable('Billing không xác nhận đối soát. Kiểm tra lại trước khi quyết toán.')


@contextmanager
def reserve(user, contract, enabled=True):
    if not enabled:
        with transaction.atomic():
            yield Contract.objects.select_for_update().get(pk=contract.pk), None
        return
    started = monotonic()
    token = uuid4().hex
    try:
        snapshot = command(user, contract, 'reserve', token=token)
        if snapshot.get('stale_token'):
            # Phiên trước có thể đã commit nhưng chưa gửi finish. Không tự mở lại khi đã chốt.
            with transaction.atomic():
                current = Contract.objects.select_for_update().get(pk=contract.pk)
                if current.status == ContractStatus.TERMINATED:
                    raise Conflict('Đã quyết toán, hãy đồng bộ lại hợp đồng.')
            command(user, contract, 'release', token=snapshot['stale_token'])
            snapshot = command(user, contract, 'reserve', token=token)
        try:
            balance = Decimal(snapshot['balance'])
            if not balance.is_finite() or balance < 0:
                raise ValueError
        except (KeyError, ArithmeticError, TypeError, ValueError):
            raise DependencyUnavailable('Billing trả số dư không hợp lệ.')
        with transaction.atomic():
            locked = Contract.objects.select_for_update().get(pk=contract.pk)
            # Một phiên chưa lấy được khóa trong 60 giây không thể ghi sau khi bị thu hồi.
            if monotonic() - started >= 60:
                raise Conflict('Phiên đối soát hết hạn, vui lòng thực hiện lại.')
            yield locked, balance
    finally:
        # Giao dịch chờ hoặc rollback phải mở lại thanh toán. Khi đã chốt, chỉ finish được mở khóa.
        if not Contract.objects.filter(pk=contract.pk, status=ContractStatus.TERMINATED).exists():
            try:
                command(user, contract, 'release', token=token)
            except APIException:
                logger.error('Cần kiểm tra khóa đối soát cho hợp đồng %s', contract.pk)


def finish(user, contract):
    try:
        command(user, contract, 'finish', offset=str(contract.deposit_totals()['offset']))
        return {'status': 'SYNCED', 'detail': 'Đã chốt đối soát hóa đơn.'}
    except APIException as exc:
        return {'status': 'FAILED', 'detail': str(exc.detail)}
