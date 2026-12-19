from datetime import timedelta
from decimal import Decimal
from unittest import mock

import requests
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from common.service_client import DependencyUnavailable
from common.testing import fake_http_response, jwt_client, patch_tenant_links, tenant_link
from services.contract_service import integrations, rules
from services.contract_service.integrations import Conflict
from services.contract_service.models import (Contract, ContractStatus, DepositEntry, DepositEntryType)


class ContractAPITestBase(TestCase):
    """Giả lập Property / Tenant / Billing (các service khác) để test riêng Contract Service."""

    def setUp(self):
        self.client = jwt_client(10, 'LANDLORD')
        self.today = timezone.localdate()
        self.room_check = mock.patch(
            'services.contract_service.integrations.verify_room_for_contract',
            return_value={'status': 'AVAILABLE', 'can_rent': True}).start()
        self.tenant_check = mock.patch(
            'services.contract_service.integrations.verify_tenant_for_contract',
            return_value=tenant_link(5, 50, room_id=None, landlord_id=10)).start()
        self.debt = mock.patch(
            'services.contract_service.integrations.outstanding_debt', return_value=Decimal('0')).start()
        # Xem trước và quyết toán phải dùng cùng số dư giả lập, kể cả khi Billing đang chạy.
        self.enterContext(mock.patch('services.contract_service.billing.command', side_effect=self.billing_command))
        self.enterContext(mock.patch('requests.Session.request', side_effect=AssertionError(
            'ContractAPITestBase không được gọi HTTP ra ngoài.')))
        # Đồng bộ sang Property / Tenant: mặc định giả lập thành công, test riêng kiểm tra chi tiết.
        self.sync = mock.patch(
            'services.contract_service.integrations.sync_occupancy',
            return_value={'room': {'status': 'SYNCED', 'detail': ''},
                          'tenant': {'status': 'SYNCED', 'detail': ''}, 'ok': True}).start()
        self.addCleanup(mock.patch.stopall)

    def billing_command(self, user, contract, action, **params):
        if action == 'reserve':
            return {'ok': True, 'balance': str(self.debt(user, contract.pk))}
        self.assertIn(action, ('release', 'finish'))
        return {'ok': True}

    def payload(self, **kw):
        data = {'room_id': 1, 'tenant_id': 5, 'start_date': str(self.today - timedelta(days=40)),
                'end_date': str(self.today + timedelta(days=180)), 'rental_price': '3000000',
                'deposit_amount': '3000000'}
        data.update(kw)
        return data

    def create(self, **kw):
        res = self.client.post('/api/contracts/', self.payload(**kw), format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        return res.data

    def event_types(self, cid):
        return [e['event_type'] for e in self.client.get(f'/api/contracts/{cid}/history/').data]

    def receive_deposit(self, cid, amount='3000000', **kw):
        res = self.client.post(f'/api/contracts/{cid}/deposits/', {'amount': amount, **kw}, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        return res.data

    def orm_contract(self, number, room_id, end_offset, status_=ContractStatus.ACTIVE, **kw):
        values = dict(contract_number=number, room_id=room_id, tenant_id=5, landlord_id=10,
                      start_date=self.today - timedelta(days=100), end_date=self.today + timedelta(days=end_offset),
                      rental_price=Decimal('3000000'), deposit_amount=0, status=status_)
        values.update(kw)
        return Contract.objects.create(**values)


class CreateAndViewTests(ContractAPITestBase):
    def test_create_active_logs_events_and_first_price_term(self):
        data = self.create()
        self.assertTrue(data['contract_number'].startswith('HD'))
        self.assertEqual((data['landlord_id'], data['status']), (10, ContractStatus.ACTIVE))
        self.assertEqual([(t['monthly_rent'], t['effective_to']) for t in data['terms']], [('3000000.00', None)])
        self.assertEqual(data['current_rent'], '3000000.00')
        self.assertEqual(data['deposit']['status'], rules.DEPOSIT_UNPAID)
        self.assertEqual(self.event_types(data['id']), ['ACTIVATED', 'CREATED'])
        self.room_check.assert_called_once()
        self.assertTrue(self.room_check.call_args.kwargs['require_rentable'])

    def test_draft_does_not_need_rentable_room_and_is_not_running(self):
        data = self.create(status='DRAFT')
        self.assertFalse(self.room_check.call_args.kwargs['require_rentable'])
        self.assertIsNone(data['expiry_state'])
        self.assertEqual(self.event_types(data['id']), ['CREATED'])

    def test_validation(self):
        bad = [
            {'end_date': str(self.today - timedelta(days=40))},      # kết thúc không sau bắt đầu
            {'deposit_amount': '-1'},                                  # cọc âm
            {'rental_price': '0'},
            {'billing_day_of_month': 29},
            {'status': 'TERMINATED'},
        ]
        for extra in bad:
            res = self.client.post('/api/contracts/', self.payload(**extra), format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, extra)
        self.assertEqual(Contract.objects.count(), 0)

    def test_one_occupying_contract_per_room(self):
        self.create()
        res = self.client.post('/api/contracts/', self.payload(), format='json')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        draft = self.create(status='DRAFT')  # nháp thì được
        res = self.client.post(f'/api/contracts/{draft["id"]}/activate/')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Contract.objects.filter(status=ContractStatus.ACTIVE).count(), 1)

    def test_database_rejects_two_occupying_contracts_in_same_room(self):
        self.orm_contract('A', 7, 30)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.orm_contract('B', 7, 30, ContractStatus.TERMINATING)
        self.orm_contract('C', 7, 30, ContractStatus.TERMINATED)  # đã kết thúc: không chiếm phòng
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.orm_contract('D', 8, 0, start_date=self.today, end_date=self.today)  # end phải sau start

    def test_room_and_tenant_checks_block_creation(self):
        self.room_check.side_effect = Conflict('Phòng đang bảo trì.')
        res = self.client.post('/api/contracts/', self.payload(), format='json')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.room_check.side_effect = None
        self.tenant_check.side_effect = ValidationError({'tenant_id': 'không thuộc phạm vi'})
        res = self.client.post('/api/contracts/', self.payload(), format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.room_check.side_effect = DependencyUnavailable('Property Service không phản hồi')
        self.tenant_check.side_effect = None
        res = self.client.post('/api/contracts/', self.payload(), format='json')
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(Contract.objects.count(), 0)

    def test_admin_creates_on_behalf_of_tenants_landlord(self):
        admin = jwt_client(1, 'ADMIN')
        self.tenant_check.return_value = tenant_link(5, 50, landlord_id=77)
        res = admin.post('/api/contracts/', self.payload(), format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data['landlord_id'], 77)
        self.tenant_check.return_value = tenant_link(5, 50, landlord_id=None)
        res = admin.post('/api/contracts/', self.payload(room_id=2), format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_rules(self):
        active = self.create()
        url = f'/api/contracts/{active["id"]}/'
        res = self.client.patch(url, {'rental_price': '1'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)  # đổi giá phải qua gia hạn
        res = self.client.patch(url, {'status': 'TERMINATED'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        res = self.client.patch(url, {'terms_and_conditions': 'Không nuôi thú cưng'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['terms_and_conditions'], 'Không nuôi thú cưng')

        draft = self.create(room_id=2, status='DRAFT')
        res = self.client.patch(f'/api/contracts/{draft["id"]}/', {'rental_price': '3500000'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual([t['monthly_rent'] for t in res.data['terms']], ['3500000.00'])

    def test_delete_only_draft_without_history(self):
        active = self.create()
        self.assertEqual(self.client.delete(f'/api/contracts/{active["id"]}/').status_code,
                         status.HTTP_409_CONFLICT)
        draft = self.create(room_id=2, status='DRAFT')
        self.assertEqual(self.client.delete(f'/api/contracts/{draft["id"]}/').status_code,
                         status.HTTP_204_NO_CONTENT)
        self.assertFalse(Contract.objects.filter(pk=draft['id']).exists())


class ExtendTests(ContractAPITestBase):
    def test_extend_without_price_change(self):
        data = self.create()
        new_end = str(self.today + timedelta(days=365))
        res = self.client.post(f'/api/contracts/{data["id"]}/extend/', {'new_end_date': new_end}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual((res.data['status'], res.data['end_date']), (ContractStatus.EXTENDED, new_end))
        self.assertEqual(len(res.data['terms']), 1)
        self.assertEqual(self.event_types(data['id'])[0], 'EXTENDED')

    def test_extend_must_move_end_date_forward(self):
        data = self.create()
        for bad in (data['end_date'], str(self.today)):
            res = self.client.post(f'/api/contracts/{data["id"]}/extend/', {'new_end_date': bad}, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, bad)

    def test_price_change_adds_a_term_instead_of_editing_history(self):
        data = self.create()
        old_end = self.today + timedelta(days=180)
        new_end = old_end + timedelta(days=365)
        res = self.client.post(f'/api/contracts/{data["id"]}/renew/',
                               {'new_end_date': str(new_end), 'rental_price': '3500000'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        terms = [(t['monthly_rent'], t['effective_from'], t['effective_to']) for t in res.data['terms']]
        self.assertEqual(terms, [
            ('3000000.00', str(self.today - timedelta(days=40)), str(old_end)),
            ('3500000.00', str(old_end + timedelta(days=1)), None)])
        self.assertEqual(res.data['rental_price'], '3500000.00')
        self.assertEqual(res.data['current_rent'], '3000000.00')  # giá mới chưa tới ngày áp dụng

    def test_price_change_cannot_be_retroactive(self):
        data = self.create()
        res = self.client.post(f'/api/contracts/{data["id"]}/extend/', {
            'new_end_date': str(self.today + timedelta(days=400)), 'rental_price': '1',
            'rent_effective_from': str(self.today)}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('rent_effective_from', res.data)
        self.assertEqual(Contract.objects.get(pk=data['id']).rental_price, Decimal('3000000'))

    def test_overdue_contract_is_flagged_not_ended_and_can_be_extended(self):
        contract = self.orm_contract('OVD', 3, -4)
        res = self.client.get(f'/api/contracts/{contract.pk}/')
        self.assertEqual((res.data['status'], res.data['is_overdue'], res.data['overdue_days']),
                         (ContractStatus.ACTIVE, True, 4))
        res = self.client.post(f'/api/contracts/{contract.pk}/extend/',
                               {'new_end_date': str(self.today + timedelta(days=60))}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertFalse(res.data['is_overdue'])

    def test_cannot_extend_draft_or_terminated(self):
        draft = self.create(status='DRAFT')
        done = self.orm_contract('DONE', 4, 10, ContractStatus.TERMINATED)
        for cid in (draft['id'], done.pk):
            res = self.client.post(f'/api/contracts/{cid}/extend/',
                                   {'new_end_date': str(self.today + timedelta(days=900))}, format='json')
            self.assertEqual(res.status_code, status.HTTP_409_CONFLICT, cid)


class DepositTests(ContractAPITestBase):
    def test_receive_deposit_updates_summary_and_logs(self):
        data = self.create()
        res = self.receive_deposit(data['id'], '1000000', method='CASH')
        self.assertEqual((res['summary']['received'], res['summary']['status']), ('1000000.00', 'PARTIAL'))
        res = self.receive_deposit(data['id'], '2000000', method='TRANSFER')
        self.assertEqual((res['summary']['balance'], res['summary']['status']), ('3000000.00', 'HELD'))
        ledger = self.client.get(f'/api/contracts/{data["id"]}/deposits/').data
        self.assertEqual(len(ledger['entries']), 2)
        self.assertEqual(ledger['summary']['required'], '3000000.00')
        self.assertEqual(self.event_types(data['id']).count('DEPOSIT_RECEIPT'), 2)
        self.assertEqual(self.client.get('/api/contracts/summary/').data['deposit_held_total'], '3000000.00')

    def test_cannot_exceed_agreed_deposit(self):
        data = self.create()
        self.receive_deposit(data['id'], '2500000')
        res = self.client.post(f'/api/contracts/{data["id"]}/deposits/', {'amount': '600000'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(DepositEntry.objects.count(), 1)
        for bad in ('0', '-5'):
            res = self.client.post(f'/api/contracts/{data["id"]}/deposits/', {'amount': bad}, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, bad)

    def test_retry_with_same_operation_id_does_not_double_charge(self):
        data = self.create()
        first = self.receive_deposit(data['id'], '1000000', operation_id='op-1')
        again = self.client.post(f'/api/contracts/{data["id"]}/deposits/',
                                 {'amount': '1000000', 'operation_id': 'op-1'}, format='json')
        self.assertEqual(again.status_code, status.HTTP_200_OK, again.data)
        self.assertTrue(again.data['replayed'])
        self.assertEqual(again.data['entry']['id'], first['entry']['id'])
        header = self.client.post(f'/api/contracts/{data["id"]}/deposits/', {'amount': '1000000'},
                                  format='json', HTTP_IDEMPOTENCY_KEY='op-1')
        self.assertEqual(header.status_code, status.HTTP_200_OK)
        self.assertEqual(DepositEntry.objects.count(), 1)
        other = self.client.post(f'/api/contracts/{data["id"]}/deposits/',
                                 {'amount': '500000', 'operation_id': 'op-1'}, format='json')
        self.assertEqual(other.status_code, status.HTTP_409_CONFLICT)

    def test_deposit_only_for_draft_or_running_contract(self):
        done = self.orm_contract('DONE', 4, 10, ContractStatus.TERMINATED, deposit_amount=1000)
        res = self.client.post(f'/api/contracts/{done.pk}/deposits/', {'amount': '100'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        draft = self.create(status='DRAFT')
        self.receive_deposit(draft['id'], '1000000')

    def test_only_managers_write_deposits(self):
        data = self.create()
        links = {50: [tenant_link(5, 50, landlord_id=10)]}
        tenant = jwt_client(50, 'TENANT')
        with patch_tenant_links(links):
            self.assertEqual(tenant.get(f'/api/contracts/{data["id"]}/deposits/').status_code, status.HTTP_200_OK)
            res = tenant.post(f'/api/contracts/{data["id"]}/deposits/', {'amount': '1'}, format='json')
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class TerminateAndSettleTests(ContractAPITestBase):
    def terminating(self, received='3000000', **kw):
        data = self.create(**kw)
        if received:
            self.receive_deposit(data['id'], received)
        res = self.client.post(f'/api/contracts/{data["id"]}/terminate/', {'reason': 'Chuyển đi'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['status'], ContractStatus.TERMINATING)
        return data['id'], res.data

    def test_terminate_holds_room_until_settled(self):
        cid, res = self.terminating()
        self.assertEqual(res['terminated_at'], str(self.today))
        _, days = rules.final_period(self.today - timedelta(days=40), self.today)
        self.assertEqual(res['final_period']['billable_days'], days)
        # phòng vẫn bị giữ: không lập được hợp đồng mới, không gia hạn / chấm dứt lại
        self.assertEqual(self.client.post('/api/contracts/', self.payload(), format='json').status_code,
                         status.HTTP_409_CONFLICT)
        self.assertEqual(self.client.post(f'/api/contracts/{cid}/terminate/', {}, format='json').status_code,
                         status.HTTP_409_CONFLICT)
        self.assertEqual(self.client.post(f'/api/contracts/{cid}/extend/', {
            'new_end_date': str(self.today + timedelta(days=900))}, format='json').status_code,
                         status.HTTP_409_CONFLICT)
        self.assertEqual(self.client.patch(f'/api/contracts/{cid}/', {'terms_and_conditions': 'x'},
                                           format='json').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.event_types(cid)[0], 'DEPARTURE')

    def test_departure_date_rules(self):
        data = self.create()
        url = f'/api/contracts/{data["id"]}/terminate/'
        for bad in (str(self.today + timedelta(days=1)), str(self.today - timedelta(days=41))):
            res = self.client.post(url, {'terminated_at': bad}, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, bad)
        self.assertEqual(Contract.objects.get(pk=data['id']).status, ContractStatus.ACTIVE)

    def test_billable_days_mismatch_returns_409_and_keeps_status(self):
        data = self.create()
        _, days = rules.final_period(self.today - timedelta(days=40), self.today)
        res = self.client.post(f'/api/contracts/{data["id"]}/terminate/', {'billable_days': days + 1}, format='json')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res.data['billable_days'], days)
        self.assertEqual(Contract.objects.get(pk=data['id']).status, ContractStatus.ACTIVE)
        res = self.client.post(f'/api/contracts/{data["id"]}/terminate/', {'billable_days': days}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

    def test_settle_deducts_debt_refunds_rest_and_frees_room(self):
        cid, _ = self.terminating('3000000')
        self.debt.return_value = Decimal('1000000')
        preview = self.client.get(f'/api/contracts/{cid}/settlement-preview/')
        self.assertEqual((preview.data['offset'], preview.data['refund'], preview.data['status']),
                         ('1000000.00', '2000000.00', 'READY'))
        res = self.client.post(f'/api/contracts/{cid}/settle/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['status'], ContractStatus.TERMINATED)
        self.assertEqual((res.data['settlement_refund'], res.data['settlement_extra_due'], res.data['ended_with_debt']),
                         ('2000000.00', '0.00', False))
        self.assertEqual((res.data['deposit']['balance'], res.data['deposit']['status']), ('0.00', 'SETTLED'))
        self.assertEqual(self.event_types(cid)[:3], ['TERMINATED', 'DEPOSIT_REFUND', 'DEPOSIT_OFFSET'])
        kinds = sorted(DepositEntry.objects.filter(contract_id=cid).values_list('entry_type', flat=True))
        self.assertEqual(kinds, [DepositEntryType.OFFSET, DepositEntryType.RECEIPT, DepositEntryType.REFUND])
        # sau quyết toán: không thu thêm cọc, không quyết toán lại, phòng được giải phóng
        self.assertEqual(self.client.post(f'/api/contracts/{cid}/deposits/', {'amount': '1'},
                                          format='json').status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(self.client.post(f'/api/contracts/{cid}/settle/', {}, format='json').status_code,
                         status.HTTP_409_CONFLICT)
        self.create()

    def test_debt_beyond_deposit_waits_unless_ended_with_debt(self):
        cid, _ = self.terminating('3000000')
        self.debt.return_value = Decimal('5000000')
        res = self.client.post(f'/api/contracts/{cid}/settle/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual((res.data['status'], res.data['extra_due']), ('WAITING', '2000000.00'))
        contract = Contract.objects.get(pk=cid)
        self.assertEqual(contract.status, ContractStatus.TERMINATING)  # phòng vẫn bị giữ
        self.assertEqual(DepositEntry.objects.filter(contract_id=cid).count(), 1)  # chưa ghi gì thêm

        res = self.client.post(f'/api/contracts/{cid}/settle/', {'end_with_debt': True}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)  # bắt buộc lý do
        res = self.client.post(f'/api/contracts/{cid}/settle/',
                               {'end_with_debt': True, 'debt_reason': 'Khách bỏ đi'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual((res.data['status'], res.data['ended_with_debt'], res.data['settlement_extra_due'],
                          res.data['settlement_refund']), (ContractStatus.TERMINATED, True, '2000000.00', '0.00'))
        self.assertEqual(self.client.get('/api/contracts/?ended_with_debt=true').data[0]['id'], cid)
        self.assertEqual(self.client.get('/api/contracts/summary/').data['ended_with_debt_contracts'], 1)

    def test_additional_charges_need_a_note_and_reduce_refund(self):
        cid, _ = self.terminating('3000000')
        res = self.client.post(f'/api/contracts/{cid}/settle/', {'additional_charges': '500000'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        res = self.client.post(f'/api/contracts/{cid}/settle/',
                               {'additional_charges': '500000', 'additional_charges_note': 'Hỏng cửa'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['settlement_refund'], '2500000.00')

    def test_terminate_and_settle_in_one_call(self):
        data = self.create(deposit_amount='0')
        res = self.client.post(f'/api/contracts/{data["id"]}/terminate/', {'settle': True}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual((res.data['status'], res.data['settlement']['status']), (ContractStatus.TERMINATED, 'COMPLETED'))
        self.assertEqual(self.event_types(data['id'])[:2], ['TERMINATED', 'DEPARTURE'])

        other = self.create(room_id=2, deposit_amount='1000000')
        self.receive_deposit(other['id'], '1000000')
        self.debt.return_value = Decimal('3000000')
        res = self.client.post(f'/api/contracts/{other["id"]}/terminate/', {'settle': True}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)  # đã ghi nhận ngày rời, quyết toán chờ
        self.assertEqual((res.data['status'], res.data['settlement']['status']), (ContractStatus.TERMINATING, 'WAITING'))

    def test_settle_requires_terminating_and_billing(self):
        data = self.create()
        self.assertEqual(self.client.post(f'/api/contracts/{data["id"]}/settle/', {}, format='json').status_code,
                         status.HTTP_409_CONFLICT)
        cid, _ = self.terminating()
        self.debt.side_effect = DependencyUnavailable('Billing Service không phản hồi')
        res = self.client.post(f'/api/contracts/{cid}/settle/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)  # fail-closed, không quyết toán mù
        self.assertEqual(Contract.objects.get(pk=cid).status, ContractStatus.TERMINATING)


class ExpiryTrackingTests(ContractAPITestBase):
    def setUp(self):
        super().setUp()
        self.soon = self.orm_contract('SOON', 1, 10)
        self.late = self.orm_contract('LATE', 2, -3)
        self.far = self.orm_contract('FAR', 3, 100)
        self.draft = self.orm_contract('DRF', 4, 5, ContractStatus.DRAFT)

    def numbers(self, url):
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        return [c['contract_number'] for c in res.data]

    def test_overdue_filter_and_flags(self):
        self.assertEqual(self.numbers('/api/contracts/?overdue=true'), ['LATE'])
        by_number = {c['contract_number']: c for c in self.client.get('/api/contracts/').data}
        self.assertEqual(by_number['LATE']['expiry_state'], rules.EXPIRY_OVERDUE)
        self.assertEqual(by_number['SOON']['expiry_state'], rules.EXPIRY_SOON)
        self.assertEqual(by_number['FAR']['expiry_state'], rules.EXPIRY_OK)
        self.assertIsNone(by_number['DRF']['expiry_state'])
        self.assertEqual(by_number['SOON']['days_remaining'], 10)

    def test_expiring_list_and_window(self):
        self.assertEqual(self.numbers('/api/contracts/expiring/'), ['SOON'])
        self.assertEqual(self.numbers('/api/contracts/expiring/?days=5'), [])
        self.assertEqual(self.numbers('/api/contracts/expiring/?days=200'), ['SOON', 'FAR'])
        self.assertEqual(self.numbers('/api/contracts/?expiring_within=15'), ['SOON'])
        for bad in ('abc', '-1', '999'):
            self.assertEqual(self.client.get(f'/api/contracts/expiring/?days={bad}').status_code,
                             status.HTTP_400_BAD_REQUEST, bad)

    def test_filters_search_and_ordering(self):
        self.assertEqual(self.numbers('/api/contracts/?status=DRAFT'), ['DRF'])
        self.assertEqual(sorted(self.numbers('/api/contracts/?status=ACTIVE_ALL')), ['FAR', 'LATE', 'SOON'])
        self.assertEqual(self.numbers('/api/contracts/?search=far'), ['FAR'])
        self.assertEqual(self.numbers('/api/contracts/?room_id=2'), ['LATE'])
        self.assertEqual(self.numbers('/api/contracts/?status=ACTIVE_ALL&ordering=end_date'), ['LATE', 'SOON', 'FAR'])
        self.assertEqual(self.client.get('/api/contracts/?room_id=abc').status_code, status.HTTP_400_BAD_REQUEST)

    def test_summary(self):
        data = self.client.get('/api/contracts/summary/').data
        self.assertEqual((data['total_contracts'], data['active_contracts'], data['overdue_active_contracts'],
                          data['expiring_soon_contracts'], data['draft_contracts']), (4, 2, 1, 1, 1))


class ScopeAndPermissionTests(ContractAPITestBase):
    """Phạm vi dữ liệu theo vai trò (E1) và quyền ghi: chỉ ADMIN / LANDLORD."""

    def setUp(self):
        super().setUp()
        self.mine = self.orm_contract('C-MINE', 1, 90)
        self.same_landlord = self.orm_contract('C-L10', 2, 90, tenant_id=6)
        self.foreign = self.orm_contract('C-L99', 9, 90, tenant_id=7, landlord_id=99)
        self.links = {50: [tenant_link(5, 50, room_id=1, landlord_id=10)]}

    def numbers(self, res):
        self.assertEqual(res.status_code, status.HTTP_200_OK, getattr(res, 'data', None))
        return sorted(c['contract_number'] for c in res.data)

    def test_admin_sees_all_landlord_sees_own(self):
        self.assertEqual(self.numbers(jwt_client(1, 'ADMIN').get('/api/contracts/')), ['C-L10', 'C-L99', 'C-MINE'])
        self.assertEqual(self.numbers(self.client.get('/api/contracts/')), ['C-L10', 'C-MINE'])
        self.assertEqual(self.client.get(f'/api/contracts/{self.foreign.id}/').status_code, status.HTTP_404_NOT_FOUND)
        # không thao tác được hợp đồng của chủ trọ khác
        for action_name in ('activate', 'extend', 'renew', 'terminate', 'settle', 'sync', 'deposits'):
            res = self.client.post(f'/api/contracts/{self.foreign.id}/{action_name}/', {}, format='json')
            self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND, action_name)

    def test_tenant_sees_only_own_contracts_and_cannot_write(self):
        tenant = jwt_client(50, 'TENANT')
        with patch_tenant_links(self.links):
            self.assertEqual(self.numbers(tenant.get('/api/contracts/')), ['C-MINE'])
            self.assertEqual(tenant.get(f'/api/contracts/{self.mine.id}/').status_code, status.HTTP_200_OK)
            self.assertEqual(tenant.get(f'/api/contracts/{self.mine.id}/history/').status_code, status.HTTP_200_OK)
            self.assertEqual(tenant.get(f'/api/contracts/{self.same_landlord.id}/').status_code,
                             status.HTTP_404_NOT_FOUND)
            self.assertEqual(self.numbers(tenant.get('/api/contracts/?tenant_id=6')), [])  # lọc không mở rộng phạm vi
            self.assertEqual(tenant.get('/api/contracts/summary/').data['total_contracts'], 1)
            writes = [('post', '/api/contracts/', self.payload(room_id=5)),
                      ('patch', f'/api/contracts/{self.mine.id}/', {'terms_and_conditions': 'x'}),
                      ('delete', f'/api/contracts/{self.mine.id}/', None),
                      ('post', f'/api/contracts/{self.mine.id}/extend/',
                       {'new_end_date': str(self.today + timedelta(days=400))}),
                      ('post', f'/api/contracts/{self.mine.id}/terminate/', {}),
                      ('post', f'/api/contracts/{self.mine.id}/settle/', {}),
                      ('get', f'/api/contracts/{self.mine.id}/settlement-preview/', None),
                      ('post', f'/api/contracts/{self.mine.id}/activate/', {}),
                      ('post', f'/api/contracts/{self.mine.id}/sync/', {}),
                      ('post', f'/api/contracts/{self.mine.id}/deposits/', {'amount': '1000000'})]
            for method, url, body in writes:
                res = getattr(tenant, method)(url, body, format='json') if body is not None else getattr(
                    tenant, method)(url)
                self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, (method, url))
        with patch_tenant_links(self.links):  # trùng số với tenant_id nhưng không có liên kết: không thấy gì
            self.assertEqual(self.numbers(jwt_client(5, 'TENANT').get('/api/contracts/')), [])

    def test_tenant_lookup_real_http_path_and_fail_closed(self):
        tenant = jwt_client(50, 'TENANT')
        with mock.patch('common.service_client.requests.get',
                        return_value=fake_http_response(200, self.links[50])) as fake:
            self.assertEqual(self.numbers(tenant.get('/api/contracts/')), ['C-MINE'])
        self.assertEqual(fake.call_args.args[0], 'http://127.0.0.1:8003/api/tenants/links/')
        with mock.patch('common.service_client.requests.get', side_effect=requests.exceptions.Timeout()):
            self.assertEqual(tenant.get('/api/contracts/').status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_staff_and_anonymous_cannot_write(self):
        with patch_tenant_links({}):
            staff = jwt_client(300, 'STAFF')
            self.assertEqual(self.numbers(staff.get('/api/contracts/')), [])
            res = staff.post(f'/api/contracts/{self.mine.id}/terminate/', {}, format='json')
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        anon = APIClient()
        self.assertEqual(anon.post('/api/contracts/', self.payload(), format='json').status_code,
                         status.HTTP_401_UNAUTHORIZED)


class IntegrationPolicyTests(TestCase):
    """integrations.py với HTTP giả (đường gọi thật qua common.service_client)."""

    def user(self):
        return mock.Mock(token='abc', id=10)

    def room_response(self, room_status, can_rent=True, reason=''):
        return fake_http_response(200, {'status': room_status, 'can_rent': can_rent, 'reason': reason})

    def test_blocked_rooms_are_rejected_but_occupied_is_left_to_contract_service(self):
        user = self.user()
        for blocked in ('MAINTENANCE', 'INACTIVE'):
            with mock.patch('common.service_client.requests.get', return_value=self.room_response(
                    blocked, False, 'Phòng không dùng được')):
                with self.assertRaises(Conflict):
                    integrations.verify_room_for_contract(user, 1, require_rentable=True)
        with mock.patch('common.service_client.requests.get', return_value=self.room_response(
                'AVAILABLE', False, 'Nhà trọ đang ngừng hoạt động')):
            with self.assertRaises(Conflict):
                integrations.verify_room_for_contract(user, 1, require_rentable=True)
        with mock.patch('common.service_client.requests.get', return_value=self.room_response('OCCUPIED', False)):
            integrations.verify_room_for_contract(user, 1, require_rentable=True)  # BR-01 do Contract quyết định
        with mock.patch('common.service_client.requests.get', return_value=self.room_response('MAINTENANCE', False)):
            integrations.verify_room_for_contract(user, 1, require_rentable=False)  # nháp: chỉ cần phòng hợp lệ

    def test_unknown_room_and_service_down(self):
        user = self.user()
        with mock.patch('common.service_client.requests.get', return_value=fake_http_response(404, {})) as fake:
            with self.assertRaises(ValidationError):
                integrations.verify_room_for_contract(user, 1, require_rentable=True)
        self.assertEqual(fake.call_args.args[0], 'http://127.0.0.1:8002/api/rooms/1/check_rentable/')
        with mock.patch('common.service_client.requests.get', side_effect=requests.exceptions.ConnectionError()):
            with self.assertRaises(DependencyUnavailable):
                integrations.verify_room_for_contract(user, 1, require_rentable=True)

    def test_tenant_must_be_in_callers_scope(self):
        user = self.user()
        with patch_tenant_links({10: [tenant_link(5, 50, landlord_id=10)]}):
            self.assertEqual(integrations.verify_tenant_for_contract(user, 5)['tenant_id'], 5)
            with self.assertRaises(ValidationError):
                integrations.verify_tenant_for_contract(user, 6)

    def test_outstanding_debt_sums_unpaid_invoices_only(self):
        invoices = [{'status': 'UNPAID', 'total_amount': '1000000.00'}, {'status': 'OVERDUE', 'total_amount': '500000'},
                    {'status': 'PAID', 'total_amount': '900000'}, {'status': 'CANCELLED', 'total_amount': '700000'}]
        with mock.patch('common.service_client.requests.get', return_value=fake_http_response(200, invoices)) as fake:
            self.assertEqual(integrations.outstanding_debt(self.user(), 12), Decimal('1500000'))
        self.assertEqual(fake.call_args.args[0], 'http://127.0.0.1:8005/api/billing/invoices/?contract_id=12')
        with mock.patch('common.service_client.requests.get', return_value=fake_http_response(500, {})):
            with self.assertRaises(DependencyUnavailable):
                integrations.outstanding_debt(self.user(), 12)


class OccupancySyncFlowTests(ContractAPITestBase):
    """Khi nào Contract Service đồng bộ phòng / khách sang Property / Tenant."""

    def test_create_active_and_activate_draft_occupy(self):
        data = self.create()
        self.assertTrue(data['sync']['ok'])
        self.assertEqual(self.sync.call_args.args[2:], (True, False))
        self.sync.reset_mock()
        draft = self.create(room_id=2, status='DRAFT')
        self.assertNotIn('sync', draft)
        self.sync.assert_not_called()
        res = self.client.post(f'/api/contracts/{draft["id"]}/activate/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(res.data['sync']['ok'])
        self.sync.assert_called_once()

    def test_terminate_alone_keeps_room_but_settle_releases(self):
        data = self.create()
        self.receive_deposit(data['id'])
        self.sync.reset_mock()
        res = self.client.post(f'/api/contracts/{data["id"]}/terminate/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.sync.assert_not_called()  # khách đã rời nhưng phòng còn bị giữ tới khi quyết toán
        res = self.client.post(f'/api/contracts/{data["id"]}/settle/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(self.sync.call_args.args[2], False)

    def test_settle_waiting_does_not_release(self):
        self.debt.return_value = Decimal('9000000')
        data = self.create()
        self.receive_deposit(data['id'])
        self.client.post(f'/api/contracts/{data["id"]}/terminate/', {}, format='json')
        self.sync.reset_mock()
        res = self.client.post(f'/api/contracts/{data["id"]}/settle/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.sync.assert_not_called()

    def test_other_running_contract_of_tenant_is_reported(self):
        self.orm_contract('HD-OTHER', room_id=77, end_offset=100)  # cùng tenant 5, phòng khác
        data = self.create()
        self.assertTrue(data['sync']['ok'])
        self.assertIs(self.sync.call_args.args[3], True)

    def test_failed_sync_does_not_roll_back_and_can_be_retried(self):
        self.sync.return_value = {'room': {'status': 'FAILED', 'detail': 'Property Service không phản hồi.'},
                                  'tenant': {'status': 'SYNCED', 'detail': ''}, 'ok': False}
        data = self.create()
        self.assertFalse(data['sync']['ok'])
        self.assertEqual(data['status'], ContractStatus.ACTIVE)  # hợp đồng vẫn được lưu
        self.sync.return_value = {'room': {'status': 'SYNCED', 'detail': ''},
                                  'tenant': {'status': 'SYNCED', 'detail': ''}, 'ok': True}
        res = self.client.post(f'/api/contracts/{data["id"]}/sync/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data['sync']['ok'])

    def test_manual_sync_rejected_for_draft_or_terminating(self):
        draft = self.create(status='DRAFT')
        self.assertEqual(self.client.post(f'/api/contracts/{draft["id"]}/sync/').status_code,
                         status.HTTP_409_CONFLICT)


class OccupancySyncHttpTests(TestCase):
    """integrations.sync_occupancy với HTTP giả: payload gửi đi và các trường hợp bỏ qua / lỗi."""

    def setUp(self):
        self.user = mock.Mock(token='abc', id=10)
        self.contract = mock.Mock(pk=1, room_id=7, tenant_id=5)

    def room(self, st):
        return fake_http_response(200, {'status': st, 'can_rent': True})

    def run_sync(self, room_status, occupy, other_running=False, send=None):
        send = send or mock.Mock(return_value=(fake_http_response(200, {}), 'X'))
        with mock.patch('common.service_client.requests.get', return_value=self.room(room_status)), \
                mock.patch('common.service_client.send_json', send):
            return integrations.sync_occupancy(self.user, self.contract, occupy, other_running), send

    def test_occupy_sets_room_occupied_and_tenant_active(self):
        out, send = self.run_sync('AVAILABLE', True)
        self.assertTrue(out['ok'])
        calls = {c.args[0]: c.args for c in send.call_args_list}
        self.assertEqual(calls['property'][2:], ('/api/rooms/7/status/', 'Bearer abc', {'status': 'OCCUPIED'}))
        self.assertEqual(calls['tenant'][4], {'status': 'ACTIVE', 'room_id': 7})

    def test_release_sets_room_available_and_tenant_moved_out(self):
        out, send = self.run_sync('OCCUPIED', False)
        self.assertTrue(out['ok'])
        calls = {c.args[0]: c.args for c in send.call_args_list}
        self.assertEqual(calls['property'][4], {'status': 'AVAILABLE'})
        self.assertEqual(calls['tenant'][4], {'status': 'MOVED_OUT'})

    def test_maintenance_room_and_busy_tenant_are_left_alone(self):
        out, send = self.run_sync('MAINTENANCE', False, other_running=True)
        self.assertEqual((out['room']['status'], out['tenant']['status']), ('SKIPPED', 'SKIPPED'))
        send.assert_not_called()

    def test_already_occupied_is_idempotent(self):
        out, send = self.run_sync('OCCUPIED', True)
        self.assertEqual(out['room']['status'], 'SKIPPED')
        self.assertEqual(out['tenant']['status'], 'SYNCED')

    def test_service_down_is_reported_not_raised(self):
        with mock.patch('common.service_client.requests.get', side_effect=requests.exceptions.ConnectionError()), \
                mock.patch('common.service_client.requests.request', side_effect=requests.exceptions.Timeout()):
            out = integrations.sync_occupancy(self.user, self.contract, True)
        self.assertFalse(out['ok'])
        self.assertEqual((out['room']['status'], out['tenant']['status']), ('FAILED', 'FAILED'))

    def test_rejection_from_target_service_is_failed(self):
        send = mock.Mock(return_value=(fake_http_response(403, {}), 'Property Service'))
        out, _ = self.run_sync('AVAILABLE', True, send=send)
        self.assertFalse(out['ok'])


class RoomClashRegressionTests(ContractAPITestBase):
    """Hai ca của nhóm (nền mới) giữ lại: gia hạn hợp đồng cũ khi phòng đã có hợp đồng khác; ràng buộc ở tầng DB."""

    def test_extend_expired_contract_rejected_when_room_has_active_contract(self):
        expired = self.orm_contract('EXPIRED-1', 1, -1, status_=ContractStatus.EXPIRED)
        self.create()  # phòng 1 đã có hợp đồng hiệu lực
        res = self.client.post(f'/api/contracts/{expired.pk}/extend/',
                               {'new_end_date': str(self.today + timedelta(days=180))}, format='json')
        self.assertIn(res.status_code, (status.HTTP_400_BAD_REQUEST, status.HTTP_409_CONFLICT), res.data)
        expired.refresh_from_db()
        self.assertEqual(expired.status, ContractStatus.EXPIRED)
        self.assertFalse(expired.events.filter(event_type='EXTENDED').exists())

    def test_database_rejects_second_occupying_contract_for_room(self):
        self.orm_contract('ACTIVE-1', 3, 100)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.orm_contract('ACTIVE-2', 3, 100, status_=ContractStatus.EXTENDED)
