import re

from rest_framework import serializers

from .models import RentalHistory, TenantProfile


class RentalHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = RentalHistory
        fields = ['id', 'tenant', 'room_id', 'contract_id', 'move_in_date', 'move_out_date', 'note', 'created_at']
        read_only_fields = ['id', 'tenant', 'created_at']

    def validate(self, attrs):
        move_in = attrs.get('move_in_date', getattr(self.instance, 'move_in_date', None))
        move_out = attrs.get('move_out_date', getattr(self.instance, 'move_out_date', None))
        if move_in and move_out and move_out < move_in:
            raise serializers.ValidationError({'move_out_date': 'Ngày chuyển đi phải sau ngày vào ở.'})
        return attrs


ID_CARD_PATTERN = re.compile(r'^[0-9]{12}$')
PHONE_PATTERN = re.compile(r'^[0-9]{9}$')
PHONE_RE = re.compile(r'^(?:0|\+84)\d{9,10}$')


def normalize_phone(value):
    """Bỏ dấu cách, '.', '-'; rỗng -> None; chấp nhận 9 chữ số (PHONE_PATTERN) hoặc 0/+84 + 9–10 chữ số (PHONE_RE)."""
    value = re.sub(r'[\s.\-]', '', value or '')
    if value and not (PHONE_PATTERN.match(value) or PHONE_RE.match(value)):
        raise serializers.ValidationError('Số điện thoại không hợp lệ (vd: 0901234567 hoặc +84901234567).')
    return value or None

    

class TenantProfileSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    # Bắt buộc khi tạo mới (PATCH một phần không bắt buộc gửi lại); không cho rỗng / null.
    identity_card = serializers.CharField(
        max_length=20,
        error_messages={
            'required': 'Vui lòng nhập CCCD/CMND',
            'blank': 'Vui lòng nhập CCCD/CMND',
            'null': 'Vui lòng nhập CCCD/CMND',
        },
    )
    phone_number = serializers.CharField(
        max_length=20,
        error_messages={
            'required': 'Vui lòng nhập số điện thoại',
            'blank': 'Vui lòng nhập số điện thoại',
            'null': 'Vui lòng nhập số điện thoại',
        },
    )

    class Meta:
        model = TenantProfile
        fields = [
            'id', 'user_id', 'landlord_id', 'room_id',
            'full_name', 'phone_number', 'email', 'identity_card', 'permanent_address',
            'birth_date', 'gender', 'hometown', 'occupation',
            'emergency_contact_name', 'emergency_contact_phone', 'temporary_residence_registered',
            'status', 'status_display', 'notes', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'landlord_id', 'created_at', 'updated_at']

    def validate_full_name(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError('Họ tên không được để trống.')
        return value.strip()

class TenantSelfProfileSerializer(TenantProfileSerializer):
    """Người thuê tự cập nhật hồ sơ của mình (PUT/PATCH /api/tenants/me)."""

    class Meta(TenantProfileSerializer.Meta):
        # Khóa các trường hạn chế: liên kết tài khoản/chủ trọ/phòng, trạng thái, ghi chú nội bộ.
        read_only_fields = ['id', 'user_id', 'landlord_id', 'room_id', 'status', 'notes',
                            'created_at', 'updated_at']

    def validate_email(self, value):
        value = (value or '').strip()
        if not value:
            return None
        duplicated = TenantProfile.objects.filter(email__iexact=value)
        if self.instance is not None:
            duplicated = duplicated.exclude(pk=self.instance.pk)
        if duplicated.exists():
            raise serializers.ValidationError('Email đã được sử dụng.')
        return value

    def validate_emergency_contact_phone(self, value):
        return normalize_phone(value)

    def validate_identity_card(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('Vui lòng nhập CCCD/CMND')
        if not ID_CARD_PATTERN.match(value):
            raise serializers.ValidationError('CCCD/CMND không đạt yêu cầu')
        return value

    def validate_phone_number(self, value):
        return normalize_phone(value)