# Saves and retrieves each member's wallet using SQLite and ImageStorage.
# The wallet controller calls this repository when a member adds a ticket
# photo or opens it later; removing a photo also checks that no wallet item
# or expense still references its file before deleting it.
import logging

from models.data.SQLiteRepository import SQLiteRepository
from services.image_storage import ImageStorage


class WalletRepository(SQLiteRepository):
    def __init__(self, database_path: str, image_storage: ImageStorage) -> None:
        super().__init__(database_path)
        self.image_storage = image_storage

    def get_wallet(self, membership_id: int) -> dict:
        with self._connection() as connection:
            budget = connection.execute(
                "SELECT budget_cents FROM member_wallets WHERE membership_id = ?",
                (membership_id,),
            ).fetchone()
            items = connection.execute(
                """SELECT item_id, kind, title, price_cents, image_path IS NOT NULL AS has_image
                   FROM wallet_items WHERE membership_id = ? ORDER BY item_id""",
                (membership_id,),
            ).fetchall()
            links = connection.execute(
                "SELECT name, url FROM wallet_links WHERE membership_id = ? ORDER BY link_id",
                (membership_id,),
            ).fetchall()
        return {
            "budget_cents": budget["budget_cents"] if budget is not None else None,
            "items": [dict(row) for row in items],
            "links": [dict(row) for row in links],
        }

    def get_wallet_image(self, membership_id: int, item_id: int) -> tuple[bytes, str] | None:
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = connection.execute(
                """SELECT image_path FROM wallet_items
                   WHERE membership_id = ? AND item_id = ? AND image_path IS NOT NULL""",
                (membership_id, item_id),
            ).fetchone()
            return self.image_storage.read(row["image_path"]) if row else None

    def save_wallet(self, membership_id: int, budget_cents: int | None,
                    items: list[dict], links: list[dict]) -> None:
        created: list[str] = []
        try:
            with self._connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                existing_images = {
                    row["item_id"]: row["image_path"]
                    for row in connection.execute(
                        """SELECT item_id, image_path FROM wallet_items
                           WHERE membership_id = ? AND image_path IS NOT NULL""",
                        (membership_id,),
                    )
                }
                for item in items:
                    image_id = item.get("image_id")
                    if image_id is not None and image_id not in existing_images:
                        raise ValueError("A saved image no longer exists. Reload the form and try again.")
                connection.execute(
                    """INSERT INTO member_wallets (membership_id, budget_cents) VALUES (?, ?)
                       ON CONFLICT(membership_id) DO UPDATE SET budget_cents = excluded.budget_cents""",
                    (membership_id, budget_cents),
                )
                connection.execute("DELETE FROM wallet_items WHERE membership_id = ?", (membership_id,))
                connection.execute("DELETE FROM wallet_links WHERE membership_id = ?", (membership_id,))
                for item in items:
                    image_path = None
                    if item.get("image") is not None:
                        image_path = self.image_storage.save(*item["image"])
                        created.append(image_path)
                    elif item.get("image_id") is not None:
                        image_path = existing_images[item["image_id"]]
                    connection.execute(
                        """INSERT INTO wallet_items (membership_id, kind, title, price_cents, image_path)
                           VALUES (?, ?, ?, ?, ?)""",
                        (membership_id, item["kind"], item["title"], item["price_cents"], image_path),
                    )
                connection.executemany(
                    "INSERT INTO wallet_links (membership_id, name, url) VALUES (?, ?, ?)",
                    [(membership_id, link["name"], link["url"]) for link in links],
                )
        except Exception:
            for filename in created:
                try:
                    self.image_storage.delete(filename)
                except OSError:
                    logging.exception("Could not remove image after failed wallet save: %s", filename)
            raise

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            for filename in set(existing_images.values()):
                referenced = connection.execute(
                    """SELECT 1 FROM wallet_items WHERE image_path = ?
                       UNION ALL SELECT 1 FROM expenses WHERE receipt_path = ? LIMIT 1""",
                    (filename, filename),
                ).fetchone()
                if referenced is None:
                    self.image_storage.delete(filename)

