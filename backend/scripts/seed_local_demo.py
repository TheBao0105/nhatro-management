"""Local SQL Server demo. Preview by default, insert only with --apply."""
import argparse
import os
import secrets
import sys
from collections import Counter
from contextlib import ExitStack
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import django

if __name__ == '__main__' and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connections, transaction
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone

from config.db_router import ServiceDatabaseRouter
from services.billing_notification_service.models import Invoice, Notification
from services.contract_service.models import Contract, ContractEvent, ContractTerm, DepositEntry
from services.property_service.models import Property, Room, MaintenanceRequest, MaintenanceHistory
from services.tenant_service.models import TenantProfile, RentalHistory

User = get_user_model()
NAMES = ['Lê Minh An', 'Trần Ngọc Vy', 'Phạm Hải Nam', 'Võ Thu Hà',
         'Đặng Quốc Huy', 'Nguyễn Thanh Mai']


def preflight():
    if not settings.DEBUG:
        raise SystemExit('Demo data requires DEBUG=True.')
    for app, alias in ServiceDatabaseRouter.APP_TO_DB.items():
        db = connections[alias]
        config = db.settings_dict
        service = 'identity' if alias == 'default' else alias[:-3]
        name = f'nhatro_{service}_db'
        if (config['ENGINE'], config['HOST'], config['NAME']) != ('mssql', r'.\SQLEXPRESS', name) or config['USER']:
            raise SystemExit(f'Unexpected local database for {alias}. Stopping.')
        with db.cursor() as cursor:
            cursor.execute('SELECT DB_NAME()')
            if cursor.fetchone()[0] != name:
                raise SystemExit(f'Database mismatch: {alias}')
        loader = MigrationLoader(db)
        loader.check_consistent_history(db)
        pending = [key for key in loader.disk_migrations
                   if key[0] == app and key not in loader.applied_migrations]
        if pending:
            raise SystemExit(f'Missing migrations in {name}: {pending}. Run run_all.bat --migrate.')
        print(name, 'OK')
    if (User.objects.filter(username__startswith='qn_demo_').exists()
            or Property.objects.filter(code__startswith='QNDEMO').exists()
            or TenantProfile.objects.filter(email__startswith='qn_demo_').exists()
            or Contract.objects.filter(contract_number__startswith='QNHD').exists()
            or Invoice.objects.filter(invoice_code__startswith='QNINV').exists()):
        raise SystemExit('Existing demo records found. No changes made.')


def populate(apply, password):
    counts = Counter()
    today = timezone.localdate()
    month = today.replace(day=1)
    previous = (month - timedelta(days=1)).replace(day=1)
    start = (previous - timedelta(days=1)).replace(day=1)

    def add(model, **fields):
        obj = model(**fields)
        if model is User:
            if apply:
                obj.set_password(password)
            else:
                obj.set_unusable_password()
        if model is Invoice:
            obj.calculate()
        obj.clean_fields(exclude=[f.name for f in model._meta.fields if f.is_relation])
        counts[model.__name__] += 1
        if apply:
            obj.save(force_insert=True)
        else:
            obj.pk = counts[model.__name__]
        return obj

    def account(username, name, role, index):
        first, last = name.rsplit(' ', 1)
        return add(User, username=username, first_name=first, last_name=last, role=role,
                   email=f'{username}@example.invalid', phone_number=f'09000081{index:02d}')

    for site, (name, address, owner_name) in enumerate([
        ('Nhà trọ An Phú', '18 Nguyễn Văn Cừ', 'Lê Hoàng Minh'),
        ('Nhà trọ Biển Xanh', '42 Tây Sơn', 'Trần Thị Lan'),
    ], 1):
        owner = account(f'qn_demo_chu{site}', owner_name, 'LANDLORD', site)
        prop = add(Property, code=f'QNDEMO{site}', name=name, address=address,
                   owner_id=owner.pk, ward='Nguyễn Văn Cừ', district='Quy Nhơn',
                   city='Bình Định', total_floors=2, status='ACTIVE',
                   electricity_rate=3500, water_rate=15000, internet_rate=80000)
        for idx, number in enumerate(['101', '102', '103', '201', '202', '203']):
            rent = Decimal(1800000 + 200000 * idx + 100000 * site)
            person = None
            if idx < 3:
                n = (site - 1) * 3 + idx + 1
                person = account(f'qn_demo_khach{n}', NAMES[n - 1], 'TENANT', 10 + n)
            room = add(Room, property=prop, code=f'{prop.code}-{number}', room_number=number,
                       floor=int(number[0]), room_type='SINGLE' if idx < 3 else 'STUDIO',
                       area=18 + idx * 2, rent_price=rent, deposit_amount=rent,
                       max_occupants=1 if idx == 1 else 2, current_occupants=int(bool(person)),
                       status=['OCCUPIED', 'FULL', 'OCCUPIED', 'AVAILABLE', 'MAINTENANCE', 'AVAILABLE'][idx],
                       tenant_name=person.full_name if person else '',
                       tenant_phone=person.phone_number if person else '',
                       initial_electric_reading=100, initial_water_reading=30,
                       amenities='WiFi, máy lạnh, bình nóng lạnh')
            if idx in (0, 4):
                fixing = idx == 4
                reporter = person or owner
                ticket = add(MaintenanceRequest, room=room, code=f'QNBT{site}{number}',
                             title='Thay khóa cửa' if fixing else 'Vòi nước bị rò',
                             description='Khóa bị kẹt khi mở cửa' if fixing else 'Rò nước dưới bồn rửa',
                             reported_by=reporter.full_name, reported_by_id=reporter.pk,
                             priority='HIGH' if fixing else 'MEDIUM',
                             status='IN_PROGRESS' if fixing else 'PENDING',
                             previous_room_status='AVAILABLE' if fixing else None,
                             started_at=timezone.now() if fixing else None)
                add(MaintenanceHistory, maintenance_request=ticket, room=room, action='Tạo yêu cầu',
                    previous_status='', new_status='PENDING', performed_by=reporter.full_name)
                if fixing:
                    add(MaintenanceHistory, maintenance_request=ticket, room=room, action='Bắt đầu sửa',
                        previous_status='PENDING', new_status='IN_PROGRESS', performed_by=owner.full_name)
            if not person:
                continue
            tenant = add(TenantProfile, user_id=person.pk, landlord_id=owner.pk, room_id=room.pk,
                         full_name=person.full_name, phone_number=person.phone_number,
                         email=person.email, status='ACTIVE', hometown='Quy Nhơn')
            contract = add(Contract, contract_number=f'QNHD{site}{number}', room_id=room.pk,
                           tenant_id=tenant.pk, landlord_id=owner.pk, start_date=start,
                           end_date=today + timedelta(days=12 if idx == 2 else 270),
                           rental_price=rent, deposit_amount=rent, status='ACTIVE')
            add(RentalHistory, tenant=tenant, room_id=room.pk, contract_id=contract.pk, move_in_date=start)
            add(ContractTerm, contract=contract, effective_from=start, monthly_rent=rent)
            add(DepositEntry, contract=contract, entry_type='RECEIPT', amount=rent,
                method='CASH', entry_date=start, actor_id=owner.pk)
            for event in ('CREATED', 'ACTIVATED', 'DEPOSIT_RECEIPT'):
                add(ContractEvent, contract=contract, actor_id=owner.pk, event_type=event)
            for period, date in enumerate([previous, month]):
                status = ('OVERDUE' if idx == 2 else 'PAID') if not period else (
                    'PAID' if idx == 1 else 'UNPAID')
                electric, water = 70 + idx * 12, 4 + idx
                invoice = add(Invoice, invoice_code=f'QNINV{site}{number}{date:%Y%m}',
                              room_id=room.pk, contract_id=contract.pk, tenant_id=tenant.pk,
                              landlord_id=owner.pk, recipient_id=person.pk,
                              billing_month=date.month, billing_year=date.year, room_fee=rent,
                              electricity_old_num=100 + period * electric,
                              electricity_new_num=100 + (period + 1) * electric,
                              electricity_unit_price=prop.electricity_rate,
                              water_old_num=30 + period * water, water_new_num=30 + (period + 1) * water,
                              water_unit_price=prop.water_rate, other_service_cost=prop.internet_rate,
                              status=status, paid_at=timezone.now() if status == 'PAID' else None,
                              payment_method='CASH' if status == 'PAID' else '',
                              due_date=today + timedelta(days=5) if period else date.replace(day=5))
                if invoice.total_amount != rent + electric * 3500 + water * 15000 + 80000:
                    raise ValueError(invoice.invoice_code)
                add(Notification, user_id=person.pk, created_by_id=owner.pk, category='INVOICE',
                    reference_id=invoice.pk, room_id=invoice.room_id, title=f'Hóa đơn tháng {date:%m/%Y} phòng {number}',
                    content=f'Tổng tiền {invoice.total_amount:,.0f} đồng.', is_read=status == 'PAID')
    return dict(counts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    expected = populate(False, None)
    print('Preview:', expected)
    if args.apply:
        preflight()
        password = 'Qn!' + secrets.token_urlsafe(12) + '7'
        # Separate service transactions. Commit identity last.
        with ExitStack() as stack:
            for alias in ServiceDatabaseRouter.APP_TO_DB.values():
                stack.enter_context(transaction.atomic(using=alias))
            if populate(True, password) != expected:
                raise RuntimeError('Row count mismatch')
        print('Inserted. Login: qn_demo_chu1..2, qn_demo_khach1..6')
        print('Demo password:', password)
