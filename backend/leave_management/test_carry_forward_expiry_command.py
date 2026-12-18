
from datetime import date
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import SimpleTestCase

from leave_management.management.commands.process_carry_forward_expiries import (
    Command,
)


class CarryForwardExpiryCommandTests(SimpleTestCase):

    def setUp(self):
        self.lot_1 = SimpleNamespace(pk=101)
        self.lot_2 = SimpleNamespace(pk=102)

        self.stdout = StringIO()
        self.stderr = StringIO()

        self.command = Command(
            stdout=self.stdout,
            stderr=self.stderr,
        )

    @patch(
        "leave_management.management.commands."
        "process_carry_forward_expiries.expire_carry_forward_lot"
    )
    @patch(
        "leave_management.management.commands."
        "process_carry_forward_expiries.LeaveCarryForwardLot.objects.filter"
    )
    def test_expired_lots_are_processed_and_totals_are_reported(
        self,
        mock_filter,
        mock_expire,
    ):
        mock_filter.return_value.order_by.return_value.values_list.return_value = [
            101,
            102,
        ]

        mock_expire.side_effect = [
            {
                "status": "expired",
                "expired_days": 2,
            },
            {
                "status": "expired",
                "expired_days": 3,
            },
        ]

        self.command.handle(date="2026-11-11")

        self.assertEqual(mock_expire.call_count, 2)

        mock_expire.assert_any_call(
            lot_id=101,
            expiry_date=date(2026, 11, 11),
        )
        mock_expire.assert_any_call(
            lot_id=102,
            expiry_date=date(2026, 11, 11),
        )

        mock_filter.assert_called_once_with(
            expires_on__lte=date(2026, 11, 11),
            remaining_days__gt=0,
        )

        output = self.stdout.getvalue()

        self.assertIn("Lots found: 2", output)
        self.assertIn("Expired: 2", output)
        self.assertIn("Already expired: 0", output)
        self.assertIn("Failed: 0", output)
        self.assertIn("Total days expired: 5", output)
        self.assertIn(
            "Carry-forward expiry processing completed.",
            output,
        )

    @patch(
        "leave_management.management.commands."
        "process_carry_forward_expiries.expire_carry_forward_lot"
    )
    @patch(
        "leave_management.management.commands."
        "process_carry_forward_expiries.LeaveCarryForwardLot.objects.filter"
    )
    def test_already_expired_lot_is_counted_without_double_expiry(
        self,
        mock_filter,
        mock_expire,
    ):
        mock_filter.return_value.order_by.return_value.values_list.return_value = [
            101,
            102,
        ]

        mock_expire.side_effect = [
            {
                "status": "expired",
                "expired_days": 2,
            },
            {
                "status": "already_expired",
            },
        ]

        self.command.handle(date="2026-11-11")

        output = self.stdout.getvalue()

        self.assertIn("Expired: 1", output)
        self.assertIn("Already expired: 1", output)
        self.assertIn("Failed: 0", output)
        self.assertIn("Total days expired: 2", output)

    @patch(
        "leave_management.management.commands."
        "process_carry_forward_expiries.expire_carry_forward_lot"
    )
    @patch(
        "leave_management.management.commands."
        "process_carry_forward_expiries.LeaveCarryForwardLot.objects.filter"
    )
    def test_one_lot_failure_does_not_stop_other_lots(
        self,
        mock_filter,
        mock_expire,
    ):
        mock_filter.return_value.order_by.return_value.values_list.return_value = [
            101,
            102,
        ]

        mock_expire.side_effect = [
            RuntimeError("Test expiry failure"),
            {
                "status": "expired",
                "expired_days": 3,
            },
        ]

        with self.assertRaises(CommandError):
            self.command.handle(date="2026-11-11")

        self.assertEqual(mock_expire.call_count, 2)

        error_output = self.stderr.getvalue()

        self.assertIn("Lot 101", error_output)
        self.assertIn("Test expiry failure", error_output)

        output = self.stdout.getvalue()

        self.assertIn("Lots found: 2", output)
        self.assertIn("Expired: 1", output)
        self.assertIn("Failed: 1", output)
        self.assertIn("Total days expired: 3", output)

    @patch(
        "leave_management.management.commands."
        "process_carry_forward_expiries.LeaveCarryForwardLot.objects.filter"
    )
    def test_invalid_date_is_rejected_before_lot_query(
        self,
        mock_filter,
    ):
        with self.assertRaises(CommandError):
            self.command.handle(date="11-11-2026")

        mock_filter.assert_not_called()
