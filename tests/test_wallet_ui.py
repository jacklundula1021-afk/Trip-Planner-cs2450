# Tests wallet pages and persistence through the Flask app and its wallet
# repository. For example, it checks that a member can save a ticket photo
# while another member cannot access that private wallet image.
import io
import json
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

    def test_wallet_page_starts_empty_and_shows_wallet_controls(self) -> None:
        response = self.client.get("/trips/1/wallet")
        page = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("Wallet hub", page)
        self.assertNotIn("Money left", page)
        self.assertIn("No tickets or stays yet", page)
        self.assertNotIn('class="wallet-item-card', page)
        self.assertIn('href="/trips/1/wallet/manage"', page)
        self.assertIn("Open Google Wallet", page)
        self.assertIn('href="https://wallet.google.com/"', page)
        self.assertIn('id="wallet-image-gallery"', page)
        self.assertIn("Total budget", page)
        self.assertIn('aria-valuenow="0"', page)
        self.assertIn(
            'href="/trips/1/wallet" class="trip-nav-link active"',
            page,
        )
        self.assertNotIn("Sample wallet figures", page)

    def test_wallet_management_is_a_separate_form(self) -> None:
        response = self.client.get("/trips/1/wallet/manage")
        page = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("Manage wallet", page)
        self.assertIn("Tickets", page)
        self.assertIn("Accommodation", page)
        self.assertIn("Link URL", page)
        self.assertIn("Accommodation photo (optional)", page)
        self.assertEqual(page.count('data-field="image-preview"'), 2)
        self.assertIn(
            "Enter a price only if you want it counted as an expense in the total budget you set.",
            page,
        )
        self.assertNotIn("Price (optional)", page)
        self.assertIn("Back to Wallet", page)
        self.assertIn("Save wallet", page)

    def test_wallet_persists_edits_photos_and_is_isolated_by_member(self) -> None:
        image = b"\x89PNG\r\n\x1a\nwallet image"
        data = {
            "budget": "1000.00",
            "items": [
                {"kind": "ticket", "title": "Flight", "price": "120.50", "image_id": None},
                {"kind": "stay", "title": "Paris hotel", "price": "", "image_id": None},
            ],
            "links": [{"name": "Booking", "url": "https://example.com/booking"}],
        }
        response = self.client.post(
            "/trips/1/wallet/manage",
            data={"wallet": json.dumps(data), "image_0": (io.BytesIO(image), "ticket.png")},
        )
        self.assertEqual(response.status_code, 200)

        repository = self.app.extensions["wallet_repository"]
        wallet = repository.get_wallet(101)
        self.assertEqual(wallet["budget_cents"], 100000)
        self.assertEqual(wallet["items"][0]["price_cents"], 12050)
        self.assertIsNone(wallet["items"][1]["price_cents"])
        self.assertEqual(wallet["links"][0]["url"], "https://example.com/booking")
        item_id = wallet["items"][0]["item_id"]
        image_url = f"/trips/1/wallet/images/{item_id}"
        self.assertEqual(self.client.get(image_url).data, image)

        other = self.app.test_client()
        other.post("/login", data={"username": "jamie"})
        self.assertEqual(other.get(image_url).status_code, 404)
        self.assertNotIn("Flight", other.get("/trips/1/wallet").get_data(as_text=True))
        self.assertEqual(repository.get_wallet(102)["items"], [])

        restarted = create_app({"TESTING": True, "DATABASE": repository.database_path})
        client = restarted.test_client()
        client.post("/login", data={"username": "alex"})
        self.assertIn("Flight", client.get("/trips/1/wallet/manage").get_data(as_text=True))
        self.assertEqual(client.get(image_url).data, image)

        data["items"][0]["image_id"] = item_id
        data["items"][0]["title"] = "Updated flight"
        self.assertEqual(client.post(
            "/trips/1/wallet/manage", data={"wallet": json.dumps(data)}
        ).status_code, 200)
        updated = restarted.extensions["wallet_repository"].get_wallet(101)
        new_id = updated["items"][0]["item_id"]
        self.assertEqual(client.get(f"/trips/1/wallet/images/{new_id}").data, image)
        self.assertEqual(updated["items"][0]["title"], "Updated flight")

        data["items"][0]["image_id"] = None
        self.assertEqual(client.post(
            "/trips/1/wallet/manage", data={"wallet": json.dumps(data)}
        ).status_code, 200)
        without_photo = restarted.extensions["wallet_repository"].get_wallet(101)
        self.assertFalse(without_photo["items"][0]["has_image"])

        data["items"] = []
        data["links"] = []
        self.assertEqual(client.post(
            "/trips/1/wallet/manage", data={"wallet": json.dumps(data)}
        ).status_code, 200)
        self.assertEqual(client.get(f"/trips/1/wallet/images/{new_id}").status_code, 404)
        self.assertEqual(restarted.extensions["wallet_repository"].get_wallet(101)["links"], [])

    def test_invalid_wallet_save_does_not_replace_existing_data(self) -> None:
        good = {"budget": "10.00", "items": [], "links": []}
        self.assertEqual(self.client.post(
            "/trips/1/wallet/manage", data={"wallet": json.dumps(good)}
        ).status_code, 200)
        bad_values = [
            {"budget": "-1", "items": [], "links": []},
            {"budget": "1.001", "items": [], "links": []},
            {"budget": "1", "items": [], "links": [{"name": "bad", "url": "javascript:alert(1)"}]},
            {"budget": "1", "items": [{"kind": "ticket", "title": "A", "price": "", "image_id": 999}], "links": []},
        ]
        for value in bad_values:
            response = self.client.post("/trips/1/wallet/manage", data={"wallet": json.dumps(value)})
            self.assertEqual(response.status_code, 400)
            self.assertTrue(response.get_json()["error"])
            self.assertEqual(self.app.extensions["wallet_repository"].get_wallet(101)["budget_cents"], 1000)

        bad_image = {"budget": "1", "items": [{"kind": "ticket", "title": "A", "price": ""}], "links": []}
        response = self.client.post(
            "/trips/1/wallet/manage",
            data={"wallet": json.dumps(bad_image), "image_0": (io.BytesIO(b"not an image"), "bad.png")},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.app.extensions["wallet_repository"].get_wallet(101)["budget_cents"], 1000)

    def test_nonmember_cannot_save_or_access_wallet_images(self) -> None:
        other = self.app.test_client()
        other.post("/login", data={"username": "newuser"})
        self.assertEqual(other.get("/trips/1/wallet/manage").status_code, 403)
        self.assertEqual(other.post(
            "/trips/1/wallet/manage",
            data={"wallet": json.dumps({"budget": "10", "items": [], "links": []})},
        ).status_code, 403)
        self.assertEqual(other.get("/trips/1/wallet/images/1").status_code, 403)

    def test_wallet_page_returns_not_found_for_unknown_trip(self) -> None:
        response = self.client.get("/trips/999/wallet")

        self.assertEqual(response.status_code, 404)

    def test_wallet_management_returns_not_found_for_unknown_trip(self) -> None:
        response = self.client.get("/trips/999/wallet/manage")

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
        code = self.app.extensions["trip_repository"].get_invitation_code(trip_id)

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
            self.assertIn("No tickets or stays yet", page)


if __name__ == "__main__":
    unittest.main()
