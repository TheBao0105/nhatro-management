from django.db import models
from django.db.models import F, Q

from . import rules


class ContractStatus(models.TextChoices):
    DRAFT = 'DRAFT', 'Bản nháp'
    ACTIVE = 'ACTIVE', 'Đang hiệu lực'
    EXTENDED = 'EXTENDED', 'Đã gia hạn'
    EXPIRED = 'EXPIRED', 'Đã hết hạn'  # legacy: không còn tự động chuyển (BR-18: chỉ đánh dấu quá hạn)
    TERMINATING = 'TERMINATING', 'Đang quyết toán'
    TERMINATED = 'TERMINATED', 'Đã kết thúc / Chấm dứt'


# Hợp đồng "chiếm phòng" (BR-01): mỗi phòng chỉ có tối đa một hợp đồng ở các trạng thái này.
OCCUPYING_STATUSES = (ContractStatus.ACTIVE, ContractStatus.EXTENDED, ContractStatus.TERMINATING)


class Contract(models.Model):
    """
    SERVICE 4 — CONTRACT SERVICE: Hợp đồng thuê trọ.
    Kiến trúc SOA: chỉ tham chiếu bằng ID — room_id (Property Service),
    tenant_id (Tenant Service), landlord_id (Identity Service).
    Không sao chép business logic của Room/Tenant sang đây.

    Vòng đời: DRAFT -> ACTIVE <-> EXTENDED (gia hạn) -> TERMINATING (khách đã rời, chờ quyết toán)
              -> TERMINATED (quyết toán xong). Quá end_date KHÔNG tự kết thúc, chỉ bị đánh dấu quá hạn.
    """
    contract_number = models.CharField(max_length=50, unique=True, blank=True, verbose_name='Mã hợp đồng')
    room_id = models.IntegerField(db_index=True, verbose_name='ID Phòng (Property Service)')
    landlord_id = models.IntegerField(db_index=True, verbose_name='ID Chủ trọ (Identity Service)')
    tenant_id = models.IntegerField(db_index=True, verbose_name='ID Người thuê (Tenant Service)')

    start_date = models.DateField(verbose_name='Ngày bắt đầu thuê')
    end_date = models.DateField(verbose_name='Ngày kết thúc hợp đồng')

    rental_price = models.DecimalField(max_digits=12, decimal_places=2,
                                       verbose_name='Giá thuê hàng tháng (VNĐ) — giá mới nhất theo hợp đồng')
    deposit_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.0,
                                         verbose_name='Tiền cọc theo hợp đồng (VNĐ)')
    billing_day_of_month = models.PositiveIntegerField(default=5, verbose_name='Ngày thu tiền hàng tháng')

    status = models.CharField(
        max_length=20,
        choices=ContractStatus.choices,
        default=ContractStatus.ACTIVE,
        verbose_name='Trạng thái hợp đồng'
    )
    # terminated_at = ngày khách rời phòng thực tế (nhập một lần khi chấm dứt).
    terminated_at = models.DateField(null=True, blank=True, verbose_name='Ngày kết thúc thực tế')
    termination_reason = models.CharField(max_length=255, blank=True, null=True, verbose_name='Lý do kết thúc')
    terms_and_conditions = models.TextField(blank=True, null=True, verbose_name='Điều khoản hợp đồng')
    contract_file_url = models.URLField(blank=True, null=True, verbose_name='File hợp đồng scan/PDF')

    # Kết quả quyết toán (BR-09)
    settled_at = models.DateTimeField(null=True, blank=True, verbose_name='Thời điểm quyết toán xong')
    settlement_debt = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                          verbose_name='Tổng khoản phải trả tại thời điểm quyết toán')
    settlement_refund = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                            verbose_name='Tiền cọc đã hoàn cho khách')
    settlement_extra_due = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                               verbose_name='Công nợ khách còn thiếu sau khi trừ cọc')
    ended_with_debt = models.BooleanField(default=False, verbose_name='Kết thúc với công nợ tồn')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Hợp đồng thuê'
        verbose_name_plural = 'Danh sách Hợp đồng thuê'
        ordering = ['-created_at']
        constraints = [
            # BR-01: một phòng chỉ có tối đa một hợp đồng chiếm phòng (chặn cả khi hai request đến cùng lúc).
            models.UniqueConstraint(
                fields=['room_id'],
                condition=Q(status__in=['ACTIVE', 'EXTENDED', 'TERMINATING']),
                name='uniq_occupying_contract_per_room'),
            # BR-03: ngày kết thúc sau ngày bắt đầu; tiền cọc không âm.
            models.CheckConstraint(condition=Q(end_date__gt=F('start_date')), name='contract_end_after_start'),
            models.CheckConstraint(condition=Q(deposit_amount__gte=0), name='contract_deposit_not_negative'),
        ]
        indexes = [
            models.Index(fields=['status', 'end_date'], name='idx_contract_status_end'),
            models.Index(fields=['landlord_id', 'status'], name='idx_contract_landlord_status'),
        ]

    ACTIVE_STATUSES = (ContractStatus.ACTIVE, ContractStatus.EXTENDED)
    OCCUPYING_STATUSES = OCCUPYING_STATUSES

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES

    def deposit_totals(self):
        """Tổng thu / khấu trừ / hoàn / đang giữ. Dùng prefetch_related('deposit_entries') để tránh N+1."""
        return rules.deposit_totals((e.entry_type, e.amount) for e in self.deposit_entries.all())

    def current_rent(self, today):
        """Giá thuê đang áp dụng tại ngày `today` theo lịch sử điều khoản giá (contract_terms)."""
        applicable = None
        for term in self.terms.all():  # ordering theo effective_from
            if term.effective_from <= today and (term.effective_to is None or term.effective_to >= today):
                applicable = term
        return applicable.monthly_rent if applicable else self.rental_price

    def __str__(self):
        return f"HĐ {self.contract_number} (Phòng ID #{self.room_id})"


class ContractTerm(models.Model):
    """
    Lịch sử giá thuê theo từng giai đoạn (SRS: contract_terms). Mỗi lần gia hạn đổi giá thêm một dòng mới,
    KHÔNG sửa dòng cũ (BR-05). Billing dùng giá hợp đồng này, không dùng giá niêm yết của phòng.
    """
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name='terms')
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Giá thuê / tháng (VNĐ)')
    effective_from = models.DateField(verbose_name='Áp dụng từ ngày')
    effective_to = models.DateField(null=True, blank=True, verbose_name='Áp dụng đến ngày (null = đang áp dụng)')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['effective_from', 'id']
        verbose_name = 'Điều khoản giá hợp đồng'
        verbose_name_plural = 'Điều khoản giá hợp đồng'

    def __str__(self):
        return f"HĐ #{self.contract_id}: {self.monthly_rent} từ {self.effective_from}"


class DepositEntryType(models.TextChoices):
    RECEIPT = 'RECEIPT', 'Thu tiền cọc'
    OFFSET = 'OFFSET', 'Khấu trừ vào khoản nợ'
    REFUND = 'REFUND', 'Hoàn tiền cọc'


class DepositMethod(models.TextChoices):
    CASH = 'CASH', 'Tiền mặt'
    TRANSFER = 'TRANSFER', 'Chuyển khoản'


class DepositEntry(models.Model):
    """
    Sổ cái tiền cọc: chỉ thêm, không sửa / không xóa (BR-10). Tiền cọc đang giữ = RECEIPT − OFFSET − REFUND.
    Chỉ thu cọc (RECEIPT) được nhập tay; OFFSET và REFUND do quyết toán khi chấm dứt hợp đồng tạo ra.
    """
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name='deposit_entries')
    entry_type = models.CharField(max_length=10, choices=DepositEntryType.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Số tiền (VNĐ)')
    method = models.CharField(max_length=10, choices=DepositMethod.choices, blank=True, null=True)
    entry_date = models.DateField(verbose_name='Ngày phát sinh')
    note = models.CharField(max_length=255, blank=True, null=True)
    actor_id = models.IntegerField(null=True, blank=True, verbose_name='ID Người thực hiện (Identity Service)')
    # Mã thao tác do client sinh: gửi lại cùng mã (mất mạng / timeout) thì nhận lại kết quả cũ, không ghi trùng.
    operation_id = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-entry_date', '-id']
        verbose_name = 'Giao dịch tiền cọc'
        verbose_name_plural = 'Giao dịch tiền cọc'
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='deposit_entry_amount_positive'),
            models.UniqueConstraint(
                fields=['contract', 'operation_id'],
                condition=Q(operation_id__isnull=False),
                name='uniq_deposit_operation_per_contract'),
        ]

    def __str__(self):
        return f"{self.get_entry_type_display()} {self.amount} - HĐ #{self.contract_id}"


class ContractEventType(models.TextChoices):
    CREATED = 'CREATED', 'Tạo hợp đồng'
    ACTIVATED = 'ACTIVATED', 'Kích hoạt'
    UPDATED = 'UPDATED', 'Cập nhật'
    EXTENDED = 'EXTENDED', 'Gia hạn'
    DEPOSIT_RECEIPT = 'DEPOSIT_RECEIPT', 'Thu tiền cọc'
    DEPARTURE = 'DEPARTURE', 'Xác nhận rời phòng'
    DEPOSIT_OFFSET = 'DEPOSIT_OFFSET', 'Khấu trừ tiền cọc'
    DEPOSIT_REFUND = 'DEPOSIT_REFUND', 'Hoàn tiền cọc'
    TERMINATED = 'TERMINATED', 'Kết thúc'


class ContractEvent(models.Model):
    """Lịch sử thay đổi của hợp đồng (audit trail nội bộ Contract Service)."""
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name='events')
    event_type = models.CharField(max_length=20, choices=ContractEventType.choices)
    actor_id = models.IntegerField(null=True, blank=True, verbose_name='ID Người thực hiện (Identity Service)')
    old_end_date = models.DateField(null=True, blank=True)
    new_end_date = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Lịch sử hợp đồng'
        verbose_name_plural = 'Lịch sử hợp đồng'

    def __str__(self):
        return f"{self.get_event_type_display()} - HĐ #{self.contract_id}"
