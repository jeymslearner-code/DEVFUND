
import sqlite3
import tempfile
import unittest
from pathlib import Path

from distribution import (
    DistributionError,
    DistributionStore,
    format_amount,
    parse_amount,
)


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = DistributionStore(
            Path(self.temp_dir.name) / "test.sqlite3",
            "Test Admin",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def add_php_funds(self, amount):
        developer = next(
            item
            for item in self.store.summary()["PHP"]["developers"]
            if item["active"]
        )
        self.store.adjust_funds(
            "PHP",
            "add",
            amount,
            "Opening GCash funds",
            developer_id=developer["id"],
        )

    def test_equal_split_assigns_remainders_without_losing_funds(self):
        first = self.store.add_developer("Ada")
        second = self.store.add_developer("Lin")
        third = self.store.add_developer("Sam")

        self.add_php_funds("90.01")
        self.store.set_fund("ROBUX", "10")

        self.store.distribute_equally("PHP")
        self.store.distribute_equally("ROBUX")

        summary = self.store.summary()
        php = summary["PHP"]

        self.assertEqual(php["total_assigned"], "90.01")
        self.assertEqual(php["unallocated"], "0.00")

        self.assertEqual(
            [developer["assigned"] for developer in php["developers"]],
            ["30.01", "30.00", "30.00"],
        )

        self.assertEqual(
            [
                developer["assigned"]
                for developer in summary["ROBUX"]["developers"]
            ],
            ["4", "3", "3"],
        )

        self.assertEqual([first, second, third], [1, 2, 3])

    def test_custom_values_leave_unallocated_funds_separate(self):
        first = self.store.add_developer("Ada")
        second = self.store.add_developer("Lin")

        self.add_php_funds("100")

        self.store.distribute_custom(
            "PHP",
            [
                {"developer_id": first, "amount": "55.25"},
                {"developer_id": second, "amount": "24.75"},
            ],
        )

        summary = self.store.summary()["PHP"]

        self.assertEqual(summary["total_assigned"], "80.00")
        self.assertEqual(summary["unallocated"], "20.00")
        self.assertEqual(summary["current_balance"], "100.00")

    def test_rejects_overallocation_and_invalid_currency_precision(self):
        developer_id = self.store.add_developer("Ada")
        self.store.set_fund("ROBUX", "5")

        with self.assertRaisesRegex(DistributionError, "exceed"):
            self.store.distribute_custom(
                "ROBUX",
                [{"developer_id": developer_id, "amount": "6"}],
            )

        with self.assertRaisesRegex(DistributionError, "whole numbers"):
            parse_amount("ROBUX", "1.5")

        with self.assertRaisesRegex(DistributionError, "two decimal places"):
            parse_amount("PHP", "1.001")

        self.assertEqual(format_amount("ROBUX", 1), "1")

    def test_php_payment_uses_global_balance_not_developer_allocation(self):
        developer_id = self.store.add_developer("Ada")

        self.add_php_funds("100")

        self.store.distribute_custom(
            "PHP",
            [{"developer_id": developer_id, "amount": "60"}],
        )

        self.store.record_payment(
            developer_id,
            "PHP",
            "25.50",
            "Receipt 42",
            category="Dev Payout",
        )

        # This payment exceeds the remaining developer allocation,
        # but is allowed because the global GCash balance is sufficient.
        self.store.record_payment(
            developer_id,
            "PHP",
            "49.00",
            "Additional payout",
            category="Dev Payout",
        )

        summary = self.store.summary()
        php = summary["PHP"]
        developer = php["developers"][0]

        self.assertEqual(developer["received"], "74.50")
        self.assertEqual(developer["remaining"], "0.00")
        self.assertEqual(php["amount_received"], "74.50")
        self.assertEqual(php["current_balance"], "25.50")
        self.assertEqual(php["unallocated"], "0.00")

        payment = next(
            item
            for item in php_history(summary)
            if item["type"] == "payment_recorded"
            and item["details"] == "Receipt 42"
        )

        self.assertEqual(payment["authorized_by"], "Test Admin")

        with self.assertRaisesRegex(
            DistributionError,
            "current available balance",
        ):
            self.store.record_payment(
                developer_id,
                "PHP",
                "25.51",
                "Too much",
                category="Dev Payout",
            )

    def test_php_cashout_categories_affect_balance_correctly(self):
        developer_id = self.store.add_developer("Ada")

        self.add_php_funds("250")

        self.store.distribute_custom(
            "PHP",
            [{"developer_id": developer_id, "amount": "200"}],
        )

        self.store.record_payment(
            developer_id,
            "PHP",
            "100",
            "Developer salary",
            category="Dev Payout",
        )

        self.store.record_payment(
            developer_id,
            "PHP",
            "30",
            "Community event",
            category="Event",
        )

        self.store.record_payment(
            developer_id,
            "PHP",
            "20",
            "Community giveaway",
            category="Giveaway",
        )

        self.store.record_payment(
            developer_id,
            "PHP",
            "10",
            "Other expense",
            category="Other",
        )

        php = self.store.summary()["PHP"]

        # Every category reduces the global GCash balance.
        self.assertEqual(php["current_balance"], "90.00")
        self.assertEqual(php["cash_out"], "160.00")

        # Only Dev Payout increases developer received.
        self.assertEqual(php["amount_received"], "100.00")
        self.assertEqual(php["developers"][0]["received"], "100.00")
        self.assertEqual(php["developers"][0]["remaining"], "100.00")

        # Unallocated is based on total funds minus cashouts and assignments.
        self.assertEqual(php["unallocated"], "0.00")

        payment_history = [
            item
            for item in php_history(self.store.summary())
            if item["type"] == "payment_recorded"
        ]

        self.assertEqual(len(payment_history), 4)

    def test_invalid_php_cashout_category_is_rejected(self):
        developer_id = self.store.add_developer("Ada")
        self.add_php_funds("100")

        with self.assertRaisesRegex(
            DistributionError,
            "Invalid GCash cashout category",
        ):
            self.store.record_payment(
                developer_id,
                "PHP",
                "10",
                "Unknown expense",
                category="Unknown",
            )

        with self.assertRaisesRegex(
            DistributionError,
            "valid GCash cashout category",
        ):
            self.store.record_payment(
                developer_id,
                "PHP",
                "10",
                "Unknown expense",
            )

    def test_deactivation_preserves_historical_assignment_and_payment(self):
        developer_id = self.store.add_developer("Ada")

        self.store.set_fund("ROBUX", "12")

        self.store.distribute_custom(
            "ROBUX",
            [{"developer_id": developer_id, "amount": "12"}],
        )

        self.store.record_payment(
            developer_id,
            "ROBUX",
            "2",
            "Developer payout",
            category="Dev Payout",
        )

        self.store.deactivate_developer(developer_id)

        summary = self.store.summary()["ROBUX"]

        self.assertEqual(summary["developers"][0]["active"], False)
        self.assertEqual(summary["developers"][0]["assigned"], "12")
        self.assertEqual(summary["developers"][0]["remaining"], "10")
        self.assertEqual(summary["total_assigned"], "12")

    def test_robux_cash_in_and_developer_cash_out_are_summarized(self):
        developer_id = self.store.add_developer("Ada")

        with self.assertRaisesRegex(DistributionError, "developer"):
            self.store.adjust_funds("ROBUX", "add", "100")

        with self.assertRaisesRegex(DistributionError, "source"):
            self.store.adjust_funds(
                "ROBUX",
                "add",
                "100",
                developer_id=developer_id,
            )

        self.store.adjust_funds(
            "ROBUX",
            "add",
            "100",
            "ROBUX SALE: player123",
            developer_id=developer_id,
        )

        with self.assertRaisesRegex(DistributionError, "purpose"):
            self.store.record_payment(developer_id, "ROBUX", "25")

        with self.assertRaisesRegex(DistributionError, "240 characters"):
            self.store.record_payment(
                developer_id,
                "ROBUX",
                "25",
                "x" * 241,
            )

        with self.assertRaisesRegex(
            DistributionError,
            "recorded for a developer",
        ):
            self.store.adjust_funds("ROBUX", "remove", "1")

        self.store.record_payment(
            developer_id,
            "ROBUX",
            "25",
            "Salary",
            category="Dev Payout",
        )

        self.store.record_payment(
            developer_id,
            "ROBUX",
            "10",
            "Dev Payout",
            category="Dev Payout",
        )

        summary = self.store.summary()["ROBUX"]

        self.assertEqual(summary["current_balance"], "65")
        self.assertEqual(summary["cash_in"], "100")
        self.assertEqual(summary["cash_out"], "35")
        self.assertEqual(summary["developers"][0]["received"], "35")
        self.assertEqual(summary["developers"][0]["remaining"], "0")

        with self.assertRaisesRegex(
            DistributionError,
            "current available balance",
        ):
            self.store.record_payment(
                developer_id,
                "ROBUX",
                "66",
                "Payout",
            )

        cash_in = next(
            entry
            for entry in self.store.summary()["history"]
            if entry["type"] == "balance_added"
        )

        self.assertEqual(cash_in["developer"], "Ada")
        self.assertIn("ROBUX SALE: player123", cash_in["details"])

        self.store.deactivate_developer(developer_id)

        with self.assertRaisesRegex(DistributionError, "active developer"):
            self.store.adjust_funds(
                "ROBUX",
                "add",
                "1",
                "ROBUX SALE: player123",
                developer_id=developer_id,
            )

    def test_cannot_reduce_allocation_below_recorded_dev_payout(self):
        developer_id = self.store.add_developer("Ada")

        self.add_php_funds("10")

        self.store.distribute_custom(
            "PHP",
            [{"developer_id": developer_id, "amount": "10"}],
        )

        self.store.record_payment(
            developer_id,
            "PHP",
            "4",
            "Developer withdrawal",
            category="Dev Payout",
        )

        # A manual expense can use the global available balance.
        self.store.adjust_funds(
            "PHP",
            "remove",
            "1",
            "Non-developer expense",
        )

        with self.assertRaisesRegex(
            DistributionError,
            "payments already recorded",
        ):
            self.store.distribute_custom(
                "PHP",
                [{"developer_id": developer_id, "amount": "3"}],
            )

    def test_gcash_adjustments_update_balance_and_keep_an_audit_trail(self):
        developer_id = self.store.add_developer("Ada")

        self.add_php_funds("100")

        self.store.distribute_custom(
            "PHP",
            [{"developer_id": developer_id, "amount": "60"}],
        )

        self.store.record_payment(
            developer_id,
            "PHP",
            "20",
            "GCash reference 123",
            category="Dev Payout",
        )

        self.store.adjust_funds(
            "PHP",
            "remove",
            "10",
            "Non-developer expense",
        )

        self.store.adjust_funds(
            "PHP",
            "add",
            "15",
            "Top-up",
            developer_id=developer_id,
        )

        summary = self.store.summary()["PHP"]

        self.assertEqual(summary["total_distributable"], "105.00")
        self.assertEqual(summary["current_balance"], "85.00")
        self.assertEqual(summary["cash_in"], "115.00")
        self.assertEqual(summary["cash_out"], "30.00")
        self.assertEqual(summary["total_assigned"], "60.00")
        self.assertEqual(summary["amount_received"], "20.00")
        self.assertEqual(summary["remaining_to_receive"], "40.00")
        self.assertEqual(summary["unallocated"], "25.00")

        adjustments = [
            entry
            for entry in self.store.summary()["history"]
            if entry["type"].startswith("balance_")
        ]

        self.assertEqual(
            [(entry["type"], entry["amount"]) for entry in adjustments],
            [
                ("balance_added", "15.00"),
                ("balance_removed", "10.00"),
                ("balance_added", "100.00"),
            ],
        )

        self.assertIn("Balance 70.00 -> 85.00", adjustments[0]["details"])
        self.assertEqual(adjustments[0]["authorized_by"], "Test Admin")

    def test_gcash_cash_out_and_adjustment_require_a_reason(self):
        developer_id = self.store.add_developer("Ada")

        self.add_php_funds("10")

        self.store.distribute_custom(
            "PHP",
            [{"developer_id": developer_id, "amount": "10"}],
        )

        with self.assertRaisesRegex(DistributionError, "purpose"):
            self.store.record_payment(
                developer_id,
                "PHP",
                "1",
                category="Dev Payout",
            )

        with self.assertRaisesRegex(DistributionError, "source or purpose"):
            self.store.adjust_funds("PHP", "add", "1")

    def test_gcash_cash_in_records_selected_developer(self):
        developer_id = self.store.add_developer("Ada")

        with self.assertRaisesRegex(DistributionError, "developer"):
            self.store.adjust_funds(
                "PHP",
                "add",
                "25",
                "ROBUX SALE: player123",
            )

        self.store.adjust_funds(
            "PHP",
            "add",
            "25",
            "ROBUX SALE: player123",
            developer_id=developer_id,
        )

        entry = self.store.summary()["history"][0]

        self.assertEqual(entry["type"], "balance_added")
        self.assertEqual(entry["developer"], "Ada")
        self.assertIn("ROBUX SALE: player123", entry["details"])

        self.store.deactivate_developer(developer_id)

        with self.assertRaisesRegex(DistributionError, "active developer"):
            self.store.adjust_funds(
                "PHP",
                "add",
                "25",
                "ROBUX SALE: player123",
                developer_id=developer_id,
            )

    def test_unrecognized_robux_category_defaults_to_other(self):
        developer_id = self.store.add_developer("Ada")

        self.store.set_fund("ROBUX", "100")

        self.store.record_payment(
            developer_id,
            "ROBUX",
            "25",
            "Miscellaneous expense",
            category="Salary",
        )

        summary = self.store.summary()["ROBUX"]

        self.assertEqual(summary["current_balance"], "75")
        self.assertEqual(summary["cash_out"], "25")
        self.assertEqual(summary["amount_received"], "0")
        self.assertEqual(summary["payout_transactions"], 0)
        self.assertEqual(summary["developers"][0]["received"], "0")
        self.assertEqual(summary["developers"][0]["payout_transactions"], 0)
        self.assertEqual(summary["developers"][0]["remaining"], "0")

    def test_historical_robux_category_migration_repairs_other_note(self):
        developer_id = self.store.add_developer("Ada")
        db_path = self.store.path

        connection = sqlite3.connect(str(db_path))
        try:
            connection.execute(
                "UPDATE funds SET total_minor = ? WHERE currency = ?",
                (675, "ROBUX"),
            )
            connection.execute(
                """
                INSERT INTO payments
                    (developer_id, developer_name, currency, amount_minor, note,
                     category, authorized_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    developer_id,
                    "Ada",
                    "ROBUX",
                    495,
                    "Other - miscellaneous expense",
                    "Dev Payout",
                    "Test Admin",
                    "2026-01-01T00:00:00+00:00",
                ),
            )
            connection.execute(
                """
                INSERT INTO payments
                    (developer_id, developer_name, currency, amount_minor, note,
                     category, authorized_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    developer_id,
                    "Ada",
                    "ROBUX",
                    130,
                    "Dev Payout - monthly payout",
                    "Dev Payout",
                    "Test Admin",
                    "2026-01-02T00:00:00+00:00",
                ),
            )
            connection.commit()
        finally:
            connection.close()

        self.store = DistributionStore(db_path, "Test Admin")

        connection = sqlite3.connect(str(db_path))
        try:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT amount_minor, note, category
                FROM payments
                ORDER BY id
                """
            ).fetchall()
        finally:
            connection.close()

        self.assertEqual(rows[0]["amount_minor"], 495)
        self.assertEqual(rows[0]["note"], "Other - miscellaneous expense")
        self.assertEqual(rows[0]["category"], "Other")

        self.assertEqual(rows[1]["amount_minor"], 130)
        self.assertEqual(rows[1]["note"], "Dev Payout - monthly payout")
        self.assertEqual(rows[1]["category"], "Dev Payout")

        summary = self.store.summary()["ROBUX"]
        self.assertEqual(summary["amount_received"], "130")
        self.assertEqual(summary["payout_transactions"], 1)
        self.assertEqual(summary["current_balance"], "50")
        self.assertEqual(summary["cash_out"], "625")
        self.assertEqual(summary["developers"][0]["received"], "130")
        self.assertEqual(summary["developers"][0]["payout_transactions"], 1)


def php_history(summary):
    return [
        entry
        for entry in summary["history"]
        if entry["currency"] == "PHP"
    ]


if __name__ == "__main__":
    unittest.main()
