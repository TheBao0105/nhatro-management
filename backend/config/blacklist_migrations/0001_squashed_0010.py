"""Tạo khóa bigint ngay từ đầu để tránh ALTER token_id khi đã có UNIQUE trên SQL Server."""
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    replaces = [
        ('token_blacklist', '0001_initial'),
        ('token_blacklist', '0002_outstandingtoken_jti_hex'),
        ('token_blacklist', '0003_auto_20171017_2007'),
        ('token_blacklist', '0004_auto_20171017_2013'),
        ('token_blacklist', '0005_remove_outstandingtoken_jti'),
        ('token_blacklist', '0006_auto_20171017_2113'),
        ('token_blacklist', '0007_auto_20171017_2214'),
        ('token_blacklist', '0008_migrate_to_bigautofield'),
        ('token_blacklist', '0010_fix_migrate_to_bigautofield'),
    ]
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.CreateModel(
            name='OutstandingToken',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('token', models.TextField()),
                ('created_at', models.DateTimeField(blank=True, null=True)),
                ('expires_at', models.DateTimeField()),
                ('user', models.ForeignKey(blank=True, null=True, on_delete=models.CASCADE,
                                           to=settings.AUTH_USER_MODEL)),
                ('jti', models.CharField(max_length=255, unique=True)),
            ],
            options={'ordering': ('user',)},
        ),
        migrations.CreateModel(
            name='BlacklistedToken',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('blacklisted_at', models.DateTimeField(auto_now_add=True)),
                ('token', models.OneToOneField(on_delete=models.CASCADE,
                                               to='token_blacklist.OutstandingToken')),
            ],
        ),
    ]
