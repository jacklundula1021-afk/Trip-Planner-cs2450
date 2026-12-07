from models.data.SQLiteRepository import SQLiteRepository


class WalletRepository(SQLiteRepository):
    def get_wallet(self, membership_id: int) -> dict:
        with self._connection() as connection:
            budget = connection.execute(
                "SELECT budget_cents FROM member_wallets WHERE membership_id = ?",
                (membership_id,),
            ).fetchone()
            items = connection.execute(
                """SELECT item_id, kind, title, price_cents, image_type IS NOT NULL AS has_image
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
            row = connection.execute(
                """SELECT image_data, image_type FROM wallet_items
                   WHERE membership_id = ? AND item_id = ? AND image_data IS NOT NULL""",
                (membership_id, item_id),
            ).fetchone()
        return (row["image_data"], row["image_type"]) if row else None

    def save_wallet(self, membership_id: int, budget_cents: int | None,
                    items: list[dict], links: list[dict]) -> None:
        with self._connection() as connection:
            existing_images = {
                row["item_id"]: (row["image_data"], row["image_type"])
                for row in connection.execute(
                    """SELECT item_id, image_data, image_type FROM wallet_items
                       WHERE membership_id = ? AND image_data IS NOT NULL""",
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
                image = item.get("image")
                if image is None and item.get("image_id") is not None:
                    image = existing_images[item["image_id"]]
                image_data, image_type = image if image is not None else (None, None)
                connection.execute(
                    """INSERT INTO wallet_items
                       (membership_id, kind, title, price_cents, image_data, image_type)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (membership_id, item["kind"], item["title"], item["price_cents"],
                     image_data, image_type),
                )
            connection.executemany(
                "INSERT INTO wallet_links (membership_id, name, url) VALUES (?, ?, ?)",
                [(membership_id, link["name"], link["url"]) for link in links],
            )

