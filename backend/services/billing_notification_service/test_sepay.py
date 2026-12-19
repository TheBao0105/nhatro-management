import hashlib
import hmac
import json
import os
import time
from contextlib import nullcontext
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.management import call_command, CommandError
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import payments
from .management.commands import configure_sepay


class SignedWebhook:
    owner = 98765
    secret = 'test-only-webhook-key'

    def webhook(self, key, **changes):
        payload = dict(id=16, gateway='TestBank', accountNumber='001234567', transferType='in',
                       transferAmount=199000, content='SEVQR NTR0123456789ABCDEF')
        body = json.dumps({**payload, **changes}).encode()
        stamp = str(int(time.time()))
        signature = hmac.new(key.encode(), stamp.encode() + b'.' + body, hashlib.sha256).hexdigest()
        return self.client.post(f'/api/billing/sepay/{self.owner}/', body, content_type='application/json',
                                HTTP_X_SEPAY_SIGNATURE='sha256=' + signature, HTTP_X_SEPAY_TIMESTAMP=stamp)


class SePayTests(SignedWebhook, SimpleTestCase):
    url = '/api/billing/invoices/sepay-config/'

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(self.settings(BASE_DIR=Path(folder.name)))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.client = APIClient()
        self.login('LANDLORD')

    def login(self, role, uid=98765):
        self.client.force_authenticate(SimpleNamespace(is_authenticated=True, id=uid, role=role))

    def configure(self):
        with patch('builtins.input', side_effect=['TestBank', '001234567', 'Demo', str(self.owner)]), \
                patch.object(configure_sepay, 'getpass', return_value=self.secret):
            call_command('configure_sepay', str(self.owner), stdout=StringIO())

    def test_command_keeps_leading_zeros_and_never_overwrites(self):
        self.configure()
        self.assertEqual(payments.account_for(self.owner)['account'], '001234567')
        with self.assertRaises(CommandError):
            self.configure()
        with patch.dict(os.environ, {'SEPAY_98765_BANK': 'OtherBank'}):
            self.assertIsNone(payments.account_for(self.owner))

    def test_only_own_masked_status_is_returned(self):
        self.configure()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['account_suffix'], '4567')
        self.assertNotIn(self.secret, response.content.decode())
        self.assertNotIn('001234567', response.content.decode())
        self.login('LANDLORD', self.owner + 1)
        self.assertFalse(self.client.get(self.url, {'landlord_id': self.owner}).json()['configured'])
        for role in ('ADMIN', 'TENANT', 'STAFF'):
            self.login(role)
            self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_signed_dashboard_probe_with_sample_destination_needs_no_database(self):
        self.configure()
        self.assertEqual(self.webhook('wrong', id=0).status_code, 401)
        reply = self.webhook(self.secret, id=0, gateway='SampleBank', accountNumber='999999999')
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json(), {'success': True})

    def test_wrong_signature_or_account_rejected_before_writes(self):
        self.configure()
        self.assertEqual(self.webhook('wrong').status_code, 401)
        self.assertEqual(self.webhook(self.secret, accountNumber='another').status_code, 400)
        self.assertEqual(self.webhook(self.secret, gateway='OtherBank').status_code, 400)
        self.assertEqual(self.webhook(self.secret, id=None).status_code, 400)
        self.assertEqual(self.webhook(self.secret, id=0, transferAmount=-1).status_code, 400)

    def test_two_landlords_have_independent_payment_destinations(self):
        self.configure()
        other = self.owner + 1
        other_key = 'other-test-webhook-key'
        with patch('builtins.input', side_effect=['SecondBank', '002345678', 'Second', str(other)]), \
                patch.object(configure_sepay, 'getpass', return_value=other_key):
            call_command('configure_sepay', str(other), stdout=StringIO())
        with patch.object(payments.transaction, 'atomic', return_value=nullcontext()), \
                patch.object(payments.Invoice, 'objects') as invoices, \
                patch.object(payments.BillingPeriod, 'objects') as periods, \
                patch.object(payments.requests, 'get') as qr:
            periods.filter.return_value.exclude.return_value.exists.return_value = False
            qr.return_value.ok = False
            for owner, bank, number in [(self.owner, 'TestBank', '001234567'), (other, 'SecondBank', '002345678')]:
                invoice = payments.Invoice(pk=owner, landlord_id=owner, total_amount=Decimal('199000'),
                                           payment_ref='NTR0123456789ABCDEF', status='UNPAID')
                invoices.select_for_update.return_value.get.return_value = invoice
                result = payments.checkout(invoice)
                self.assertEqual((result['bank'], result['account']), (bank, number))
                self.assertEqual(qr.call_args.kwargs['params']['acc'], number)
        self.assertEqual(self.webhook(other_key).status_code, 401)
        self.assertEqual(self.webhook(self.secret, gateway='SecondBank', accountNumber='002345678').status_code, 400)
        with self.assertRaises(payments.DependencyUnavailable):
            payments.checkout(payments.Invoice(landlord_id=other + 1))

    def test_qr_uses_balance_after_deposit_and_omits_secret(self):
        self.configure()
        invoice = payments.Invoice(pk=5, landlord_id=self.owner, total_amount=Decimal('200000'),
                                   deposit_credit=Decimal('1000'), status='UNPAID')
        with patch.object(payments.transaction, 'atomic', return_value=nullcontext()), \
                patch.object(payments.Invoice, 'objects') as invoices, \
                patch.object(payments.BillingPeriod, 'objects') as periods, \
                patch.object(invoice, 'save'), patch.object(payments.requests, 'get') as qr:
            invoices.select_for_update.return_value.get.return_value = invoice
            periods.filter.return_value.exclude.return_value.exists.return_value = False
            qr.return_value.ok = False
            result = payments.checkout(invoice)
            params = qr.call_args.kwargs['params']
            self.assertEqual(params['acc'], '001234567')
            self.assertEqual(params['amount'], 199000)
            self.assertEqual(params['des'], 'SEVQR ' + result['reference'])
            self.assertNotIn(self.secret, repr(qr.call_args))
            self.assertNotIn(self.secret, repr(result))
            self.assertIsNone(result['qr'])

    def test_signed_payment_retry_does_not_repeat_confirmation(self):
        self.configure()
        invoice = Mock(contract_id=None, amount_due=Decimal('199000'))
        transfer = SimpleNamespace(landlord_id=self.owner, reference='NTR0123456789ABCDEF', amount=199000)
        with patch.object(payments.transaction, 'atomic', return_value=nullcontext()), \
                patch.object(payments.Invoice.objects, 'filter') as query, \
                patch.object(payments.BankTransfer.objects, 'get_or_create') as record, \
                patch.object(payments, 'invoice_notice') as notice:
            query.return_value.first.return_value = invoice
            query.return_value.select_for_update.return_value.first.return_value = invoice
            record.side_effect = [(transfer, True), (transfer, False), (transfer, False)]
            self.assertEqual(self.webhook(self.secret).status_code, 200)
            self.assertEqual(invoice.status, 'PAID')
            self.assertEqual(invoice.payment_method, 'SEPAY')
            invoice.amount_due = Decimal('0')
            self.assertEqual(self.webhook(self.secret).status_code, 200)
            self.assertEqual(self.webhook(self.secret, transferAmount=1).status_code, 409)
            invoice.save.assert_called_once()
            notice.assert_called_once()


class SePayReconciliationTests(SignedWebhook, TestCase):
    def setUp(self):
        self.client = APIClient()
        self.enterContext(patch.object(payments, 'account_for', return_value={
            'bank': 'TestBank', 'account': '001234567', 'holder': 'Test', 'secret': self.secret,
        }))
        self.invoice = payments.Invoice.objects.create(
            invoice_code='TEST-01', room_id=1, contract_id=2, tenant_id=3, recipient_id=4,
            landlord_id=self.owner, billing_month=1, billing_year=2026, due_date=timezone.localdate(),
            room_fee=200000, total_amount=200000, deposit_credit=1000)
        with patch.object(payments.requests, 'get', return_value=Mock(ok=False)):
            self.payment = payments.checkout(self.invoice)

    def test_probe_cannot_settle_even_with_matching_qr_then_real_event_settles_once(self):
        content = self.payment['description']
        self.assertEqual(self.webhook(self.secret, id='0', content=content).status_code, 200)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, 'UNPAID')
        self.assertFalse(payments.BankTransfer.objects.exists())
        self.assertFalse(payments.Notification.objects.exists())

        for _ in range(2):
            self.assertEqual(self.webhook(self.secret, content=content).status_code, 200)
        self.assertEqual(self.webhook(self.secret, content=content, transferAmount=1).status_code, 409)
        self.invoice.refresh_from_db()
        self.assertEqual((self.invoice.status, self.invoice.payment_method), ('PAID', 'SEPAY'))
        self.assertEqual(self.invoice.amount_due, 0)
        transfer = payments.BankTransfer.objects.get()
        self.assertEqual((transfer.invoice_id, transfer.outcome, transfer.amount),
                         (self.invoice.pk, 'CONFIRMED', Decimal('199000')))
        self.assertCountEqual(payments.Notification.objects.values_list('user_id', flat=True), [4, self.owner])

    def test_wrong_amount_or_missing_reference_stays_unpaid(self):
        response = self.webhook(self.secret, content=self.payment['description'], transferAmount=200000)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.webhook(self.secret, id=17, content='').status_code, 200)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, 'UNPAID')
        self.assertEqual(self.invoice.amount_due, Decimal('199000'))
        self.assertCountEqual(payments.BankTransfer.objects.values_list('outcome', flat=True),
                              ['AMOUNT_MISMATCH', 'UNMATCHED'])
