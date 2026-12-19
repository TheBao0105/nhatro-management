"""Tiếp tục từ 0007 trên SQL Server với chính tên migration của SimpleJWT."""
from importlib import import_module

from django.db import migrations, models


upstream = import_module(
    'rest_framework_simplejwt.token_blacklist.migrations.0008_migrate_to_bigautofield'
)


class Migration(upstream.Migration):
    # Khi đổi PK của OutstandingToken, SQL Server cần đổi cả token_id.
    # Tháo UNIQUE trước, tránh tạo index thay thế trên cột đang đổi kiểu.
    # Khôi phục OneToOne trong cùng giao dịch, không xóa cột hay các token.
    atomic = True
    operations = [
        migrations.AlterField(
            model_name='blacklistedtoken',
            name='token',
            field=models.ForeignKey(
                to='token_blacklist.OutstandingToken', on_delete=models.CASCADE, db_index=False,
            ),
        ),
        *upstream.Migration.operations,
        migrations.AlterField(
            model_name='blacklistedtoken',
            name='token',
            field=models.OneToOneField(
                to='token_blacklist.OutstandingToken', on_delete=models.CASCADE,
            ),
        ),
    ]
