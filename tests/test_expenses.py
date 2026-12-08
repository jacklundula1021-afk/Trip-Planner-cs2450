# Tests expense forms and persistence through the Flask app and expense
# repository. For example, it checks that a receipt can be saved and viewed
# by trip members and that invalid photo uploads are rejected.
import io
import os
import tempfile
import unittest
from decimal import Decimal

from app import create_app
from models.TripExpenses import Expense


class ExpenseTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = os.path.join(self.directory.name, "expenses.sqlite3")
        self.app = create_app({"TESTING": True, "DATABASE": self.database})
        self.client = self.app.test_client()
        self.client.post("/login", data={"username": "alex"})
        self.repository = self.app.extensions["expense_repository"]

    def tearDown(self):
        self.directory.cleanup()

    def form(self, **overrides):
        data = {"description": "Dinner", "amount": "10.00", "beneficiaries": ["102", "103"]}
        data.update(overrides)
        return data

    def add_activity(self):
        response = self.client.post("/trips/1/activities/add", data={
            "name": "Museum", "location": "Museum", "location_latitude": "1",
            "location_longitude": "2", "start_date": "2030-07-04", "start_time": "10:00",
            "end_date": "2030-07-04", "end_time": "12:00", "estimatedCost": "10",
        })
        self.assertEqual(response.status_code, 302)
        return self.app.extensions["activity_repository"].get_activities(1)[0].activityId

    def test_save_reload_shared_expense_and_receipt(self):
        activity_id = self.add_activity()
        image = b"\x89PNG\r\n\x1a\nreceipt"
        response = self.client.post("/trips/1/expenses", data=self.form(
            activity_id=str(activity_id), receipt=(io.BytesIO(image), "receipt.png")
        ))
        self.assertEqual(response.status_code, 302)
        expense = self.repository.get_expenses(1)[0]
        self.assertEqual(expense["amount_cents"], 1000)
        self.assertEqual(expense["payer_name"], "Alex Morgan")
        self.assertEqual(expense["beneficiaries"], ["Jamie Chen", "Taylor Rivera"])
        self.assertEqual(expense["activity_name"], "Museum")
        receipt_url = f"/trips/1/expenses/{expense['expense_id']}/receipt"

        restarted = create_app({"TESTING": True, "DATABASE": self.database})
        other = restarted.test_client()
        other.post("/login", data={"username": "jamie"})
        page = other.get("/trips/1/expenses").get_data(as_text=True)
        self.assertIn("Dinner", page)
        self.assertIn("$5.00 each", page)
        self.assertIn("Museum", page)
        response = other.get(receipt_url)
        self.assertEqual(response.data, image)
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")

    def test_fractional_cent_is_displayed_rounded_without_allocating_it(self):
        response = self.client.post("/trips/1/expenses", data=self.form(
            beneficiaries=["101", "102", "103"]
        ), follow_redirects=True)
        self.assertIn(b"$3.33 each (rounded)", response.data)
        self.assertIn(b"decide any difference together", response.data)
        members = self.app.extensions["trip_repository"].get_trip_members(1)
        expense = Expense("Dinner")
        expense.recordExpense(Decimal("10.00"), members[0], members)
        self.assertEqual(expense.splitEqually(), Decimal("3.33"))
        expense.recordExpense(Decimal("0.05"), members[0], members[:2])
        self.assertEqual(expense.splitEqually(), Decimal("0.03"))

    def test_invalid_inputs_preserve_values_and_do_not_save(self):
        cases = [
            self.form(amount="0"), self.form(amount="1.001"), self.form(amount="-1"),
            self.form(beneficiaries=[]), self.form(beneficiaries=["102", "102"]),
            self.form(beneficiaries=["999"]), self.form(activity_id="999"),
            self.form(receipt=(io.BytesIO(b"bad"), "receipt.png")),
            self.form(receipt=(io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"x" * (5 * 1024 * 1024)), "big.png")),
        ]
        for data in cases:
            with self.subTest(data=list(data)):
                response = self.client.post("/trips/1/expenses", data=data)
                self.assertEqual(response.status_code, 400)
                self.assertIn(b'value="Dinner"', response.data)
                self.assertEqual(self.repository.get_expenses(1), [])

    def test_trip_isolation_and_cross_trip_activity_and_member_rejected(self):
        created = self.client.post("/trips/create", data={
            "name": "Other", "destination": "Paris", "start_date": "2030-01-01",
            "end_date": "2030-01-02", "estimatedCost": "20",
        })
        self.assertEqual(created.status_code, 302)
        trip_id = int(created.headers["Location"].split("/")[2])
        foreign_member = self.app.extensions["trip_repository"].get_trip_members(trip_id)[0].membershipId
        activity_id = self.add_activity()
        response = self.client.post(f"/trips/{trip_id}/expenses", data=self.form(
            beneficiaries=[str(foreign_member)], activity_id=str(activity_id)
        ))
        self.assertEqual(response.status_code, 400)
        response = self.client.post("/trips/1/expenses", data=self.form(beneficiaries=[str(foreign_member)]))
        self.assertEqual(response.status_code, 400)

        self.client.post("/trips/1/expenses", data=self.form(
            receipt=(io.BytesIO(b"\x89PNG\r\n\x1a\nreceipt"), "receipt.png")
        ))
        expense_id = self.repository.get_expenses(1)[0]["expense_id"]
        self.assertEqual(self.client.get(f"/trips/{trip_id}/expenses/{expense_id}/receipt").status_code, 404)
        self.assertNotIn(b"Dinner", self.client.get(f"/trips/{trip_id}/expenses").data)
        outsider = self.app.test_client()
        outsider.post("/login", data={"username": "outsider"})
        self.assertEqual(outsider.get("/trips/1/expenses").status_code, 403)
        self.assertEqual(outsider.post("/trips/1/expenses", data=self.form()).status_code, 403)
        self.assertEqual(outsider.get(f"/trips/1/expenses/{expense_id}/receipt").status_code, 403)


if __name__ == "__main__":
    unittest.main()
