# Tests the filesystem image flow through the Flask app and repositories using
# temporary databases and upload directories. For example, it checks that a
# ticket photo survives a restart and is removed only when no longer referenced.
import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app import create_app
from services.image_storage import ImageStorage


PNG = b"\x89PNG\r\n\x1a\nsample image"


class UploadFilesTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = os.path.join(self.directory.name, "trip.sqlite3")
        self.uploads = Path(self.directory.name) / "uploads"
        self.config = {"TESTING": True, "DATABASE": self.database, "UPLOAD_FOLDER": str(self.uploads)}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.post("/login", data={"username": "alex"})

    def tearDown(self):
        self.directory.cleanup()

    def save_wallet(self, item_id=None, image=None, empty=False):
        items = [] if empty else [{"kind": "ticket", "title": "Ticket", "price": "", "image_id": item_id}]
        data = {"wallet": json.dumps({"budget": "", "items": items, "links": []})}
        if image is not None:
            data["image_0"] = (io.BytesIO(image), "ticket.png")
        return self.client.post("/trips/1/wallet/manage", data=data)

    def test_wallet_files_are_private_persistent_and_removed_when_unused(self):
        self.assertEqual(self.save_wallet(image=PNG).status_code, 200)
        repo = self.app.extensions["wallet_repository"]
        item = repo.get_wallet(101)["items"][0]
        with closing(sqlite3.connect(self.database)) as connection:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(wallet_items)")}
            filename = connection.execute("SELECT image_path FROM wallet_items").fetchone()[0]
        self.assertNotIn("image_data", columns)
        self.assertRegex(filename, r"^[0-9a-f]{32}\.png$")
        self.assertEqual((self.uploads / filename).read_bytes(), PNG)
        url = f"/trips/1/wallet/images/{item['item_id']}"
        self.assertEqual(self.client.get(url).data, PNG)
        other = self.app.test_client()
        other.post("/login", data={"username": "jamie"})
        self.assertEqual(other.get(url).status_code, 404)

        restarted = create_app(self.config)
        client = restarted.test_client()
        client.post("/login", data={"username": "alex"})
        self.assertEqual(client.get(url).data, PNG)
        self.assertEqual(self.save_wallet(item_id=item["item_id"]).status_code, 200)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT image_path FROM wallet_items").fetchone()[0], filename)
        self.assertEqual(self.save_wallet(empty=True).status_code, 200)
        self.assertFalse((self.uploads / filename).exists())
        self.assertEqual(self.save_wallet(image=PNG).status_code, 200)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertNotEqual(connection.execute("SELECT image_path FROM wallet_items").fetchone()[0], filename)

    def test_receipt_file_survives_activity_cancellation_and_shared_reference(self):
        response = self.client.post("/trips/1/activities/add", data={
            "name": "Museum", "location": "Museum", "location_latitude": "1", "location_longitude": "2",
            "start_date": "2030-07-04", "start_time": "10:00", "end_date": "2030-07-04",
            "end_time": "11:00", "estimatedCost": "10",
        })
        self.assertEqual(response.status_code, 302)
        activity_id = self.app.extensions["activity_repository"].get_activities(1)[0].activityId
        response = self.client.post("/trips/1/expenses", data={
            "description": "Receipt", "amount": "10", "beneficiaries": ["102"],
            "activity_id": str(activity_id), "receipt": (io.BytesIO(PNG), "receipt.png"),
        })
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(self.database)) as connection:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(expenses)")}
            filename = connection.execute("SELECT receipt_path FROM expenses").fetchone()[0]
        self.assertNotIn("receipt_data", columns)
        self.assertEqual((self.uploads / filename).read_bytes(), PNG)
        self.assertEqual(self.client.post(f"/trips/1/activities/{activity_id}/delete").status_code, 302)
        self.assertEqual(self.client.get("/trips/1/expenses/1/receipt").data, PNG)
        outsider = self.app.test_client()
        outsider.post("/login", data={"username": "outsider"})
        self.assertEqual(outsider.get("/trips/1/expenses/1/receipt").status_code, 403)

        self.assertEqual(self.save_wallet(image=PNG).status_code, 200)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            old_path = connection.execute("SELECT image_path FROM wallet_items").fetchone()[0]
            connection.execute("UPDATE expenses SET receipt_path = ?", (old_path,))
        self.assertEqual(self.save_wallet(empty=True).status_code, 200)
        self.assertTrue((self.uploads / old_path).exists())
        self.assertEqual(self.client.get("/trips/1/expenses/1/receipt").data, PNG)

    def test_failed_write_rolls_back_new_files_and_wallet(self):
        storage = self.app.extensions["wallet_repository"].image_storage
        original_save = storage.save
        calls = 0

        def fail_second(data, mime):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("disk full")
            return original_save(data, mime)

        items = [{"kind": "ticket", "title": "Ticket", "price": "", "image_id": None}] * 2
        with patch.object(storage, "save", side_effect=fail_second), self.assertRaises(OSError):
            self.client.post("/trips/1/wallet/manage", data={
                "wallet": json.dumps({"budget": "", "items": items, "links": []}),
                "image_0": (io.BytesIO(PNG), "first.png"),
                "image_1": (io.BytesIO(PNG), "second.png"),
            })
        self.assertEqual(list(self.uploads.iterdir()), [])
        self.assertEqual(self.app.extensions["wallet_repository"].get_wallet(101)["items"], [])

    def test_cleanup_is_safe_if_another_cleanup_removed_the_file(self):
        storage = ImageStorage(str(self.uploads))
        filename = storage.save(PNG, "image/png")
        storage.delete(filename)
        with self.assertLogs(level="WARNING"):
            storage.delete(filename)

    def test_legacy_empty_columns_upgrade_without_losing_other_data(self):
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.executescript("""
                DROP TABLE wallet_items;
                CREATE TABLE wallet_items (
                    item_id INTEGER PRIMARY KEY AUTOINCREMENT, membership_id INTEGER NOT NULL,
                    kind TEXT NOT NULL, title TEXT NOT NULL, price_cents INTEGER,
                    image_data BLOB, image_type TEXT,
                    CHECK ((image_data IS NULL) = (image_type IS NULL))
                );
                INSERT INTO wallet_items VALUES (7, 101, 'ticket', 'Existing ticket', NULL, NULL, NULL);
            """)
        restarted = create_app(self.config)
        self.assertEqual(restarted.extensions["wallet_repository"].get_wallet(101)["items"][0]["title"], "Existing ticket")
        self.assertEqual(self.save_wallet(image=PNG).status_code, 200)
        with closing(sqlite3.connect(self.database)) as connection:
            row = connection.execute("SELECT image_data, image_type, image_path FROM wallet_items").fetchone()
        self.assertIsNone(row[0])
        self.assertIsNone(row[1])
        self.assertTrue((self.uploads / row[2]).is_file())

    def test_existing_blob_images_are_not_silently_discarded(self):
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.executescript("""
                DROP TABLE wallet_items;
                CREATE TABLE wallet_items (
                    item_id INTEGER PRIMARY KEY, membership_id INTEGER NOT NULL,
                    kind TEXT NOT NULL, title TEXT NOT NULL, price_cents INTEGER,
                    image_data BLOB, image_type TEXT
                );
            """)
            connection.execute("INSERT INTO wallet_items VALUES (7, 101, 'ticket', 'Old', NULL, ?, 'image/png')", (PNG,))
        with self.assertRaisesRegex(RuntimeError, "Existing images remain"):
            create_app(self.config)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT image_data FROM wallet_items").fetchone()[0], PNG)
