from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.utils.crypto import get_random_string
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from common.auth import IsManagerRole, get_user_id, is_admin, is_landlord
from common.service_client import own_tenant_ids
from common.sprint import SprintFeatureLock
from . import billing, integrations, rules
from .integrations import Conflict
from .models import (Contract, ContractEvent, ContractEventType, ContractStatus, ContractTerm, DepositEntry,
                     DepositEntryType, OCCUPYING_STATUSES)
from .serializers import (ChargesQuerySerializer, ContractEventSerializer, ContractSerializer,
                          DepositEntrySerializer, DepositReceiptSerializer, ExtendSerializer, SettleSerializer,
                          TerminateSerializer, deposit_summary, expiring_days)

TRUE_VALUES = ('1', 'true', 'yes')
ORDERINGS = ('end_date', '-end_date', 'start_date', '-start_date', 'created_at', '-created_at')


def scoped_contracts(user):
    """
    - ADMIN         : toàn bộ
    - LANDLORD      : hợp đồng do mình lập (landlord_id = user_id trong JWT)
    - TENANT (và STAFF legacy): hợp đồng có tenant_id thuộc hồ sơ người thuê gắn với user_id của mình.
      Contract.tenant_id là ID hồ sơ ở Tenant Service (KHÔNG phải user_id) -> tra qua
      Tenant Service /api/tenants/links/ bằng JWT của người dùng; lỗi -> 503 (không trả dữ liệu).
    """
    queryset = Contract.objects.all()
    if is_admin(user):
        return queryset
    if is_landlord(user):
        return queryset.filter(landlord_id=get_user_id(user))
    return queryset.filter(tenant_id__in=own_tenant_ids(user))


def _generate_contract_number():
    return f"HD{timezone.now():%Y%m%d}-{get_random_string(6, '0123456789ABCDEFGHJKLMNPQRSTUVWXYZ')}"


def _vnd(amount):
    return f"{rules.money(amount):,.0f}".replace(',', '.') + 'đ'


def _dmy(value):
    return f'{value:%d/%m/%Y}'


def _integrity_conflict(room_id):
    """Lỗi ràng buộc DB (hai request đồng thời): phân biệt trùng phòng với lỗi khác."""
    if Contract.objects.filter(room_id=room_id, status__in=OCCUPYING_STATUSES).exists():
        return Conflict('Phòng này đang có hợp đồng hiệu lực.')
    return Conflict('Không lưu được hợp đồng do xung đột dữ liệu (trùng mã hợp đồng?). Vui lòng thử lại.')


class ContractViewSet(viewsets.ModelViewSet):
    """
    SERVICE 4 — CONTRACT SERVICE

    Xem / theo dõi (mọi vai trò trong phạm vi dữ liệu của mình):
    - GET  /contracts/                 danh sách. Lọc: ?status= (ALL, ACTIVE_ALL, OCCUPYING hoặc 1 trạng thái),
                                       ?room_id=, ?tenant_id=, ?search= (mã hợp đồng), ?overdue=true,
                                       ?expiring_within=<ngày>, ?ended_with_debt=true, ?ordering=
    - GET  /contracts/{id}/            chi tiết (kèm hạn, giá đang áp dụng, lịch sử giá, tóm tắt tiền cọc)
    - GET  /contracts/{id}/history/    lịch sử thay đổi
    - GET  /contracts/{id}/deposits/   sổ cái tiền cọc + tóm tắt
    - GET  /contracts/expiring/        hợp đồng sắp hết hạn (?days=, mặc định CONTRACT_EXPIRING_DAYS = 30)
    - GET  /contracts/summary/         thống kê (Dashboard qua Gateway)

    Quản lý (ADMIN / LANDLORD):
    - POST /contracts/                 tạo hợp đồng (DRAFT hoặc ACTIVE)
    - PATCH/PUT /contracts/{id}/       sửa (nháp: mọi trường; đang hiệu lực: chỉ điều khoản, file, ngày thu tiền)
    - DELETE /contracts/{id}/          chỉ xóa hợp đồng nháp chưa phát sinh giao dịch
    - POST /contracts/{id}/activate/   DRAFT -> ACTIVE
    - POST /contracts/{id}/extend/     gia hạn (alias: /renew/); có thể đổi giá từ ngày sau hạn cũ
    - POST /contracts/{id}/deposits/   ghi nhận thu tiền cọc (hỗ trợ operation_id / Idempotency-Key)
    - POST /contracts/{id}/terminate/  khách đã rời phòng -> TERMINATING (phòng vẫn bị giữ)
    - GET  /contracts/{id}/settlement-preview/   xem trước quyết toán (cọc, công nợ, hoàn / thu thêm)
    - POST /contracts/{id}/settle/     quyết toán -> TERMINATED, trừ cọc, hoàn cọc; còn nợ thì chỉ kết thúc
                                       được khi end_with_debt=true kèm lý do
    """
    serializer_class = ContractSerializer
    # D3: danh sách action còn bị khóa theo Sprint. Contract đã mở toàn bộ; thêm tên action vào đây để khóa lại.
    sprint_locked_actions = ()
    READ_ACTIONS = ('list', 'retrieve', 'history', 'summary', 'expiring')

    def get_permissions(self):
        read_only = self.action in self.READ_ACTIONS or (
            self.action == 'deposits' and self.request.method == 'GET')
        if read_only:
            return [permissions.IsAuthenticated(), SprintFeatureLock()]
        return [permissions.IsAuthenticated(), IsManagerRole(), SprintFeatureLock()]

    # ------------------------------------------------------------------ truy vấn
    @staticmethod
    def _with_children(queryset):
        return queryset.prefetch_related('terms', 'deposit_entries')

    def _int_param(self, name):
        raw = self.request.query_params.get(name)
        if raw in (None, ''):
            return None
        try:
            return int(raw)
        except ValueError:
            raise ValidationError({name: 'Phải là số nguyên.'})

    def get_queryset(self):
        queryset = self._with_children(scoped_contracts(self.request.user))
        params = self.request.query_params
        today = timezone.localdate()

        wanted = params.get('status')
        if wanted and wanted != 'ALL':
            if wanted == 'ACTIVE_ALL':
                queryset = queryset.filter(status__in=Contract.ACTIVE_STATUSES)
            elif wanted == 'OCCUPYING':
                queryset = queryset.filter(status__in=OCCUPYING_STATUSES)
            else:
                queryset = queryset.filter(status=wanted)
        for field in ('room_id', 'tenant_id'):
            value = self._int_param(field)
            if value is not None:
                queryset = queryset.filter(**{field: value})
        if params.get('search'):
            queryset = queryset.filter(contract_number__icontains=params['search'].strip())
        if params.get('overdue', '').lower() in TRUE_VALUES:
            queryset = queryset.filter(status__in=Contract.ACTIVE_STATUSES, end_date__lt=today)
        within = self._int_param('expiring_within')
        if within is not None:
            queryset = queryset.filter(status__in=Contract.ACTIVE_STATUSES, end_date__gte=today,
                                       end_date__lte=today + timedelta(days=max(within, 0)))
        if params.get('ended_with_debt', '').lower() in TRUE_VALUES:
            queryset = queryset.filter(ended_with_debt=True)
        if params.get('ordering') in ORDERINGS:
            queryset = queryset.order_by(params['ordering'], '-id')
        return queryset

    # ------------------------------------------------------------------ tiện ích nội bộ
    def _log(self, contract, event_type, **kwargs):
        if kwargs.get('note'):
            kwargs['note'] = kwargs['note'][:255]
        ContractEvent.objects.create(
            contract=contract, event_type=event_type, actor_id=get_user_id(self.request.user), **kwargs)

    def _input(self, serializer_class):
        serializer = serializer_class(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def _fresh(self, pk, http_status=status.HTTP_200_OK, **extra):
        """Đọc lại hợp đồng (kèm lịch sử giá, sổ cọc) để trả về dữ liệu mới nhất."""
        contract = self._with_children(Contract.objects.all()).get(pk=pk)
        payload = dict(self.get_serializer(contract).data)
        payload.update(extra)
        return Response(payload, status=http_status)

    def _sync(self, contract, occupy):
        """Đồng bộ phòng / khách sang Property / Tenant SAU KHI giao dịch đã commit (không giữ khóa khi chờ mạng)."""
        other_running = Contract.objects.filter(
            tenant_id=contract.tenant_id, status__in=OCCUPYING_STATUSES).exclude(pk=contract.pk).exists()
        room_reused = not occupy and Contract.objects.filter(
            room_id=contract.room_id, status__in=OCCUPYING_STATUSES).exclude(pk=contract.pk).exists()
        result = integrations.sync_occupancy(self.request.user, contract, occupy, other_running, room_reused)
        if not occupy:
            result['billing'] = billing.finish(self.request.user, contract)
            result['ok'] = result['ok'] and result['billing']['status'] != 'FAILED'
        return result

    @staticmethod
    def _ensure_room_free(room_id, exclude_pk=None):
        """BR-01: mỗi phòng tối đa một hợp đồng chiếm phòng (ACTIVE / EXTENDED / TERMINATING)."""
        clash = Contract.objects.filter(room_id=room_id, status__in=OCCUPYING_STATUSES)
        if exclude_pk is not None:
            clash = clash.exclude(pk=exclude_pk)
        if clash.exists():
            raise Conflict('Phòng này đang có hợp đồng hiệu lực.')

    @staticmethod
    def _lock(contract):
        """Khóa dòng hợp đồng trong transaction: các thao tác tiền / trạng thái của cùng một hợp đồng chạy lần lượt (BR-09d)."""
        return Contract.objects.select_for_update().get(pk=contract.pk)

    @staticmethod
    def _landlord_for(user, tenant_link):
        if is_admin(user):
            landlord_id = tenant_link.get('landlord_id')
            if not landlord_id:
                raise ValidationError({'tenant_id': 'Hồ sơ khách chưa gắn với chủ trọ nào.'})
            return int(landlord_id)
        return get_user_id(user)

    # ------------------------------------------------------------------ tạo / sửa / xóa
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        will_activate = data.get('status', ContractStatus.ACTIVE) == ContractStatus.ACTIVE

        # Kiểm tra liên service TRƯỚC khi mở transaction (không giữ khóa trong lúc chờ mạng).
        integrations.verify_room_for_contract(request.user, data['room_id'], require_rentable=will_activate)
        tenant_link = integrations.verify_tenant_for_contract(request.user, data['tenant_id'])
        landlord_id = self._landlord_for(request.user, tenant_link)
        number = data.get('contract_number') or _generate_contract_number()

        try:
            with transaction.atomic():
                if will_activate:
                    self._ensure_room_free(data['room_id'])
                contract = serializer.save(landlord_id=landlord_id, contract_number=number)
                ContractTerm.objects.create(
                    contract=contract, monthly_rent=contract.rental_price, effective_from=contract.start_date)
                self._log(contract, ContractEventType.CREATED, new_end_date=contract.end_date,
                          note=f'Hạn đến {_dmy(contract.end_date)}')
                if will_activate:
                    self._log(contract, ContractEventType.ACTIVATED,
                              note=f'Có hiệu lực từ {_dmy(contract.start_date)}')
        except IntegrityError:
            raise _integrity_conflict(data['room_id'])
        extra = {'sync': self._sync(contract, True)} if will_activate else {}
        return self._fresh(contract.pk, status.HTTP_201_CREATED, **extra)

    def perform_update(self, serializer):
        with transaction.atomic():
            contract = serializer.save()
            if contract.status == ContractStatus.DRAFT:
                # Nháp chỉ có một điều khoản giá khởi điểm: đồng bộ theo giá / ngày bắt đầu mới.
                term = contract.terms.first()
                if term is None:
                    ContractTerm.objects.create(contract=contract, monthly_rent=contract.rental_price,
                                                effective_from=contract.start_date)
                else:
                    term.monthly_rent = contract.rental_price
                    term.effective_from = contract.start_date
                    term.save(update_fields=['monthly_rent', 'effective_from'])
            self._log(contract, ContractEventType.UPDATED)

    def update(self, request, *args, **kwargs):
        super().update(request, *args, **kwargs)
        # Trả về bản có đủ lịch sử giá / tóm tắt cọc mới nhất.
        return self._fresh(self.kwargs[self.lookup_url_kwarg or self.lookup_field])

    def destroy(self, request, *args, **kwargs):
        contract = self.get_object()
        if contract.status != ContractStatus.DRAFT or contract.deposit_entries.exists():
            raise Conflict('Chỉ xóa được hợp đồng nháp chưa phát sinh giao dịch. '
                           'Hợp đồng đã có hiệu lực phải chấm dứt để giữ lịch sử (BR-10).')
        contract.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------ kích hoạt / gia hạn
    @action(detail=True, methods=['post'])
    def activate(self, request, pk=None):
        contract = self.get_object()
        if contract.status != ContractStatus.DRAFT:
            raise Conflict('Chỉ kích hoạt được hợp đồng ở trạng thái DRAFT.')
        integrations.verify_room_for_contract(request.user, contract.room_id, require_rentable=True)
        try:
            with transaction.atomic():
                contract = self._lock(contract)
                if contract.status != ContractStatus.DRAFT:
                    raise Conflict('Hợp đồng không còn ở trạng thái DRAFT.')
                self._ensure_room_free(contract.room_id, exclude_pk=contract.pk)
                contract.status = ContractStatus.ACTIVE
                contract.save(update_fields=['status', 'updated_at'])
                self._log(contract, ContractEventType.ACTIVATED, note=f'Có hiệu lực từ {_dmy(contract.start_date)}')
        except IntegrityError:
            raise _integrity_conflict(contract.room_id)
        return self._fresh(contract.pk, sync=self._sync(contract, True))

    @action(detail=True, methods=['post'], url_path='sync')
    def sync(self, request, pk=None):
        """Chạy lại đồng bộ phòng / khách (khi lần trước báo FAILED). Idempotent; chỉ cho hợp đồng đã có hiệu lực hoặc đã kết thúc."""
        contract = self.get_object()
        if contract.status in (ContractStatus.ACTIVE, ContractStatus.EXTENDED):
            occupy = True
        elif contract.status == ContractStatus.TERMINATED:
            occupy = False
        else:
            raise Conflict('Chỉ đồng bộ cho hợp đồng đang hiệu lực hoặc đã kết thúc.')
        return Response({'sync': self._sync(contract, occupy)})

    @action(detail=True, methods=['post'])
    def extend(self, request, pk=None):
        """
        Gia hạn: kéo dài ngày kết thúc; có thể đổi giá thuê. Giá mới chỉ áp dụng cho giai đoạn gia hạn
        (từ ngày sau hạn cũ, hoặc `rent_effective_from` muộn hơn) — không sửa giá hồi tố (BR-05).
        Hợp đồng quá hạn (vẫn ACTIVE) gia hạn được bình thường.
        """
        contract = self.get_object()
        data = self._input(ExtendSerializer)
        with transaction.atomic():
            contract = self._lock(contract)
            if contract.status not in Contract.ACTIVE_STATUSES:
                raise Conflict('Chỉ gia hạn được hợp đồng đang hiệu lực (ACTIVE / EXTENDED).')
            old_end, new_end = contract.end_date, data['new_end_date']
            if new_end <= old_end:
                raise ValidationError({'new_end_date': f'Phải sau ngày kết thúc hiện tại ({_dmy(old_end)}).'})

            new_rent = data.get('rental_price')
            note = (data.get('note') or '').strip()
            if new_rent is not None and rules.money(new_rent) != rules.money(contract.rental_price):
                first_allowed = rules.next_extension_rent_start(old_end)
                effective_from = data.get('rent_effective_from') or first_allowed
                if effective_from < first_allowed:
                    raise ValidationError({'rent_effective_from': 'Không áp dụng giá mới cho giai đoạn đã qua '
                                                                  f'(sớm nhất {_dmy(first_allowed)}).'})
                if effective_from > new_end:
                    raise ValidationError({'rent_effective_from': 'Phải nằm trong thời gian gia hạn.'})
                open_term = contract.terms.filter(effective_to__isnull=True).order_by('-effective_from').first()
                if open_term is not None:
                    open_term.effective_to = effective_from - timedelta(days=1)
                    open_term.save(update_fields=['effective_to'])
                ContractTerm.objects.create(contract=contract, monthly_rent=new_rent, effective_from=effective_from)
                contract.rental_price = new_rent
                note = f'{note}; ' if note else ''
                note += f'Giá mới {_vnd(new_rent)}/tháng từ {_dmy(effective_from)}'

            contract.end_date = new_end
            contract.status = ContractStatus.EXTENDED
            contract.save()
            self._log(contract, ContractEventType.EXTENDED, old_end_date=old_end, new_end_date=new_end,
                      note=note or None)
        return self._fresh(contract.pk)

    @action(detail=True, methods=['post'], url_path='renew')
    def renew(self, request, pk=None):
        """Alias của /extend/ theo tên trong SRS (POST /api/contracts/{id}/renew/)."""
        return self.extend(request, pk)

    # ------------------------------------------------------------------ tiền cọc
    @action(detail=True, methods=['get', 'post'], url_path='deposits')
    def deposits(self, request, pk=None):
        contract = self.get_object()
        if request.method == 'GET':
            return Response({'summary': deposit_summary(contract),
                             'entries': DepositEntrySerializer(contract.deposit_entries.all(), many=True).data})
        return self._receive_deposit(contract)

    def _receive_deposit(self, contract):
        """Ghi nhận thu tiền cọc. Gửi lại cùng operation_id -> trả kết quả cũ, không ghi trùng."""
        data = self._input(DepositReceiptSerializer)
        amount = rules.money(data['amount'])
        operation_id = (data.get('operation_id') or self.request.headers.get('Idempotency-Key') or '').strip() or None
        today = timezone.localdate()
        entry_date = data.get('entry_date') or today
        if entry_date > today:
            raise ValidationError({'entry_date': 'Không được ghi nhận ngày thu ở tương lai.'})

        def replay():
            existing = contract.deposit_entries.filter(operation_id=operation_id).first()
            if existing is None:
                return None
            if existing.entry_type != DepositEntryType.RECEIPT or existing.amount != amount:
                raise Conflict('operation_id này đã được dùng cho một giao dịch khác.')
            return Response({'entry': DepositEntrySerializer(existing).data, 'summary': deposit_summary(
                Contract.objects.get(pk=contract.pk)), 'replayed': True}, status=status.HTTP_200_OK)

        if operation_id and (replayed := replay()) is not None:
            return replayed
        try:
            with transaction.atomic():
                locked = self._lock(contract)
                if locked.status not in (ContractStatus.DRAFT, *Contract.ACTIVE_STATUSES):
                    raise Conflict('Chỉ thu tiền cọc cho hợp đồng nháp hoặc đang hiệu lực.')
                remaining = rules.money(locked.deposit_amount) - locked.deposit_totals()['received']
                if amount > remaining:
                    raise ValidationError({'amount': f'Vượt quá tiền cọc theo hợp đồng. '
                                                     f'Còn có thể thu tối đa {_vnd(max(remaining, Decimal("0")))}.'})
                entry = DepositEntry.objects.create(
                    contract=locked, entry_type=DepositEntryType.RECEIPT, amount=amount, method=data.get('method'),
                    entry_date=entry_date, note=(data.get('note') or None), actor_id=get_user_id(self.request.user),
                    operation_id=operation_id)
                self._log(locked, ContractEventType.DEPOSIT_RECEIPT, note=f'Thu cọc {_vnd(amount)}')
        except IntegrityError:
            if operation_id and (replayed := replay()) is not None:
                return replayed
            raise Conflict('Không ghi được giao dịch cọc do xung đột dữ liệu. Vui lòng thử lại.')
        return Response({'entry': DepositEntrySerializer(entry).data,
                         'summary': deposit_summary(Contract.objects.get(pk=contract.pk))},
                        status=status.HTTP_201_CREATED)

    # ------------------------------------------------------------------ chấm dứt + quyết toán
    def _settlement_plan(self, contract, billing_debt, charges):
        totals = contract.deposit_totals()
        extra = rules.money(charges.get('additional_charges'))
        plan = rules.plan_settlement(totals['balance'], rules.money(billing_debt) + extra)
        plan.update(billing_debt=rules.money(billing_debt), additional_charges=extra)
        return plan

    @staticmethod
    def _plan_payload(plan, **extra):
        payload = {key: str(value) for key, value in plan.items()}
        payload.update(extra)
        return payload

    def _apply_settlement(self, contract, plan, params):
        """
        Ghi kết quả quyết toán (gọi trong transaction, hợp đồng đã khóa và đang TERMINATING).
        Còn nợ sau khi trừ cọc mà chưa chọn "kết thúc với công nợ tồn" -> WAITING: không ghi gì, phòng vẫn bị giữ.
        Trả về True nếu đã kết thúc.
        """
        if plan['extra_due'] > 0 and not params.get('end_with_debt'):
            return False
        today = timezone.localdate()
        if plan['billing_debt'] > 0 and plan['offset'] != plan['offset'].to_integral_value():
            raise ValidationError('Cần cấn trừ theo số nguyên VNĐ để thanh toán hóa đơn qua ngân hàng.')
        if plan['offset'] > 0:
            DepositEntry.objects.create(
                contract=contract, entry_type=DepositEntryType.OFFSET, amount=plan['offset'], entry_date=today,
                actor_id=get_user_id(self.request.user), note='Khấu trừ vào công nợ / chi phí khi quyết toán')
            self._log(contract, ContractEventType.DEPOSIT_OFFSET, note=f'Khấu trừ cọc {_vnd(plan["offset"])}')
        if plan['refund'] > 0:
            DepositEntry.objects.create(
                contract=contract, entry_type=DepositEntryType.REFUND, amount=plan['refund'], entry_date=today,
                actor_id=get_user_id(self.request.user), note='Hoàn cọc cho khách khi quyết toán')
            self._log(contract, ContractEventType.DEPOSIT_REFUND, note=f'Hoàn cọc {_vnd(plan["refund"])}')

        with_debt = plan['extra_due'] > 0
        contract.status = ContractStatus.TERMINATED
        contract.settled_at = timezone.now()
        contract.settlement_debt = plan['total_charges']
        contract.settlement_refund = plan['refund']
        contract.settlement_extra_due = plan['extra_due']
        contract.ended_with_debt = with_debt
        if with_debt and not contract.termination_reason:
            contract.termination_reason = (params.get('debt_reason') or '')[:255] or None
        contract.save()
        note = 'Quyết toán xong'
        if with_debt:
            note = (f'Kết thúc với công nợ tồn {_vnd(plan["extra_due"])}: '
                    f'{(params.get("debt_reason") or "").strip()}')
        self._log(contract, ContractEventType.TERMINATED, old_end_date=contract.end_date,
                  new_end_date=contract.terminated_at, note=note)
        return True

    @action(detail=True, methods=['post'])
    def terminate(self, request, pk=None):
        """
        Chấm dứt (khách ĐÃ rời phòng): lưu ngày rời một lần, hợp đồng -> TERMINATING, phòng vẫn bị giữ.
        - Ngày rời không trước ngày bắt đầu và không sau hôm nay.
        - Nếu client gửi `billable_days` (số ngày tính tiền kỳ cuối đã xác nhận) mà khác số backend tính
          (BR-15: tính ngày nhận phòng, không tính ngày trả phòng) -> 409, không chuyển trạng thái.
        - `settle=true`: quyết toán ngay trong cùng thao tác (xem /settle/); nếu còn nợ thì hợp đồng
          dừng ở TERMINATING và phản hồi có `settlement.status = WAITING`.
        """
        contract = self.get_object()
        data = self._input(TerminateSerializer)
        if contract.status not in Contract.ACTIVE_STATUSES:
            raise Conflict({
                ContractStatus.TERMINATING: 'Hợp đồng đã ghi nhận ngày rời, đang chờ quyết toán (dùng /settle/).',
                ContractStatus.TERMINATED: 'Hợp đồng đã kết thúc.',
                ContractStatus.DRAFT: 'Hợp đồng nháp không có hiệu lực để chấm dứt (xóa hợp đồng nháp nếu tạo nhầm).',
            }.get(contract.status, 'Hợp đồng không ở trạng thái có thể chấm dứt.'))

        today = timezone.localdate()
        departure = data.get('terminated_at') or today
        if departure < contract.start_date:
            raise ValidationError({'terminated_at': 'Ngày rời không được trước ngày bắt đầu hợp đồng.'})
        if departure > today:
            raise ValidationError({'terminated_at': 'Chỉ ghi nhận ngày rời đã xảy ra (không sau hôm nay).'})
        period_start, billable_days = rules.final_period(contract.start_date, departure)
        claimed = data.get('billable_days')
        if claimed is not None and claimed != billable_days:
            return Response({
                'error': f'Số ngày tính tiền kỳ cuối hệ thống tính là {billable_days}, '
                         f'khác số bạn đã xác nhận ({claimed}). Vui lòng kiểm tra lại ngày rời.',
                'billable_days': billable_days, 'period_start': period_start, 'departure_date': departure,
            }, status=status.HTTP_409_CONFLICT)

        settlement = None
        with billing.reserve(request.user, contract, data['settle']) as (contract, billing_debt):
            if contract.status not in Contract.ACTIVE_STATUSES:
                raise Conflict('Hợp đồng vừa được thay đổi trạng thái, vui lòng tải lại.')
            reason = (data.get('reason') or '').strip()
            contract.status = ContractStatus.TERMINATING
            contract.terminated_at = departure
            contract.termination_reason = reason or None
            contract.save()
            self._log(contract, ContractEventType.DEPARTURE, old_end_date=contract.end_date, new_end_date=departure,
                      note=f'Rời phòng {_dmy(departure)}' + (f'; lý do: {reason}' if reason else ''))
            if data['settle']:
                plan = self._settlement_plan(contract, billing_debt, data)
                done = self._apply_settlement(contract, plan, data)
                settlement = self._plan_payload(plan, status='COMPLETED' if done else 'WAITING')
        extra = {'final_period': {'period_start': period_start, 'departure_date': departure,
                                  'billable_days': billable_days}}
        if settlement is not None:
            extra['settlement'] = settlement
            if settlement['status'] == 'COMPLETED':
                extra['sync'] = self._sync(contract, False)
        return self._fresh(contract.pk, **extra)

    @action(detail=True, methods=['get'], url_path='settlement-preview')
    def settlement_preview(self, request, pk=None):
        """Xem trước quyết toán: cọc đang giữ, công nợ hóa đơn (Billing), khoản phải trừ thêm, số hoàn / thu thêm."""
        contract = self.get_object()
        if contract.status not in (*Contract.ACTIVE_STATUSES, ContractStatus.TERMINATING):
            raise Conflict('Chỉ xem trước quyết toán cho hợp đồng đang hiệu lực hoặc đang quyết toán.')
        query = ChargesQuerySerializer(data={'additional_charges': request.query_params.get('additional_charges') or 0})
        query.is_valid(raise_exception=True)
        billing_debt = integrations.outstanding_debt(request.user, contract.pk)
        plan = self._settlement_plan(contract, billing_debt, query.validated_data)
        return Response(self._plan_payload(
            plan, status='READY' if plan['extra_due'] <= 0 else 'WAITING',
            can_complete_without_debt=plan['extra_due'] <= 0))

    @action(detail=True, methods=['post'])
    def settle(self, request, pk=None):
        """
        Quyết toán (BR-09): cọc trừ vào công nợ hóa đơn (Billing) và khoản phải trừ thêm; dư thì hoàn, thiếu thì
        khách còn nợ. Còn nợ -> 409 (WAITING, phòng vẫn bị giữ) trừ khi `end_with_debt=true` kèm `debt_reason`
        ("Kết thúc với công nợ tồn": khoản nợ vẫn được ghi lại trên hợp đồng, không bị xóa). Sau khi quyết toán
        không điều chỉnh tiền cọc được nữa (BR-09c).
        """
        contract = self.get_object()
        data = self._input(SettleSerializer)
        if contract.status != ContractStatus.TERMINATING:
            raise Conflict('Chỉ quyết toán được hợp đồng đang ở trạng thái TERMINATING (đã ghi nhận ngày rời).')
        with billing.reserve(request.user, contract) as (contract, billing_debt):
            if contract.status != ContractStatus.TERMINATING:
                raise Conflict('Hợp đồng vừa được thay đổi trạng thái, vui lòng tải lại.')
            plan = self._settlement_plan(contract, billing_debt, data)
            if not self._apply_settlement(contract, plan, data):
                return Response(self._plan_payload(
                    plan, status='WAITING',
                    error='Khách còn nợ sau khi trừ cọc: hợp đồng giữ ở TERMINATING và phòng vẫn bị giữ. '
                          'Thu đủ nợ rồi quyết toán lại, hoặc Chủ trọ chọn "kết thúc với công nợ tồn" kèm lý do.'),
                    status=status.HTTP_409_CONFLICT)
        return self._fresh(contract.pk, settlement=self._plan_payload(plan, status='COMPLETED'),
                           sync=self._sync(contract, False))

    # ------------------------------------------------------------------ lịch sử / theo dõi / thống kê
    @action(detail=True, methods=['get'])
    def history(self, request, pk=None):
        contract = self.get_object()
        return Response(ContractEventSerializer(contract.events.all(), many=True).data)

    @action(detail=False, methods=['get'])
    def expiring(self, request):
        """Hợp đồng đang chạy sẽ hết hạn trong N ngày tới (?days=, mặc định CONTRACT_EXPIRING_DAYS), sớm nhất trước."""
        raw = request.query_params.get('days')
        try:
            days = int(raw) if raw not in (None, '') else expiring_days()
        except ValueError:
            raise ValidationError({'days': 'Phải là số nguyên.'})
        if not 0 <= days <= 365:
            raise ValidationError({'days': 'Phải trong khoảng 0–365.'})
        today = timezone.localdate()
        queryset = self._with_children(scoped_contracts(request.user)).filter(
            status__in=Contract.ACTIVE_STATUSES, end_date__gte=today,
            end_date__lte=today + timedelta(days=days)).order_by('end_date', 'id')
        return Response(self.get_serializer(queryset, many=True).data)

    @action(detail=False, methods=['get'])
    def summary(self, request):
        queryset = scoped_contracts(request.user)
        today = timezone.localdate()
        entries = DepositEntry.objects.filter(contract__in=queryset.exclude(status=ContractStatus.DRAFT))
        sums = entries.aggregate(
            received=Sum('amount', filter=Q(entry_type=DepositEntryType.RECEIPT)),
            offset=Sum('amount', filter=Q(entry_type=DepositEntryType.OFFSET)),
            refunded=Sum('amount', filter=Q(entry_type=DepositEntryType.REFUND)))
        held = rules.money(sums['received'] or 0) - rules.money(sums['offset'] or 0) - rules.money(
            sums['refunded'] or 0)
        window = today + timedelta(days=expiring_days())
        running = Q(status__in=Contract.ACTIVE_STATUSES)
        counts = queryset.aggregate(
            total_contracts=Count('id'),
            active_contracts=Count('id', filter=running & Q(end_date__gte=today)),
            overdue_active_contracts=Count('id', filter=running & Q(end_date__lt=today)),
            expiring_soon_contracts=Count('id', filter=running & Q(end_date__gte=today, end_date__lte=window)),
            draft_contracts=Count('id', filter=Q(status=ContractStatus.DRAFT)),
            terminating_contracts=Count('id', filter=Q(status=ContractStatus.TERMINATING)),
            terminated_contracts=Count('id', filter=Q(status=ContractStatus.TERMINATED)),
            ended_with_debt_contracts=Count('id', filter=Q(ended_with_debt=True)),
        )
        return Response({**counts, 'deposit_held_total': str(held)})
