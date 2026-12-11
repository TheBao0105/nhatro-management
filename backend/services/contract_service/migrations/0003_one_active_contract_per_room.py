from django.db import migrations, models


def check_existing_contracts(apps, schema_editor):
    contract = apps.get_model('contract_service', 'Contract')
    duplicates = (
        contract.objects.using(schema_editor.connection.alias)
        .filter(status__in=('ACTIVE', 'EXTENDED'))
        .values('room_id')
        .annotate(total=models.Count('pk'))
        .filter(total__gt=1)
        .order_by('room_id')
    )
    room_ids = list(duplicates.values_list('room_id', flat=True)[:10])
    if room_ids:
        rooms = ', '.join(map(str, room_ids))
        raise RuntimeError(f'Có nhiều hợp đồng hiệu lực cho cùng phòng. Kiểm tra các room_id: {rooms}.')


class Migration(migrations.Migration):
    dependencies = [('contract_service', '0002_contract_events_termination')]

    operations = [
        migrations.RunPython(check_existing_contracts, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='contract',
            constraint=models.UniqueConstraint(
                fields=['room_id'],
                condition=models.Q(status__in=('ACTIVE', 'EXTENDED')),
                name='uq_contract_active_room',
            ),
        ),
    ]
