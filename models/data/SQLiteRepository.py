# Provides transactional SQLite connections and initializes or upgrades tables
# for the repositories created by app.py. For example, it creates tables for
# trips, activities, wallets, and expenses, including filename columns that
# let the wallet and expense repositories find uploaded files. Existing embedded
# images are not migrated; startup reports them rather than discarding them.
import secrets
import sqlite3
from contextlib import contextmanager
from typing import Iterator


class SQLiteRepository:
    def __init__(self, database_path: str) -> None:
        self.database_path = database_path

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        # This allows access to rows by column name, like row["user_id"].
        connection.row_factory = sqlite3.Row
        # SQLite foreign-key checks must be enabled for each connection.
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            # yield pauses here while the with-block uses the connection.
            # When it finishes, commit; on error, roll back and raise it.
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


class Database(SQLiteRepository):
    def initialize_schema(self) -> None:
        # Initialize the database schema for trips, users, trip members, activities, activity participants, and activity locations.
        # This list describes the original schema. The migration below also
        # adds trip details and usernames; the schema also includes trip_invitations.
        """ 
        trips table(trip_id) , 
        users table(user_id, name), 
        trip_members table(membership_id,trip_id, user_id, role, status), 
        activities table(activity_id, trip_id, name, location, start_time,end_time, estimated_cost, status),
        activity_participants table(activity_id, membership_id),
        activity_locations table(activity_id, latitude, longitude)
        """
        with self._connection() as connection:
            # executescript runs several SQL statements at once.
            # IF NOT EXISTS keeps existing tables, but doesn't update them.
            # PRIMARY KEY identifies a row; REFERENCES links it to another
            # table. UNIQUE stops duplicate trip/user memberships.
            # activity_participants connects activities and members: each can
            # be linked to many of the other. ON DELETE CASCADE removes an
            # activity's participant/location rows if the activity is deleted.
            # CHECK limits which coordinates can be saved.
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS trips (
                    trip_id INTEGER PRIMARY KEY
                );

                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS trip_members (
                    membership_id INTEGER PRIMARY KEY,
                    trip_id INTEGER NOT NULL REFERENCES trips(trip_id),
                    user_id INTEGER NOT NULL REFERENCES users(user_id),
                    role TEXT NOT NULL,
                    status TEXT NOT NULL,
                    UNIQUE (trip_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS activities (
                    activity_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER NOT NULL REFERENCES trips(trip_id),
                    name TEXT NOT NULL,
                    location TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    estimated_cost TEXT NOT NULL,
                    status TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS activity_trip_schedule
                    ON activities (trip_id, start_time, end_time);

                CREATE TABLE IF NOT EXISTS activity_participants (
                    activity_id INTEGER NOT NULL
                        REFERENCES activities(activity_id) ON DELETE CASCADE,
                    membership_id INTEGER NOT NULL
                        REFERENCES trip_members(membership_id),
                    PRIMARY KEY (activity_id, membership_id)
                );

                CREATE TABLE IF NOT EXISTS activity_locations (
                    activity_id INTEGER PRIMARY KEY
                        REFERENCES activities(activity_id) ON DELETE CASCADE,
                    latitude REAL NOT NULL CHECK (latitude BETWEEN -90 AND 90),
                    longitude REAL NOT NULL CHECK (longitude BETWEEN -180 AND 180)
                );

                CREATE TABLE IF NOT EXISTS trip_invitations (
                    trip_id INTEGER PRIMARY KEY REFERENCES trips(trip_id),
                    code TEXT NOT NULL UNIQUE
                );

                CREATE TABLE IF NOT EXISTS member_wallets (
                    membership_id INTEGER PRIMARY KEY REFERENCES trip_members(membership_id),
                    budget_cents INTEGER CHECK (budget_cents >= 0)
                );

                CREATE TABLE IF NOT EXISTS wallet_items (
                    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    membership_id INTEGER NOT NULL REFERENCES trip_members(membership_id),
                    kind TEXT NOT NULL CHECK (kind IN ('ticket', 'stay')),
                    title TEXT NOT NULL,
                    price_cents INTEGER CHECK (price_cents >= 0),
                    image_path TEXT
                );

                CREATE INDEX IF NOT EXISTS wallet_items_member ON wallet_items (membership_id);

                CREATE TABLE IF NOT EXISTS wallet_links (
                    link_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    membership_id INTEGER NOT NULL REFERENCES trip_members(membership_id),
                    name TEXT NOT NULL,
                    url TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS expenses (
                    expense_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER NOT NULL REFERENCES trips(trip_id),
                    payer_id INTEGER NOT NULL REFERENCES trip_members(membership_id),
                    activity_id INTEGER REFERENCES activities(activity_id),
                    description TEXT NOT NULL,
                    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                    paid_at TEXT NOT NULL,
                    receipt_path TEXT
                );

                CREATE TABLE IF NOT EXISTS expense_beneficiaries (
                    expense_id INTEGER NOT NULL REFERENCES expenses(expense_id) ON DELETE CASCADE,
                    membership_id INTEGER NOT NULL REFERENCES trip_members(membership_id),
                    PRIMARY KEY (expense_id, membership_id)
                );

                CREATE INDEX IF NOT EXISTS expenses_trip ON expenses (trip_id, expense_id);
                """
            )
            # To update an old table, PRAGMA table_info shows its columns.
            # This set comprehension collects their names, so the code adds only
            # the columns that are missing.
            trip_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(trips)")
            }
            for name in ("name", "destination", "start_date", "end_date", "estimated_cost", "currency"):
                if name not in trip_columns:
                    # The column name comes from the fixed tuple, not user input.
                    # An f-string is used because SQL placeholders can't be used
                    # for column names.
                    connection.execute(f"ALTER TABLE trips ADD COLUMN {name} TEXT")
            user_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(users)")
            }
            if "username" not in user_columns:
                connection.execute("ALTER TABLE users ADD COLUMN username TEXT")
            activity_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(activities)")
            }
            if "description" not in activity_columns:
                connection.execute("ALTER TABLE activities ADD COLUMN description TEXT NOT NULL DEFAULT ''")
            for table, blob_column, path_column in (
                ("wallet_items", "image_data", "image_path"),
                ("expenses", "receipt_data", "receipt_path"),
            ):
                columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
                if blob_column in columns and connection.execute(
                    f"SELECT 1 FROM {table} WHERE {blob_column} IS NOT NULL LIMIT 1"
                ).fetchone():
                    raise RuntimeError(
                        f"Existing images remain in {table}. Back up and clear those images before upgrading."
                    )
                if path_column not in columns:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {path_column} TEXT")
            # COLLATE NOCASE makes username uniqueness case-insensitive.
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS user_username ON users(username COLLATE NOCASE)"
            )
            # This adds the sample trip, users, and memberships. OR IGNORE
            # avoids duplicates when the app starts again. executemany runs the
            # same SQL statement once for each tuple of values.
            connection.execute("INSERT OR IGNORE INTO trips (trip_id) VALUES (1)")
            connection.executemany(
                "INSERT OR IGNORE INTO users (user_id, name) VALUES (?, ?)",
                [
                    (1, "Alex Morgan"),
                    (2, "Jamie Chen"),
                    (3, "Taylor Rivera"),
                ],
            )
            connection.executemany(
                "UPDATE users SET username = ? WHERE user_id = ? AND username IS NULL",
                [("alex", 1), ("jamie", 2), ("taylor", 3)],
            )
            connection.executemany(
                """
                INSERT OR IGNORE INTO trip_members
                    (membership_id, trip_id, user_id, role, status)
                VALUES (?, 1, ?, ?, 'active')
                """,
                [
                    (101, 1, "organizer"),
                    (102, 2, "participant"),
                    (103, 3, "participant"),
                ],
            )
            # Keep trip 1's existing invitation, or create a random URL-safe
            # code if it doesn't have one yet.
            connection.execute(
                """INSERT INTO trip_invitations (trip_id, code) VALUES (?, ?)
                   ON CONFLICT(trip_id) DO NOTHING""",
                (1, secrets.token_urlsafe(18)),
            )

