# Saves shared expenses in SQLite and stores receipt photos through
# ImageStorage. The expense controller calls this repository to save an
# expense and retrieve its receipt; for example, trip members can open the
# saved receipt from the expense page.
import logging

from models.TripExpenses import Expense
from models.data.SQLiteRepository import SQLiteRepository
from services.image_storage import ImageStorage


class ExpenseRepository(SQLiteRepository):
    def __init__(self, database_path: str, image_storage: ImageStorage) -> None:
        super().__init__(database_path)
        self.image_storage = image_storage

    def save_expense(self, trip_id: int, expense: Expense, activity_id: int | None) -> int:
        payer = expense.payer
        beneficiaries = expense.beneficiaries
        if payer is None or not beneficiaries:
            raise ValueError("Select a payer and at least one trip member.")
        ids = [member.membershipId for member in beneficiaries]
        if len(set(ids)) != len(ids):
            raise ValueError("Each trip member can only be selected once.")
        filename = None
        try:
            with self._connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                active_ids = {
                    row["membership_id"] for row in connection.execute(
                        "SELECT membership_id FROM trip_members WHERE trip_id = ? AND status = 'active'",
                        (trip_id,),
                    )
                }
                if payer.membershipId not in active_ids or any(member_id not in active_ids for member_id in ids):
                    raise ValueError("Select only active members of this trip.")
                if activity_id is not None and connection.execute(
                    "SELECT 1 FROM activities WHERE activity_id = ? AND trip_id = ? AND status <> 'cancelled'",
                    (activity_id, trip_id),
                ).fetchone() is None:
                    raise ValueError("Select an available activity from this trip.")
                if expense.receipt is not None:
                    filename = self.image_storage.save(*expense.receipt)
                cursor = connection.execute(
                    """INSERT INTO expenses
                       (trip_id, payer_id, activity_id, description, amount_cents, paid_at, receipt_path)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (trip_id, payer.membershipId, activity_id, expense.description,
                     int(expense.amount * 100), expense.paidAt.isoformat(), filename),
                )
                expense_id = cursor.lastrowid
                if expense_id is None:
                    raise RuntimeError("The new expense did not receive an ID.")
                connection.executemany(
                    "INSERT INTO expense_beneficiaries (expense_id, membership_id) VALUES (?, ?)",
                    [(expense_id, member_id) for member_id in ids],
                )
        except Exception:
            if filename is not None:
                try:
                    self.image_storage.delete(filename)
                except OSError:
                    logging.exception("Could not remove receipt after failed expense save: %s", filename)
            raise
        return expense_id

    def get_expenses(self, trip_id: int) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT e.expense_id, e.description, e.amount_cents, e.paid_at,
                          e.receipt_path IS NOT NULL AS has_receipt, u.name AS payer_name,
                          a.name AS activity_name
                   FROM expenses e
                   JOIN trip_members tm ON tm.membership_id = e.payer_id
                   JOIN users u ON u.user_id = tm.user_id
                   LEFT JOIN activities a ON a.activity_id = e.activity_id
                   WHERE e.trip_id = ? ORDER BY e.expense_id DESC""",
                (trip_id,),
            ).fetchall()
            members = connection.execute(
                """SELECT eb.expense_id, u.name FROM expense_beneficiaries eb
                   JOIN expenses e ON e.expense_id = eb.expense_id
                   JOIN trip_members tm ON tm.membership_id = eb.membership_id
                   JOIN users u ON u.user_id = tm.user_id
                   WHERE e.trip_id = ? ORDER BY eb.membership_id""",
                (trip_id,),
            ).fetchall()
        names: dict[int, list[str]] = {}
        for member in members:
            names.setdefault(member["expense_id"], []).append(member["name"])
        return [dict(row, beneficiaries=names.get(row["expense_id"], [])) for row in rows]

    def get_expense_receipt(self, trip_id: int, expense_id: int) -> tuple[bytes, str] | None:
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = connection.execute(
                """SELECT receipt_path FROM expenses
                   WHERE trip_id = ? AND expense_id = ? AND receipt_path IS NOT NULL""",
                (trip_id, expense_id),
            ).fetchone()
            return self.image_storage.read(row["receipt_path"]) if row else None

