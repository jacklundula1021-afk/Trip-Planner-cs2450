import os
import tempfile
import unittest

from app import create_app


class WalletUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        database_path = os.path.join(self.temporary_directory.name, "wallet.sqlite3")
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": database_path,
            }
        )
        self.client = self.app.test_client()
        self.client.post("/login", data={"username": "alex"})

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_wallet_page_shows_budget_cards_and_active_trip_navigation(self) -> None:
        response = self.client.get("/trips/1/wallet")
        page = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("Flight ticket", page)
        self.assertIn("Hotel", page)
        self.assertIn("Money left", page)
        self.assertIn("Total budget", page)
        self.assertIn('aria-valuenow="53"', page)
        self.assertIn(
            'href="/trips/1/wallet" class="trip-nav-link active"',
            page,
        )
        self.assertIn("Sample wallet figures", page)

    def test_wallet_page_returns_not_found_for_unknown_trip(self) -> None:
        response = self.client.get("/trips/999/wallet")

        self.assertEqual(response.status_code, 404)

    def test_wallet_shows_only_current_trip_members_after_joining(self) -> None:
        response = self.client.post(
            "/trips/create",
            data={
                "name": "City break",
                "destination": "Paris",
                "start_date": "2030-07-04",
                "end_date": "2030-07-10",
                "estimatedCost": "500",
            },
        )
        self.assertEqual(response.status_code, 302)
        wallet_url = response.headers["Location"]
        trip_id = int(wallet_url.split("/")[2])
        code = self.app.extensions["activity_repository"].get_invitation_code(trip_id)

        page = self.client.get(wallet_url).get_data(as_text=True)
        self.assertIn("Trip participants", page)
        self.assertIn("Alex Morgan", page)
        self.assertNotIn("Jamie Chen", page)

        participant = self.app.test_client()
        participant.post("/login", data={"username": "jamie"})
        self.assertEqual(participant.post("/trips/join", data={"code": code}).status_code, 302)
        for client in (self.client, participant):
            page = client.get(wallet_url).get_data(as_text=True)
            self.assertIn("Alex Morgan", page)
            self.assertIn("Jamie Chen", page)
            self.assertNotIn("Taylor Rivera", page)


if __name__ == "__main__":
    unittest.main()
