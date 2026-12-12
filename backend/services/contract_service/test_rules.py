"""
Kiểm thử quy tắc nghiệp vụ THUẦN (rules.py) — không cần Django, chạy được bằng:
    python -m unittest services.contract_service.test_rules   (từ thư mục backend)
"""
import unittest
from datetime import date
from decimal import Decimal

from services.contract_service import rules


class ExpiryInfoTests(unittest.TestCase):
    today = date(2026, 11, 30)

    def test_overdue_is_flagged_but_not_ended(self):
        info = rules.expiry_info(date(2026, 11, 27), self.today, 30)
        self.assertEqual((info['is_overdue'], info['overdue_days'], info['days_remaining']), (True, 3, -3))
        self.assertEqual(info['expiry_state'], rules.EXPIRY_OVERDUE)

    def test_expiring_window_is_inclusive(self):
        self.assertEqual(rules.expiry_info(self.today, self.today, 30)['expiry_state'], rules.EXPIRY_SOON)  # hôm nay
        self.assertEqual(rules.expiry_info(date(2026, 12, 30), self.today, 30)['expiry_state'], rules.EXPIRY_SOON)
        self.assertEqual(rules.expiry_info(date(2026, 12, 31), self.today, 30)['expiry_state'], rules.EXPIRY_OK)

    def test_not_running_contract_has_no_expiry_state(self):
        info = rules.expiry_info(date(2026, 1, 1), self.today, 30, running=False)
        self.assertEqual((info['is_overdue'], info['expiry_state']), (False, None))


class FinalPeriodTests(unittest.TestCase):
    """BR-15: ngày nhận phòng được tính, ngày trả phòng không tính."""

    def test_full_month_in_progress(self):
        self.assertEqual(rules.final_period(date(2026, 1, 10), date(2026, 11, 20)), (date(2026, 11, 1), 19))

    def test_moved_in_and_out_same_month(self):
        # nhận 5/11, trả 20/11 -> các ngày 5..19 = 15 ngày
        self.assertEqual(rules.final_period(date(2026, 11, 5), date(2026, 11, 20)), (date(2026, 11, 5), 15))

    def test_leave_on_first_of_month_bills_zero_days(self):
        self.assertEqual(rules.final_period(date(2026, 1, 1), date(2026, 12, 1)), (date(2026, 12, 1), 0))

    def test_leave_on_move_in_day_bills_zero_days(self):
        self.assertEqual(rules.final_period(date(2026, 11, 5), date(2026, 11, 5))[1], 0)


class DepositTests(unittest.TestCase):
    def test_totals_and_balance(self):
        totals = rules.deposit_totals([('RECEIPT', '2000000'), ('RECEIPT', Decimal('1000000.50')),
                                       ('OFFSET', 500000), ('REFUND', '1000000')])
        self.assertEqual(totals['received'], Decimal('3000000.50'))
        self.assertEqual(totals['balance'], Decimal('1500000.50'))

    def test_status_progression(self):
        none = rules.deposit_totals([])
        self.assertEqual(rules.deposit_status(0, none), rules.DEPOSIT_NONE)
        self.assertEqual(rules.deposit_status(3000000, none), rules.DEPOSIT_UNPAID)
        part = rules.deposit_totals([('RECEIPT', 1000000)])
        self.assertEqual(rules.deposit_status(3000000, part), rules.DEPOSIT_PARTIAL)
        full = rules.deposit_totals([('RECEIPT', 3000000)])
        self.assertEqual(rules.deposit_status(3000000, full), rules.DEPOSIT_HELD)
        done = rules.deposit_totals([('RECEIPT', 3000000), ('OFFSET', 1000000), ('REFUND', 2000000)])
        self.assertEqual(rules.deposit_status(3000000, done), rules.DEPOSIT_SETTLED)


class SettlementPlanTests(unittest.TestCase):
    def test_deposit_covers_debt_and_rest_is_refunded(self):
        plan = rules.plan_settlement(3000000, 1000000)
        self.assertEqual((plan['offset'], plan['refund'], plan['extra_due']),
                         (Decimal('1000000.00'), Decimal('2000000.00'), Decimal('0.00')))

    def test_debt_exceeds_deposit_leaves_extra_due(self):
        plan = rules.plan_settlement(3000000, 5000000)
        self.assertEqual((plan['offset'], plan['refund'], plan['extra_due']),
                         (Decimal('3000000.00'), Decimal('0.00'), Decimal('2000000.00')))

    def test_no_deposit_no_debt_is_zero_settlement(self):
        plan = rules.plan_settlement(0, 0)
        self.assertEqual((plan['offset'], plan['refund'], plan['extra_due']), (rules.ZERO, rules.ZERO, rules.ZERO))

    def test_never_negative_and_money_conserved(self):
        for balance in (0, 1, 999999.99, 3000000):
            for charges in (0, 1, 500000, 3000000, 9000000):
                plan = rules.plan_settlement(balance, charges)
                self.assertTrue(all(plan[k] >= 0 for k in ('offset', 'refund', 'extra_due')))
                self.assertEqual(plan['offset'] + plan['refund'], plan['deposit_balance'])
                self.assertEqual(plan['offset'] + plan['extra_due'], plan['total_charges'])


class RentStartTests(unittest.TestCase):
    def test_new_rent_starts_day_after_old_end(self):
        self.assertEqual(rules.next_extension_rent_start(date(2026, 12, 31)), date(2027, 1, 1))


if __name__ == '__main__':
    unittest.main()
