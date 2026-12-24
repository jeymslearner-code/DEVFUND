
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path


CURRENCIES = ("PHP", "ROBUX")
SCALES = {"PHP": 100, "ROBUX": 1}

PHP_CASHOUT_CATEGORIES = ("Dev Payout", "Event", "Giveaway", "Other")
ROBUX_CASHOUT_CATEGORIES = ("Dev Payout", "Event", "Giveaway", "Other")


class DistributionError(ValueError):
    pass


def parse_amount(currency, value):
    if currency not in SCALES:
        raise DistributionError("Currency must be PHP or ROBUX.")

    if isinstance(value, bool):
        raise DistributionError("Enter a valid non-negative amount.")

    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise DistributionError("Enter a valid non-negative amount.")

    if not amount.is_finite() or amount < 0:
        raise DistributionError("Enter a valid non-negative amount.")

    scale = SCALES[currency]
    minor = amount * scale

    if minor != minor.to_integral_value():
        precision = (
            "two decimal places"
            if currency == "PHP"
            else "whole numbers"
        )
        raise DistributionError(
            currency + " amounts must use " + precision + "."
        )

    return int(minor)


def format_amount(currency, minor):
    if currency == "PHP":
        return "{:.2f}".format(Decimal(minor) / 100)

    return str(minor)


class DistributionStore:
    def __init__(self, path, admin_name="Administrator"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.admin_name = admin_name
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(str(self.path), timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def _read(self):
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _write(self):
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self):
        with self._read() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS developers (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    active INTEGER NOT NULL DEFAULT 1
                        CHECK (active IN (0, 1)),
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS funds (
                    currency TEXT PRIMARY KEY
                        CHECK (currency IN ('PHP', 'ROBUX')),
                    total_minor INTEGER NOT NULL DEFAULT 0
                        CHECK (total_minor >= 0)
                );

                CREATE TABLE IF NOT EXISTS allocations (
                    developer_id INTEGER NOT NULL,
                    currency TEXT NOT NULL
                        CHECK (currency IN ('PHP', 'ROBUX')),
                    developer_name TEXT NOT NULL,
                    amount_minor INTEGER NOT NULL
                        CHECK (amount_minor >= 0),
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (developer_id, currency)
                );

                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY,
                    developer_id INTEGER NOT NULL,
                    developer_name TEXT NOT NULL,
                    currency TEXT NOT NULL
                        CHECK (currency IN ('PHP', 'ROBUX')),
                    amount_minor INTEGER NOT NULL
                        CHECK (amount_minor > 0),
                    note TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'Legacy',
                    authorized_by TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY,
                    currency TEXT NOT NULL
                        CHECK (currency IN ('PHP', 'ROBUX')),
                    event_type TEXT NOT NULL,
                    developer_name TEXT NOT NULL DEFAULT '',
                    amount_minor INTEGER NOT NULL DEFAULT 0,
                    details TEXT NOT NULL DEFAULT '',
                    authorized_by TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                INSERT OR IGNORE INTO funds (currency, total_minor)
                VALUES ('PHP', 0);

                INSERT OR IGNORE INTO funds (currency, total_minor)
                VALUES ('ROBUX', 0);
                """
            )

            # Check whether the category column exists.
            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(payments)"
                ).fetchall()
            }

            # Add the category column to older databases.
            if "category" not in columns:
                connection.execute(
                    """
                    ALTER TABLE payments
                    ADD COLUMN category TEXT NOT NULL DEFAULT 'Legacy'
                    """
                )

            # Repair historical ROBUX payment categories from their notes.
            # This runs on every initialization and is safe to repeat.
            robux_category_from_note = """
                CASE
                    WHEN LOWER(TRIM(note)) = 'dev payout'
                      OR LOWER(TRIM(note)) LIKE 'dev payout:%'
                        THEN 'Dev Payout'

                    WHEN LOWER(TRIM(note)) = 'event'
                      OR LOWER(TRIM(note)) LIKE 'event:%'
                        THEN 'Event'

                    WHEN LOWER(TRIM(note)) = 'giveaway'
                      OR LOWER(TRIM(note)) LIKE 'giveaway:%'
                        THEN 'Giveaway'

                    WHEN LOWER(TRIM(note)) LIKE 'other%'
                        THEN 'Other'
                END
            """
            robux_repair_condition = """
                currency = 'ROBUX'
                AND (
                    LOWER(TRIM(note)) = 'dev payout'
                    OR LOWER(TRIM(note)) LIKE 'dev payout:%'
                    OR LOWER(TRIM(note)) = 'event'
                    OR LOWER(TRIM(note)) LIKE 'event:%'
                    OR LOWER(TRIM(note)) = 'giveaway'
                    OR LOWER(TRIM(note)) LIKE 'giveaway:%'
                    OR LOWER(TRIM(note)) LIKE 'other%'
                )
            """
            connection.execute(
                f"""
                UPDATE payments
                SET category = {robux_category_from_note}
                WHERE {robux_repair_condition}
                  AND COALESCE(category, '') != COALESCE({robux_category_from_note}, '')
                """
            )
            connection.commit()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _event(
        self,
        connection,
        currency,
        event_type,
        developer_name="",
        amount_minor=0,
        details="",
    ):
        connection.execute(
            """
            INSERT INTO history
                (currency, event_type, developer_name, amount_minor,
                 details, authorized_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                currency,
                event_type,
                developer_name,
                amount_minor,
                details,
                self.admin_name,
                self._now(),
            ),
        )

    @staticmethod
    def _currency(currency):
        if currency not in CURRENCIES:
            raise DistributionError("Currency must be PHP or ROBUX.")

    @staticmethod
    def _developer(connection, developer_id):
        row = connection.execute(
            "SELECT * FROM developers WHERE id = ?",
            (developer_id,),
        ).fetchone()

        if row is None:
            raise DistributionError("Developer not found.")

        return row

    @staticmethod
    def _assigned(connection, currency, developer_id=None):
        if developer_id is None:
            row = connection.execute(
                """
                SELECT COALESCE(SUM(amount_minor), 0) AS total
                FROM allocations
                WHERE currency = ?
                """,
                (currency,),
            ).fetchone()
        else:
            row = connection.execute(
                """
                SELECT COALESCE(SUM(amount_minor), 0) AS total
                FROM allocations
                WHERE currency = ? AND developer_id = ?
                """,
                (currency, developer_id),
            ).fetchone()

        return row["total"]

    @staticmethod
    def _received(connection, currency, developer_id=None):
        """Return all recorded payments regardless of category."""
        if developer_id is None:
            row = connection.execute(
                """
                SELECT COALESCE(SUM(amount_minor), 0) AS total
                FROM payments
                WHERE currency = ?
                """,
                (currency,),
            ).fetchone()
        else:
            row = connection.execute(
                """
                SELECT COALESCE(SUM(amount_minor), 0) AS total
                FROM payments
                WHERE currency = ? AND developer_id = ?
                """,
                (currency, developer_id),
            ).fetchone()

        return row["total"]

    @staticmethod
    def _payout_received(connection, currency, developer_id=None):
        """
        Only Dev Payout transactions count in developer payout totals.
        Other cash-out categories still reduce the available balance.
        """
        parameters = [currency]
        developer_filter = ""

        if developer_id is not None:
            developer_filter = " AND developer_id = ?"
            parameters.append(developer_id)

        row = connection.execute(
            """
            SELECT COALESCE(SUM(amount_minor), 0) AS total
            FROM payments
            WHERE currency = ?
              AND LOWER(TRIM(category)) = 'dev payout'
            """ + developer_filter,
            parameters,
        ).fetchone()

        return row["total"]

    @staticmethod
    def _payout_count(connection, currency, developer_id=None):
        """Count only Dev Payout transactions."""
        parameters = [currency]
        developer_filter = ""
        if developer_id is not None:
            developer_filter = " AND developer_id = ?"
            parameters.append(developer_id)
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM payments
            WHERE currency = ?
              AND LOWER(TRIM(category)) = 'dev payout'
            """ + developer_filter,
            parameters,
        ).fetchone()
        return row["total"]
    @staticmethod
    def _payment_category(currency, note, category=None):
        """
        Resolve and validate the payment category.

        Explicit categories take priority.
        Older requests can identify a category through the note.
        Unrecognized ROBUX categories or notes default to Other.
        """
        allowed_categories = (
            ROBUX_CASHOUT_CATEGORIES
            if currency == "ROBUX"
            else PHP_CASHOUT_CATEGORIES
        )

        if category is not None:
            normalized_category = str(category).strip().lower()

            for allowed in allowed_categories:
                if normalized_category == allowed.lower():
                    return allowed

            if currency != "ROBUX":
                raise DistributionError("Invalid GCash cashout category.")

        normalized_note = str(note).strip().lower()

        for allowed in allowed_categories:
            prefix = allowed.lower()

            if (
                normalized_note == prefix
                or normalized_note.startswith(prefix + ":")
            ):
                return allowed

        if currency == "ROBUX":
            return "Other"

        raise DistributionError(
            "Select a valid GCash cashout category."
        )

    @staticmethod
    def _save_allocation(
        connection,
        developer,
        currency,
        amount_minor,
        now,
    ):
        connection.execute(
            """
            INSERT INTO allocations
                (developer_id, currency, developer_name,
                 amount_minor, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (developer_id, currency) DO UPDATE SET
                developer_name = excluded.developer_name,
                amount_minor = excluded.amount_minor,
                updated_at = excluded.updated_at
            """,
            (
                developer["id"],
                currency,
                developer["name"],
                amount_minor,
                now,
            ),
        )

    def add_developer(self, name):
        name = str(name).strip()

        if not name or len(name) > 80:
            raise DistributionError(
                "Developer name must be between 1 and 80 characters."
            )

        with self._write() as connection:
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO developers (name, created_at)
                    VALUES (?, ?)
                    """,
                    (name, self._now()),
                )
            except sqlite3.IntegrityError:
                raise DistributionError(
                    "A developer with that name already exists."
                )

            developer_id = cursor.lastrowid

            for currency in CURRENCIES:
                self._event(
                    connection,
                    currency,
                    "developer_added",
                    name,
                )

        return developer_id

    def deactivate_developer(self, developer_id):
        with self._write() as connection:
            developer = self._developer(connection, developer_id)

            if not developer["active"]:
                raise DistributionError("Developer is already inactive.")

            connection.execute(
                "UPDATE developers SET active = 0 WHERE id = ?",
                (developer_id,),
            )

            for currency in CURRENCIES:
                amount = self._assigned(
                    connection,
                    currency,
                    developer_id,
                )

                self._event(
                    connection,
                    currency,
                    "developer_deactivated",
                    developer["name"],
                    amount,
                )

    def set_fund(self, currency, value):
        self._currency(currency)

        if currency == "PHP":
            raise DistributionError(
                "Use a GCash balance adjustment for PHP funds."
            )

        amount_minor = parse_amount(currency, value)

        with self._write() as connection:
            assigned = self._assigned(connection, currency)

            if amount_minor < assigned:
                raise DistributionError(
                    "Distributable funds cannot be less than "
                    "the currently assigned total."
                )

            connection.execute(
                """
                UPDATE funds
                SET total_minor = ?
                WHERE currency = ?
                """,
                (amount_minor, currency),
            )

            self._event(
                connection,
                currency,
                "funds_updated",
                amount_minor=amount_minor,
            )

    def adjust_funds(
        self,
        currency,
        direction,
        value,
        note="",
        developer_id=None,
    ):
        self._currency(currency)

        if direction not in ("add", "remove"):
            raise DistributionError(
                "Choose whether to add or remove funds."
            )

        if currency == "ROBUX" and direction != "add":
            raise DistributionError(
                "Robux cash-outs must be recorded for a developer."
            )

        if currency == "ROBUX":
            try:
                developer_id = int(developer_id)
            except (TypeError, ValueError):
                raise DistributionError(
                    "Select a developer for this Robux cash in."
                )
        elif developer_id is not None:
            try:
                developer_id = int(developer_id)
            except (TypeError, ValueError):
                raise DistributionError("Invalid developer.")

        amount_minor = parse_amount(currency, value)

        if amount_minor <= 0:
            raise DistributionError(
                "Balance adjustment must be greater than zero."
            )

        note = str(note).strip()

        if len(note) > 240:
            raise DistributionError(
                "Adjustment note must be 240 characters or fewer."
            )

        if currency == "PHP" and not note:
            raise DistributionError(
                "Enter the source or purpose for this GCash transaction."
            )

        if currency == "ROBUX" and direction == "add" and not note:
            raise DistributionError(
                "Enter the source for this Robux cash in."
            )

        if currency == "PHP" and direction == "add" and developer_id is None:
            raise DistributionError(
                "Select a developer for this GCash cash in."
            )

        with self._write() as connection:
            developer_name = ""

            if developer_id is not None:
                developer = self._developer(connection, developer_id)

                if not developer["active"]:
                    if currency == "ROBUX":
                        raise DistributionError(
                            "Choose an active developer for this Robux cash in."
                        )

                    raise DistributionError(
                        "Choose an active developer for this GCash transaction."
                    )

                developer_name = developer["name"]

            total = connection.execute(
                """
                SELECT total_minor
                FROM funds
                WHERE currency = ?
                """,
                (currency,),
            ).fetchone()["total_minor"]

            received = self._received(connection, currency)

            balance_before = total - received
            adjustment = (
                amount_minor if direction == "add" else -amount_minor
            )

            if direction == "remove" and amount_minor > total - received:
                raise DistributionError(
                    "Cash out exceeds the current available balance."
                )

            updated_total = total + adjustment

            connection.execute(
                """
                UPDATE funds
                SET total_minor = ?
                WHERE currency = ?
                """,
                (updated_total, currency),
            )

            balance_after = updated_total - received

            details = (
                "Balance "
                + format_amount(currency, balance_before)
                + " -> "
                + format_amount(currency, balance_after)
            )

            if note:
                details += ". " + note

            event_type = (
                "balance_added"
                if direction == "add"
                else "balance_removed"
            )

            self._event(
                connection,
                currency,
                event_type,
                developer_name=developer_name,
                amount_minor=amount_minor,
                details=details,
            )

    def _allocation_snapshot(self, connection, currency, developer):
        allocation = connection.execute(
            """
            SELECT amount_minor
            FROM allocations
            WHERE developer_id = ? AND currency = ?
            """,
            (developer["id"], currency),
        ).fetchone()

        return allocation["amount_minor"] if allocation else 0

    def _set_active_allocations(
        self,
        connection,
        currency,
        developers,
        amounts,
        event_type,
    ):
        now = self._now()

        for developer, amount in zip(developers, amounts):
            previous = self._allocation_snapshot(
                connection,
                currency,
                developer,
            )

            paid = self._payout_received(
                connection,
                currency,
                developer["id"],
            )

            if amount < paid:
                raise DistributionError(
                    "An assigned amount cannot be lower than "
                    "payments already recorded for "
                    + developer["name"]
                    + "."
                )

            self._save_allocation(
                connection,
                developer,
                currency,
                amount,
                now,
            )

            if previous != amount:
                self._event(
                    connection,
                    currency,
                    event_type,
                    developer["name"],
                    amount,
                )

    def distribute_equally(self, currency):
        self._currency(currency)

        with self._write() as connection:
            developers = connection.execute(
                """
                SELECT *
                FROM developers
                WHERE active = 1
                ORDER BY id
                """
            ).fetchall()

            if not developers:
                raise DistributionError(
                    "Add at least one active developer before distributing."
                )

            total = connection.execute(
                """
                SELECT total_minor
                FROM funds
                WHERE currency = ?
                """,
                (currency,),
            ).fetchone()["total_minor"]

            active_ids = [developer["id"] for developer in developers]
            placeholders = ",".join("?" for _ in active_ids)

            inactive = connection.execute(
                """
                SELECT COALESCE(SUM(amount_minor), 0) AS total
                FROM allocations
                WHERE currency = ?
                  AND developer_id NOT IN (
                """ + placeholders + ")",
                [currency] + active_ids,
            ).fetchone()["total"]

            available = total - inactive

            if available < 0:
                raise DistributionError(
                    "Existing inactive developer allocations exceed "
                    "the fund total."
                )

            base, remainder = divmod(available, len(developers))

            amounts = [
                base + (1 if index < remainder else 0)
                for index in range(len(developers))
            ]

            self._set_active_allocations(
                connection,
                currency,
                developers,
                amounts,
                "equal_allocation",
            )

    def distribute_custom(self, currency, entries):
        self._currency(currency)

        if not isinstance(entries, list):
            raise DistributionError(
                "Custom allocations must be a list."
            )

        with self._write() as connection:
            developers = connection.execute(
                """
                SELECT *
                FROM developers
                WHERE active = 1
                ORDER BY id
                """
            ).fetchall()

            if not developers:
                raise DistributionError(
                    "Add at least one active developer before assigning funds."
                )

            active_by_id = {
                developer["id"]: developer
                for developer in developers
            }

            requested = {}

            for entry in entries:
                if not isinstance(entry, dict):
                    raise DistributionError(
                        "Each custom allocation must include "
                        "a developer and amount."
                    )

                try:
                    developer_id = int(entry.get("developer_id"))
                except (TypeError, ValueError):
                    raise DistributionError(
                        "Invalid developer in custom allocations."
                    )

                if (
                    developer_id not in active_by_id
                    or developer_id in requested
                ):
                    raise DistributionError(
                        "Custom allocations must include each "
                        "active developer once."
                    )

                requested[developer_id] = parse_amount(
                    currency,
                    entry.get("amount"),
                )

            if set(requested) != set(active_by_id):
                raise DistributionError(
                    "Custom allocations must include every active developer."
                )

            total = connection.execute(
                """
                SELECT total_minor
                FROM funds
                WHERE currency = ?
                """,
                (currency,),
            ).fetchone()["total_minor"]

            inactive = connection.execute(
                """
                SELECT COALESCE(SUM(a.amount_minor), 0) AS total
                FROM allocations a
                JOIN developers d ON d.id = a.developer_id
                WHERE a.currency = ? AND d.active = 0
                """,
                (currency,),
            ).fetchone()["total"]

            proposed_total = sum(requested.values()) + inactive

            if proposed_total > total:
                raise DistributionError(
                    "Assigned values exceed the distributable funds."
                )

            self._set_active_allocations(
                connection,
                currency,
                developers,
                [
                    requested[developer["id"]]
                    for developer in developers
                ],
                "custom_allocation",
            )

    def record_payment(
        self,
        developer_id,
        currency,
        value,
        note="",
        category=None,
    ):
        self._currency(currency)

        amount_minor = parse_amount(currency, value)

        if amount_minor <= 0:
            raise DistributionError(
                "Payment amount must be greater than zero."
            )

        note = str(note).strip()

        if len(note) > 240:
            raise DistributionError(
                "Payment purpose must be 240 characters or fewer."
            )

        if not note:
            raise DistributionError(
                "Enter the purpose for this developer cash out."
            )

        payment_category = self._payment_category(
            currency,
            note,
            category,
        )

        with self._write() as connection:
            developer = self._developer(
                connection,
                developer_id,
            )

            if currency == "ROBUX" and not developer["active"]:
                raise DistributionError(
                    "Choose an active developer for this Robux cash out."
                )

            total = connection.execute(
                """
                SELECT total_minor
                FROM funds
                WHERE currency = ?
                """,
                (currency,),
            ).fetchone()["total_minor"]

            all_cashouts = self._received(connection, currency)

            if amount_minor > total - all_cashouts:
                raise DistributionError(
                    "Payment exceeds the current available balance."
                )

            now = self._now()

            connection.execute(
                """
                INSERT INTO payments
                    (developer_id, developer_name, currency,
                     amount_minor, note, category, authorized_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    developer_id,
                    developer["name"],
                    currency,
                    amount_minor,
                    note,
                    payment_category,
                    self.admin_name,
                    now,
                ),
            )

            self._event(
                connection,
                currency,
                "payment_recorded",
                developer["name"],
                amount_minor,
                note,
            )

    def summary(self):
        with self._read() as connection:
            developers = connection.execute(
                "SELECT * FROM developers ORDER BY id"
            ).fetchall()

            result = {}

            for currency in CURRENCIES:
                total = connection.execute(
                    """
                    SELECT total_minor
                    FROM funds
                    WHERE currency = ?
                    """,
                    (currency,),
                ).fetchone()["total_minor"]

                assigned = self._assigned(connection, currency)

                # All cash-outs reduce the available balance.
                all_cashouts = self._received(connection, currency)

                # Only Dev Payout transactions count in payout summaries.
                payout_received = self._payout_received(
                    connection,
                    currency,
                )

                payout_transactions = self._payout_count(
                    connection,
                    currency,
                )

                cash_in = connection.execute(
                    """
                    SELECT COALESCE(SUM(amount_minor), 0) AS total
                    FROM history
                    WHERE currency = ?
                      AND event_type = 'balance_added'
                    """,
                    (currency,),
                ).fetchone()["total"]

                manual_cash_out = connection.execute(
                    """
                    SELECT COALESCE(SUM(amount_minor), 0) AS total
                    FROM history
                    WHERE currency = ?
                      AND event_type = 'balance_removed'
                    """,
                    (currency,),
                ).fetchone()["total"]

                cash_out = manual_cash_out + all_cashouts

                rows = []

                for developer in developers:
                    share = self._assigned(
                        connection,
                        currency,
                        developer["id"],
                    )

                    paid = self._payout_received(
                        connection,
                        currency,
                        developer["id"],
                    )

                    developer_payout_transactions = self._payout_count(
                        connection,
                        currency,
                        developer["id"],
                    )

                    rows.append(
                        {
                            "id": developer["id"],
                            "name": developer["name"],
                            "active": bool(developer["active"]),
                            "assigned": format_amount(currency, share),
                            "received": format_amount(currency, paid),
                            "payout_transactions": (
                                developer_payout_transactions
                            ),
                            "remaining": format_amount(
                                currency,
                                max(share - paid, 0),
                            ),
                        }
                    )

                result[currency] = {
                    "total_distributable": format_amount(
                        currency,
                        total,
                    ),
                    "current_balance": format_amount(
                        currency,
                        total - all_cashouts,
                    ),
                    "cash_in": format_amount(
                        currency,
                        cash_in,
                    ),
                    "cash_out": format_amount(
                        currency,
                        cash_out,
                    ),
                    "total_assigned": format_amount(
                        currency,
                        assigned,
                    ),
                    "amount_received": format_amount(
                        currency,
                        payout_received,
                    ),
                    "payout_transactions": payout_transactions,
                    "remaining_to_receive": format_amount(
                        currency,
                        max(assigned - payout_received, 0),
                    ),
                    "unallocated": format_amount(
                        currency,
                        max(total - all_cashouts - assigned, 0),
                    ),
                    "developers": rows,
                }

            history = connection.execute(
                """
                SELECT *
                FROM history
                ORDER BY id DESC
                LIMIT 100
                """
            ).fetchall()

            result["history"] = [
                {
                    "currency": row["currency"],
                    "type": row["event_type"],
                    "developer": row["developer_name"],
                    "amount": format_amount(
                        row["currency"],
                        row["amount_minor"],
                    ),
                    "details": row["details"],
                    "authorized_by": row["authorized_by"],
                    "created_at": row["created_at"],
                }
                for row in history
            ]

            return result
