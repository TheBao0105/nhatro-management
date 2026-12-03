from decimal import Decimal

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

from . import rules
from .models import (Contract, ContractEvent, ContractStatus, ContractTerm, DepositEntry, DepositMethod)

# Các trường chỉ sửa được khi hợp đồng còn ở trạng thái nháp; sau đó phải dùng gia hạn / chấm dứt.
LOCKED_AFTER_DRAFT = ('contract_number', 'room_id', 'tenant_id', 'start_date', 'end_date',
                      'rental_price', 'deposit_amount')
NOT_EDITABLE_STATUSES = (ContractStatus.TERMINATING, ContractStatus.TERMINATED, ContractStatus.EXPIRED)

MONEY = dict(max_digits=12, decimal_places=2)


def expiring_days():
    """Số ngày cấu hình để coi hợp đồng là "sắp hết hạn" (FR-13). Đặt biến môi trường CONTRACT_EXPIRING_DAYS."""
    return int(getattr(settings, 'CONTRACT_EXPIRING_DAYS', 30))


def _money_str(value):
    return str(rules.money(value))


class ContractEventSerializer(serializers.ModelSerializer):
    event_type_display = serializers.CharField(source='get_event_type_display', read_only=True)

    class Meta:
        model = ContractEvent
        fields = ['id', 'event_type', 'event_type_display', 'actor_id', 'old_end_date', 'new_end_date',
                  'note', 'created_at']


class ContractTermSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContractTerm
        fields = ['id', 'monthly_rent', 'effective_from', 'effective_to']


class DepositEntrySerializer(serializers.ModelSerializer):
    entry_type_display = serializers.CharField(source='get_entry_type_display', read_only=True)

    class Meta:
        model = DepositEntry
        fields = ['id', 'entry_type', 'entry_type_display', 'amount', 'method', 'entry_date', 'note',
                  'actor_id', 'operation_id', 'created_at']


def deposit_summary(contract):
    """Tóm tắt tiền cọc: yêu cầu / đã thu / đã khấu trừ / đã hoàn / đang giữ / trạng thái."""
    totals = contract.deposit_totals()
    return {
        'required': _money_str(contract.deposit_amount),
        'received': _money_str(totals['received']),
        'offset': _money_str(totals['offset']),
        'refunded': _money_str(totals['refunded']),
        'balance': _money_str(totals['balance']),
        'status': rules.deposit_status(contract.deposit_amount, totals),
    }


class ContractSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    terms = ContractTermSerializer(many=True, read_only=True)

    class Meta:
        model = Contract
        fields = [
            'id', 'contract_number', 'room_id', 'tenant_id', 'landlord_id',
            'start_date', 'end_date', 'rental_price', 'deposit_amount', 'billing_day_of_month',
            'status', 'status_display', 'terminated_at', 'termination_reason',
            'terms_and_conditions', 'contract_file_url',
            'settled_at', 'settlement_debt', 'settlement_refund', 'settlement_extra_due', 'ended_with_debt',
            'terms', 'created_at', 'updated_at',
        ]
        # Trạng thái / kết quả quyết toán chỉ thay đổi qua action (activate / extend / terminate / settle).
        read_only_fields = ['id', 'landlord_id', 'terminated_at', 'termination_reason',
                            'settled_at', 'settlement_debt', 'settlement_refund', 'settlement_extra_due',
                            'ended_with_debt', 'created_at', 'updated_at']
        extra_kwargs = {
            'rental_price': {'min_value': Decimal('0.01')},
            'deposit_amount': {'min_value': Decimal('0')},
        }

    def to_representation(self, instance):
        data = super().to_representation(instance)
        today = timezone.localdate()
        running = instance.status in Contract.ACTIVE_STATUSES
        # Theo dõi thời hạn (FR-13, BR-18): chỉ đánh dấu, không tự kết thúc hợp đồng quá hạn.
        data.update(rules.expiry_info(instance.end_date, today, expiring_days(), running))
        data['current_rent'] = _money_str(instance.current_rent(today))
        data['deposit'] = deposit_summary(instance)
        return data

    def validate_status(self, value):
        if self.instance is not None and value != self.instance.status:
            raise serializers.ValidationError(
                'Dùng các action activate/extend/terminate/settle để đổi trạng thái.')
        if self.instance is None and value not in (ContractStatus.DRAFT, ContractStatus.ACTIVE):
            raise serializers.ValidationError('Hợp đồng mới chỉ có thể là DRAFT hoặc ACTIVE.')
        return value

    def validate_billing_day_of_month(self, value):
        if not 1 <= value <= 28:
            raise serializers.ValidationError('Ngày thu tiền phải trong khoảng 1–28.')
        return value

    def validate(self, attrs):
        instance = self.instance
        if instance is not None:
            if instance.status in NOT_EDITABLE_STATUSES:
                raise serializers.ValidationError('Hợp đồng đã chấm dứt hoặc đang quyết toán, không chỉnh sửa được.')
            if instance.status != ContractStatus.DRAFT:
                locked = {field: 'Không sửa trực tiếp trên hợp đồng đã hiệu lực (dùng chức năng gia hạn).'
                          for field in LOCKED_AFTER_DRAFT
                          if field in attrs and attrs[field] != getattr(instance, field)}
                if locked:
                    raise serializers.ValidationError(locked)

        start = attrs.get('start_date', getattr(instance, 'start_date', None))
        end = attrs.get('end_date', getattr(instance, 'end_date', None))
        if start and end and end <= start:
            raise serializers.ValidationError({'end_date': 'Ngày kết thúc phải sau ngày bắt đầu.'})
        return attrs


# ---------------------------------------------------------------------------
# Dữ liệu đầu vào của các action
# ---------------------------------------------------------------------------
class ExtendSerializer(serializers.Serializer):
    new_end_date = serializers.DateField()
    rental_price = serializers.DecimalField(min_value=Decimal('0.01'), required=False, allow_null=True, **MONEY)
    rent_effective_from = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, allow_null=True)


class SettleSerializer(serializers.Serializer):
    """
    Dữ liệu quyết toán (BR-09). Công nợ hóa đơn lấy từ Billing Service; `additional_charges` là các khoản
    phải trừ vào cọc nằm ngoài hóa đơn (hư hỏng, phí khác) do Chủ trọ khai báo kèm ghi chú.
    """
    additional_charges = serializers.DecimalField(min_value=Decimal('0'), required=False, default=Decimal('0'), **MONEY)
    additional_charges_note = serializers.CharField(max_length=200, required=False, allow_blank=True, allow_null=True)
    end_with_debt = serializers.BooleanField(required=False, default=False)
    debt_reason = serializers.CharField(max_length=200, required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        if attrs.get('additional_charges', 0) > 0 and not (attrs.get('additional_charges_note') or '').strip():
            raise serializers.ValidationError({'additional_charges_note': 'Cần ghi chú cho khoản phải trừ thêm.'})
        if attrs.get('end_with_debt') and not (attrs.get('debt_reason') or '').strip():
            raise serializers.ValidationError({'debt_reason': 'Kết thúc với công nợ tồn bắt buộc ghi lý do.'})
        return attrs


class ChargesQuerySerializer(serializers.Serializer):
    """Tham số của settlement-preview: ?additional_charges=<số tiền>."""
    additional_charges = serializers.DecimalField(min_value=Decimal('0'), required=False, default=Decimal('0'), **MONEY)


class TerminateSerializer(SettleSerializer):
    terminated_at = serializers.DateField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, allow_null=True)
    billable_days = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    settle = serializers.BooleanField(required=False, default=False)


class DepositReceiptSerializer(serializers.Serializer):
    amount = serializers.DecimalField(min_value=Decimal('0.01'), **MONEY)
    method = serializers.ChoiceField(choices=DepositMethod.choices, required=False, allow_null=True)
    entry_date = serializers.DateField(required=False)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, allow_null=True)
    operation_id = serializers.CharField(max_length=64, required=False, allow_blank=True, allow_null=True)
