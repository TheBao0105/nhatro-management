from django.db import migrations, models


def link_invoice_rooms(apps, schema_editor):
    # Chỉ lấy phòng từ hóa đơn gốc. Hồ sơ hiện tại có thể đã chuyển trọ.
    alias = schema_editor.connection.alias
    notifications = apps.get_model('billing_notification_service', 'Notification')
    invoices = apps.get_model('billing_notification_service', 'Invoice')
    rooms = invoices.objects.using(alias).filter(
        models.Q(recipient_id=models.OuterRef('user_id')) | models.Q(landlord_id=models.OuterRef('user_id')),
        pk=models.OuterRef('reference_id'),
    ).order_by().values('room_id')
    notifications.objects.using(alias).filter(
        category='INVOICE', reference_id__isnull=False, room_id__isnull=True,
    ).update(room_id=models.Subquery(rooms))


class Migration(migrations.Migration):
    dependencies = [('billing_notification_service', '0003_sepay_and_reminders')]
    operations = [
        migrations.AddField(
            model_name='notification',
            name='room_id',
            field=models.PositiveIntegerField(blank=True, null=True, verbose_name='ID phòng khi gửi'),
        ),
        migrations.RunPython(link_invoice_rooms, migrations.RunPython.noop),
    ]
