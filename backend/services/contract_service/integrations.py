"""
Gọi API sang service khác của Contract Service (không truy cập DB của họ — BR-14).

Luôn dùng JWT của chính người dùng đang thao tác; service đích tự áp phạm vi theo role.
Fail-closed: service đích không phản hồi -> 503 (DependencyUnavailable), KHÔNG mặc định cho phép.
Gọi HTTP trước khi mở transaction / khóa dòng để không giữ khóa trong lúc chờ mạng.
"""
import logging
from decimal import Decimal

from rest_framework.exceptions import APIException, ValidationError

from common import service_client as sc

logger = logging.getLogger(__name__)

# Trạng thái phòng (Property Service) chặn việc lập hợp đồng mới — BR-02.
BLOCKING_ROOM_STATUSES = ('MAINTENANCE', 'INACTIVE')
# Hóa đơn (Billing Service) còn nợ.
UNPAID_INVOICE_STATUSES = ('UNPAID', 'OVERDUE')


class Conflict(APIException):
    """HTTP 409: xung đột trạng thái / dữ liệu (phòng đã có hợp đồng, sai trạng thái, trùng thao tác...)."""
    status_code = 409
    default_detail = 'Xung đột dữ liệu.'
    default_code = 'conflict'


def verify_room_for_contract(user, room_id, require_rentable):
    """
    Phòng phải tồn tại trong phạm vi quản lý của người gọi (Property Service).
    require_rentable=True: nhà trọ đang mở, phòng không bảo trì / ngừng hoạt động (BR-02).
    Việc phòng đã có hợp đồng hay chưa do CHÍNH Contract Service quyết định (BR-01), không dựa vào
    trạng thái OCCUPIED/FULL bên Property vì trạng thái đó chưa được đồng bộ tự động.
    """
    info = sc.fetch_room_rentability(sc.auth_header_from_user(user), room_id)
    if info is None:
        raise ValidationError({'room_id': 'Phòng không tồn tại hoặc không thuộc phạm vi quản lý của bạn.'})
    if require_rentable:
        room_status = info.get('status')
        # status AVAILABLE nhưng can_rent=False nghĩa là nhà trọ không còn hoạt động.
        blocked = room_status in BLOCKING_ROOM_STATUSES or (
            room_status == 'AVAILABLE' and info.get('can_rent') is False)
        if blocked:
            raise Conflict(info.get('reason') or 'Phòng không đủ điều kiện cho thuê.')
    return info


def verify_tenant_for_contract(user, tenant_id):
    """Hồ sơ khách phải thuộc phạm vi của người gọi (Tenant Service /api/tenants/links/). Trả về dòng liên kết."""
    for link in sc.tenant_links_for_user(user):
        try:
            if int(link.get('tenant_id')) == int(tenant_id):
                return link
        except (TypeError, ValueError):
            continue
    raise ValidationError({'tenant_id': 'Khách thuê không tồn tại hoặc không thuộc phạm vi quản lý của bạn.'})


def outstanding_debt(user, contract_id):
    """Tổng tiền hóa đơn chưa thanh toán (UNPAID / OVERDUE) của hợp đồng, theo Billing Service."""
    invoices = sc.fetch_contract_invoices(sc.auth_header_from_user(user), contract_id)
    total = Decimal('0')
    for invoice in invoices:
        if invoice.get('status') in UNPAID_INVOICE_STATUSES:
            try:
                total += Decimal(str(invoice.get('amount_due', invoice.get('total_amount'))))
            except ArithmeticError:
                raise sc.DependencyUnavailable('Billing Service trả về số tiền hóa đơn không hợp lệ.')
    return total


# ---------------------------------------------------------------------------
# Đồng bộ trạng thái sang Property / Tenant (sau khi hợp đồng đã được lưu)
# ---------------------------------------------------------------------------
SYNCED, SKIPPED, FAILED = 'SYNCED', 'SKIPPED', 'FAILED'


def _result(state, detail=''):
    return {'status': state, 'detail': detail}


def _sync_room(user, contract, occupy):
    """
    occupy=True : AVAILABLE / RESERVED -> OCCUPIED.
    occupy=False: OCCUPIED / FULL -> AVAILABLE (khách đã rời và quyết toán xong).
    Phòng đang bảo trì / ngừng hoạt động hoặc đã đúng trạng thái thì không động vào (idempotent).
    """
    auth = sc.auth_header_from_user(user)
    info = sc.fetch_room_rentability(auth, contract.room_id)
    if info is None:
        return _result(FAILED, 'Phòng không còn trong phạm vi quản lý.')
    current = info.get('status')
    if occupy:
        if current in ('OCCUPIED', 'FULL'):
            return _result(SKIPPED, 'Phòng đã ở trạng thái có khách.')
        if current not in ('AVAILABLE', 'RESERVED'):
            return _result(SKIPPED, f'Phòng đang ở trạng thái {current}, giữ nguyên.')
        payload = {'status': 'OCCUPIED'}
    else:
        if current not in ('OCCUPIED', 'FULL'):
            return _result(SKIPPED, f'Phòng đang ở trạng thái {current}, giữ nguyên.')
        payload = {'status': 'AVAILABLE'}
    resp, name = sc.send_json('property', 'PATCH', f'/api/rooms/{int(contract.room_id)}/status/', auth, payload)
    if resp.status_code == 200:
        return _result(SYNCED, f'Phòng -> {payload["status"]}')
    return _result(FAILED, f'{name} từ chối cập nhật phòng (HTTP {resp.status_code}).')


def _sync_tenant(user, contract, occupy, other_running):
    """
    occupy=True : hồ sơ khách -> ACTIVE, gắn room_id của hợp đồng.
    occupy=False: hồ sơ khách -> MOVED_OUT, trừ khi khách còn hợp đồng khác đang chạy (other_running).
    """
    if not occupy and other_running:
        return _result(SKIPPED, 'Khách còn hợp đồng khác đang hiệu lực.')
    payload = {'status': 'ACTIVE', 'room_id': contract.room_id} if occupy else {'status': 'MOVED_OUT'}
    auth = sc.auth_header_from_user(user)
    resp, name = sc.send_json('tenant', 'PATCH', f'/api/tenants/{int(contract.tenant_id)}/', auth, payload)
    if resp.status_code == 200:
        return _result(SYNCED, f'Khách -> {payload["status"]}')
    return _result(FAILED, f'{name} từ chối cập nhật hồ sơ khách (HTTP {resp.status_code}).')


def sync_occupancy(user, contract, occupy, other_running=False, room_reused=False):
    """
    Đồng bộ phòng (Property) và khách (Tenant) theo hợp đồng. Hợp đồng là nguồn sự thật và đã được lưu:
    lỗi ở đây KHÔNG làm hỏng thao tác chính mà được báo lại trong phản hồi (`sync`) để chủ trọ chạy lại
    bằng POST /contracts/{id}/sync/. Mỗi bước độc lập và idempotent.
    """
    def room_step():
        if room_reused:
            return _result(SKIPPED, 'Phòng đang có hợp đồng khác, giữ nguyên trạng thái.')
        return _sync_room(user, contract, occupy)

    out = {}
    for key, step in (('room', room_step),
                      ('tenant', lambda: _sync_tenant(user, contract, occupy, other_running))):
        try:
            out[key] = step()
        except APIException as exc:
            out[key] = _result(FAILED, str(exc.detail))
        except Exception:  # không để lỗi bất ngờ ở service khác làm hỏng phản hồi của thao tác đã lưu
            logger.exception('Đồng bộ %s cho hợp đồng #%s thất bại', key, contract.pk)
            out[key] = _result(FAILED, 'Lỗi không xác định khi đồng bộ.')
    out['ok'] = all(v['status'] != FAILED for v in (out['room'], out['tenant']))
    return out
