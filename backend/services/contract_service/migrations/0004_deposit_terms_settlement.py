"""
Contract Service — tiền cọc (sổ cái), lịch sử giá thuê, quyết toán khi chấm dứt, ràng buộc toàn vẹn.

Migration này được viết tay: sau khi pull code, chạy `python manage.py makemigrations contract_service --check
--settings=config.service_settings.contract --dry-run` để xác nhận không còn thay đổi model nào chưa có migration.

Lưu ý khi nâng cấp database đang có: ràng buộc `uniq_occupying_contract_per_room` (thay `uq_contract_active_room` của 0003) sẽ làm migration thất bại nếu
dữ liệu cũ đang có HAI hợp đồng ACTIVE/EXTENDED trên cùng một phòng — xử lý dữ liệu đó trước khi migrate.
"""
import django.db.models.deletion
from django.db import migrations, models
from django.db.models import F, Q


def backfill_terms(apps, schema_editor):
    """Mỗi hợp đồng đã có được một điều khoản giá khởi điểm (giá hợp đồng hiện tại, từ ngày bắt đầu)."""
    Contract = apps.get_model('contract_service', 'Contract')
    ContractTerm = apps.get_model('contract_service', 'ContractTerm')
    db = schema_editor.connection.alias
    for contract in Contract.objects.using(db).all().iterator():
        if not ContractTerm.objects.using(db).filter(contract_id=contract.pk).exists():
            ContractTerm.objects.using(db).create(
                contract_id=contract.pk, monthly_rent=contract.rental_price, effective_from=contract.start_date)


class SkipIfApplied(migrations.operations.base.Operation):
    """
    Bọc một operation và BỎ QUA phần database nếu đối tượng đã có sẵn (cột / bảng / ràng buộc / chỉ mục).

    Vì sao cần: các database đã chạy bản migration cũ của nhánh này (từng tên `0003_deposit_terms_settlement`)
    đã có sẵn các cột, bảng và ràng buộc này; chạy lại sẽ báo "Column names in each table must be unique".
    State của Django vẫn được cập nhật bình thường, chỉ bước chạy SQL được bỏ qua khi đã tồn tại.
    """
    reduces_to_sql = True
    reversible = True

    def __init__(self, operation):
        self.operation = operation

    def state_forwards(self, app_label, state):
        self.operation.state_forwards(app_label, state)

    def describe(self):
        return f'(bỏ qua nếu đã có) {self.operation.describe()}'

    @staticmethod
    def _present(schema_editor, model, op):
        conn = schema_editor.connection
        table = model._meta.db_table
        with conn.cursor() as cursor:
            if isinstance(op, migrations.CreateModel):
                return table in conn.introspection.table_names(cursor)
            if isinstance(op, migrations.AddField):
                columns = [c.name for c in conn.introspection.get_table_description(cursor, table)]
                # field trong operation chưa gắn vào model nên chưa có .column: lấy từ model của state.
                return model._meta.get_field(op.name).column in columns
            if isinstance(op, migrations.AddConstraint):
                return op.constraint.name in conn.introspection.get_constraints(cursor, table)
            if isinstance(op, migrations.AddIndex):
                return op.index.name in conn.introspection.get_constraints(cursor, table)
            if isinstance(op, migrations.RemoveConstraint):
                return op.name not in conn.introspection.get_constraints(cursor, table)
        return False

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        op = self.operation
        name = getattr(op, 'model_name', None) or getattr(op, 'name', '')
        # CreateModel / AddField / AddConstraint dùng model ở state SAU; RemoveConstraint dùng state TRƯỚC.
        state = from_state if isinstance(op, migrations.RemoveConstraint) else to_state
        model = state.apps.get_model(app_label, name)
        if self._present(schema_editor, model, op):
            return
        op.database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        self.operation.database_backwards(app_label, schema_editor, from_state, to_state)


class Migration(migrations.Migration):

    dependencies = [
        ('contract_service', '0003_one_active_contract_per_room'),
    ]

    operations = [
        # Thay ràng buộc "một hợp đồng ACTIVE/EXTENDED mỗi phòng" (0003) bằng bản bao cả TERMINATING:
        # khách đã rời nhưng chưa quyết toán thì phòng vẫn chưa được lập hợp đồng mới.
        SkipIfApplied(migrations.RemoveConstraint(model_name='contract', name='uq_contract_active_room')),
        migrations.AlterField(
            model_name='contract',
            name='status',
            field=models.CharField(
                choices=[('DRAFT', 'Bản nháp'), ('ACTIVE', 'Đang hiệu lực'), ('EXTENDED', 'Đã gia hạn'),
                         ('EXPIRED', 'Đã hết hạn'), ('TERMINATING', 'Đang quyết toán'),
                         ('TERMINATED', 'Đã kết thúc / Chấm dứt')],
                default='ACTIVE', max_length=20, verbose_name='Trạng thái hợp đồng'),
        ),
        migrations.AlterField(
            model_name='contract',
            name='rental_price',
            field=models.DecimalField(
                decimal_places=2, max_digits=12,
                verbose_name='Giá thuê hàng tháng (VNĐ) — giá mới nhất theo hợp đồng'),
        ),
        migrations.AlterField(
            model_name='contract',
            name='deposit_amount',
            field=models.DecimalField(
                decimal_places=2, default=0.0, max_digits=12, verbose_name='Tiền cọc theo hợp đồng (VNĐ)'),
        ),
        SkipIfApplied(migrations.AddField(
            model_name='contract',
            name='settled_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Thời điểm quyết toán xong'),
        )),
        SkipIfApplied(migrations.AddField(
            model_name='contract',
            name='settlement_debt',
            field=models.DecimalField(
                decimal_places=2, default=0, max_digits=12,
                verbose_name='Tổng khoản phải trả tại thời điểm quyết toán'),
        )),
        SkipIfApplied(migrations.AddField(
            model_name='contract',
            name='settlement_refund',
            field=models.DecimalField(
                decimal_places=2, default=0, max_digits=12, verbose_name='Tiền cọc đã hoàn cho khách'),
        )),
        SkipIfApplied(migrations.AddField(
            model_name='contract',
            name='settlement_extra_due',
            field=models.DecimalField(
                decimal_places=2, default=0, max_digits=12,
                verbose_name='Công nợ khách còn thiếu sau khi trừ cọc'),
        )),
        SkipIfApplied(migrations.AddField(
            model_name='contract',
            name='ended_with_debt',
            field=models.BooleanField(default=False, verbose_name='Kết thúc với công nợ tồn'),
        )),
        migrations.AlterField(
            model_name='contractevent',
            name='event_type',
            field=models.CharField(
                choices=[('CREATED', 'Tạo hợp đồng'), ('ACTIVATED', 'Kích hoạt'), ('UPDATED', 'Cập nhật'),
                         ('EXTENDED', 'Gia hạn'), ('DEPOSIT_RECEIPT', 'Thu tiền cọc'),
                         ('DEPARTURE', 'Xác nhận rời phòng'), ('DEPOSIT_OFFSET', 'Khấu trừ tiền cọc'),
                         ('DEPOSIT_REFUND', 'Hoàn tiền cọc'), ('TERMINATED', 'Kết thúc')],
                max_length=20),
        ),
        SkipIfApplied(migrations.CreateModel(
            name='ContractTerm',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('monthly_rent', models.DecimalField(
                    decimal_places=2, max_digits=12, verbose_name='Giá thuê / tháng (VNĐ)')),
                ('effective_from', models.DateField(verbose_name='Áp dụng từ ngày')),
                ('effective_to', models.DateField(
                    blank=True, null=True, verbose_name='Áp dụng đến ngày (null = đang áp dụng)')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('contract', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='terms',
                    to='contract_service.contract')),
            ],
            options={
                'verbose_name': 'Điều khoản giá hợp đồng',
                'verbose_name_plural': 'Điều khoản giá hợp đồng',
                'ordering': ['effective_from', 'id'],
            },
        )),
        SkipIfApplied(migrations.CreateModel(
            name='DepositEntry',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('entry_type', models.CharField(
                    choices=[('RECEIPT', 'Thu tiền cọc'), ('OFFSET', 'Khấu trừ vào khoản nợ'),
                             ('REFUND', 'Hoàn tiền cọc')],
                    max_length=10)),
                ('amount', models.DecimalField(decimal_places=2, max_digits=12, verbose_name='Số tiền (VNĐ)')),
                ('method', models.CharField(
                    blank=True, choices=[('CASH', 'Tiền mặt'), ('TRANSFER', 'Chuyển khoản')],
                    max_length=10, null=True)),
                ('entry_date', models.DateField(verbose_name='Ngày phát sinh')),
                ('note', models.CharField(blank=True, max_length=255, null=True)),
                ('actor_id', models.IntegerField(
                    blank=True, null=True, verbose_name='ID Người thực hiện (Identity Service)')),
                ('operation_id', models.CharField(blank=True, max_length=64, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('contract', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='deposit_entries',
                    to='contract_service.contract')),
            ],
            options={
                'verbose_name': 'Giao dịch tiền cọc',
                'verbose_name_plural': 'Giao dịch tiền cọc',
                'ordering': ['-entry_date', '-id'],
            },
        )),
        SkipIfApplied(migrations.AddConstraint(
            model_name='depositentry',
            constraint=models.CheckConstraint(condition=Q(amount__gt=0), name='deposit_entry_amount_positive'),
        )),
        SkipIfApplied(migrations.AddConstraint(
            model_name='depositentry',
            constraint=models.UniqueConstraint(
                condition=Q(operation_id__isnull=False), fields=('contract', 'operation_id'),
                name='uniq_deposit_operation_per_contract'),
        )),
        migrations.RunPython(backfill_terms, migrations.RunPython.noop),
        SkipIfApplied(migrations.AddConstraint(
            model_name='contract',
            constraint=models.UniqueConstraint(
                condition=Q(status__in=['ACTIVE', 'EXTENDED', 'TERMINATING']), fields=('room_id',),
                name='uniq_occupying_contract_per_room'),
        )),
        SkipIfApplied(migrations.AddConstraint(
            model_name='contract',
            constraint=models.CheckConstraint(condition=Q(end_date__gt=F('start_date')),
                                              name='contract_end_after_start'),
        )),
        SkipIfApplied(migrations.AddConstraint(
            model_name='contract',
            constraint=models.CheckConstraint(condition=Q(deposit_amount__gte=0),
                                              name='contract_deposit_not_negative'),
        )),
        # Truy vấn theo dõi thời hạn (quá hạn / sắp hết hạn / thống kê) và phạm vi theo chủ trọ.
        SkipIfApplied(migrations.AddIndex(
            model_name='contract',
            index=models.Index(fields=['status', 'end_date'], name='idx_contract_status_end'),
        )),
        SkipIfApplied(migrations.AddIndex(
            model_name='contract',
            index=models.Index(fields=['landlord_id', 'status'], name='idx_contract_landlord_status'),
        )),
    ]
