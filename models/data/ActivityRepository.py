import sqlite3
import secrets
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import Iterator

from models.TripMembership import TripMember
from models.TripExpenses import Expense
from models.TripPlanning import Activity, Trip
from models.User import User


# Big picture: this repository connects Python objects and SQLite.
# Controllers call these methods to save objects as database rows or turn
# rows back into Trip, User, Activity, and TripMember objects. IDs connect the
# related rows across the tables.
class ActivityRepository:
    # "self" is this repository instance. The database path is saved to connect
    # later. ": str" and "-> None" are type hints, not conversions or values.
    def __init__(self, database_path: str) -> None:
        self.database_path = database_path

    # @contextmanager allows "with self._connection() as connection".
    # Iterator[...] describes the connection passed to the with-block.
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
                    status TEXT NOT NULL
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
                    image_data BLOB,
                    image_type TEXT,
                    CHECK ((image_data IS NULL) = (image_type IS NULL))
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
                    receipt_data BLOB,
                    receipt_type TEXT,
                    CHECK ((receipt_data IS NULL) = (receipt_type IS NULL))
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


    def save_expense(self, trip_id: int, expense: Expense, activity_id: int | None) -> int:
        payer = expense.payer
        beneficiaries = expense.beneficiaries
        if payer is None or not beneficiaries:
            raise ValueError("Select a payer and at least one trip member.")
        ids = [member.membershipId for member in beneficiaries]
        if len(set(ids)) != len(ids):
            raise ValueError("Each trip member can only be selected once.")
        with self._connection() as connection:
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
            receipt_data, receipt_type = expense.receipt if expense.receipt else (None, None)
            cursor = connection.execute(
                """INSERT INTO expenses
                   (trip_id, payer_id, activity_id, description, amount_cents, paid_at, receipt_data, receipt_type)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (trip_id, payer.membershipId, activity_id, expense.description,
                 int(expense.amount * 100), expense.paidAt.isoformat(), receipt_data, receipt_type),
            )
            expense_id = cursor.lastrowid
            if expense_id is None:
                raise RuntimeError("The new expense did not receive an ID.")
            connection.executemany(
                "INSERT INTO expense_beneficiaries (expense_id, membership_id) VALUES (?, ?)",
                [(expense_id, member_id) for member_id in ids],
            )
            return expense_id

    def get_expenses(self, trip_id: int) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT e.expense_id, e.description, e.amount_cents, e.paid_at,
                          e.receipt_data IS NOT NULL AS has_receipt, u.name AS payer_name,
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
            row = connection.execute(
                """SELECT receipt_data, receipt_type FROM expenses
                   WHERE trip_id = ? AND expense_id = ? AND receipt_data IS NOT NULL""",
                (trip_id, expense_id),
            ).fetchone()
        return (row["receipt_data"], row["receipt_type"]) if row else None

    # ----------------------------------------------------------------
    # Trip-related methods
    #-----------------------------------------------------------------


    def get_trip(self, trip_id: int) -> Trip | None:
        """Retrieve a trip by its ID."""

        # "Trip | None" means the result is a Trip if found, otherwise None.
        # ? is a placeholder for trip_id, passed separately in the tuple.
        # The comma in (trip_id,) makes it a one-item tuple.
        with self._connection() as connection:
            trip_row = connection.execute(
                """SELECT trip_id, name, destination, start_date, end_date,
                          estimated_cost, currency FROM trips WHERE trip_id = ?""",
                (trip_id,),
            ).fetchone()
        if trip_row is None:
            return None

        # Dates and money are stored as text, so they are converted back to
        # date/Decimal objects. Old trips can have NULL values (Python None).
        # Activities are loaded separately and attached to the Trip object.
        return Trip(
            tripId=trip_id,
            name=trip_row["name"],
            destination=trip_row["destination"],
            startDate=date.fromisoformat(trip_row["start_date"]) if trip_row["start_date"] else None,
            endDate=date.fromisoformat(trip_row["end_date"]) if trip_row["end_date"] else None,
            estimatedCost=Decimal(trip_row["estimated_cost"]) if trip_row["estimated_cost"] is not None else None,
            currency=trip_row["currency"],
            activities=self.get_activities(trip_id),
        )

    def get_user(self, user_id: int) -> User | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT user_id, username, name FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return User(userId=row["user_id"], username=row["username"] or "", name=row["name"])

    def find_or_create_user(self, username: str) -> User:
        with self._connection() as connection:
            # If the username already exists (ignoring case), keep that user;
            # otherwise insert one. SELECT finds the user in either case.
            connection.execute(
                """INSERT INTO users (username, name) VALUES (?, ?)
                   ON CONFLICT(username COLLATE NOCASE) DO NOTHING""",
                (username, username),
            )
            row = connection.execute(
                "SELECT user_id, username, name FROM users WHERE username = ? COLLATE NOCASE",
                (username,),
            ).fetchone()
            if row is None:
                raise RuntimeError("Could not create or find the user.")
        return User(userId=row["user_id"], username=row["username"], name=row["name"])

    def get_member_for_user(self, trip_id: int, user_id: int) -> TripMember | None:
        with self._connection() as connection:
            # JOIN combines the membership's role/status with its user.
            # "tm" and "u" are short names (aliases) for the two tables.
            row = connection.execute(
                """SELECT tm.membership_id, tm.role, tm.status, u.user_id, u.name, u.username
                   FROM trip_members AS tm JOIN users AS u ON u.user_id = tm.user_id
                   WHERE tm.trip_id = ? AND tm.user_id = ? AND tm.status = 'active'""",
                (trip_id, user_id),
            ).fetchone()
        return self._trip_member_from_row(row) if row is not None else None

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

    def get_user_trips(self, user_id: int) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT t.trip_id, t.name, t.destination, t.start_date, t.end_date
                   FROM trip_members AS tm
                   JOIN trips AS t ON t.trip_id = tm.trip_id
                   WHERE tm.user_id = ? AND tm.status = 'active'
                   ORDER BY t.trip_id""",
                (user_id,),
            ).fetchall()
        # This list comprehension turns each SQLite Row into a dictionary for
        # the My Trips template. The query selects only active memberships.
        return [dict(row) for row in rows]

    def create_trip(self, trip: Trip, organizer: User) -> int:
        if trip.startDate is None or trip.endDate is None or trip.estimatedCost is None:
            raise ValueError("A trip must have dates and an estimated cost.")
        # Save the trip, organizer membership, and invitation together.
        # If one write fails, the connection rolls these writes back.
        with self._connection() as connection:
            cursor = connection.execute(
                """INSERT INTO trips (name, destination, start_date, end_date, estimated_cost, currency)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (trip.name, trip.destination, trip.startDate.isoformat(), trip.endDate.isoformat(),
                 str(trip.estimatedCost), trip.currency),
            )
            # SQLite gives the trip an ID, which links the new membership
            # and invitation to this trip.
            trip_id = cursor.lastrowid
            if trip_id is None:
                raise RuntimeError("The new trip did not receive an ID.")
            connection.execute(
                """INSERT INTO trip_members (trip_id, user_id, role, status)
                   VALUES (?, ?, 'organizer', 'active')""",
                (trip_id, organizer.userId),
            )
            connection.execute(
                "INSERT INTO trip_invitations (trip_id, code) VALUES (?, ?)",
                (trip_id, secrets.token_urlsafe(18)),
            )
        trip.tripId = trip_id
        return trip_id

    def get_trip_by_invitation(self, code: str) -> Trip | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT trip_id FROM trip_invitations WHERE code = ?", (code,)
            ).fetchone()
        return self.get_trip(row["trip_id"]) if row is not None else None

    def get_invitation_code(self, trip_id: int) -> str | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT code FROM trip_invitations WHERE trip_id = ?", (trip_id,)
            ).fetchone()
        return row["code"] if row is not None else None

    def add_trip_member(self, trip_id: int, member: TripMember) -> bool:
        if member.user is None:
            raise ValueError("A trip member must have a user.")
        with self._connection() as connection:
            # UNIQUE(trip_id, user_id) catches an existing membership.
            # DO NOTHING keeps it unchanged instead of adding a duplicate.
            cursor = connection.execute(
                """INSERT INTO trip_members (trip_id, user_id, role, status)
                   VALUES (?, ?, ?, ?) ON CONFLICT(trip_id, user_id) DO NOTHING""",
                (trip_id, member.user.userId, member.role, member.status),
            )
            if cursor.rowcount == 0:
                return False
            if cursor.lastrowid is None:
                raise RuntimeError("The new trip member did not receive an ID.")
            member.membershipId = cursor.lastrowid
        return True

    def get_trip_members(self, trip_id: int) -> list[TripMember]:
        """Retrieve all active members of a trip."""

        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT tm.membership_id, tm.role, tm.status, u.user_id, u.name, u.username
                FROM trip_members AS tm
                JOIN users AS u ON u.user_id = tm.user_id
                WHERE tm.trip_id = ? AND tm.status = 'active'
                ORDER BY tm.membership_id
                """,
                (trip_id,),
            ).fetchall()
        return [self._trip_member_from_row(row) for row in rows]

    

    def get_trip_member(self, trip_id: int, membership_id: int) -> TripMember | None:
        """Retrieve a specific member of a trip by membership ID."""

        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT tm.membership_id, tm.role, tm.status, u.user_id, u.name, u.username
                FROM trip_members AS tm
                JOIN users AS u ON u.user_id = tm.user_id
                WHERE tm.trip_id = ? AND tm.membership_id = ?
                """,
                (trip_id, membership_id),
            ).fetchone()
        return self._trip_member_from_row(row) if row is not None else None



    def get_activities(self, trip_id: int) -> list[Activity]:
        """Retrieve all non-cancelled activities for a trip."""

        with self._connection() as connection:
            # <> means "not equal". Results are ordered by start time, then ID if tied.
            rows = connection.execute(
                """
                SELECT activity_id, name, location, start_time, end_time,
                       estimated_cost, status
                FROM activities
                WHERE trip_id = ? AND status <> 'cancelled'
                ORDER BY start_time, activity_id
                """,
                (trip_id,),
            ).fetchall()

            activities = []
            for row in rows:
                # The join table connects the activity to memberships. Joining
                # users also provides each participant's details.
                participant_rows = connection.execute(
                    """
                    SELECT tm.membership_id, tm.role, tm.status, u.user_id, u.name, u.username
                    FROM activity_participants AS ap
                    JOIN trip_members AS tm ON tm.membership_id = ap.membership_id
                    JOIN users AS u ON u.user_id = tm.user_id
                    WHERE ap.activity_id = ?
                    ORDER BY tm.membership_id
                    """,
                    (row["activity_id"],),
                ).fetchall()
                participants = [
                    self._trip_member_from_row(member_row)
                    for member_row in participant_rows
                ]
                # Rebuild an Activity from the row, converting the stored
                # date/time strings and cost back to Python objects.
                activities.append(
                    Activity(
                        activityId=row["activity_id"],
                        name=row["name"],
                        location=row["location"],
                        startTime=datetime.fromisoformat(row["start_time"]),
                        endTime=datetime.fromisoformat(row["end_time"]),
                        estimatedCost=Decimal(row["estimated_cost"]),
                        status=row["status"],
                        participants=participants,
                    )
                )
        return activities

    def save_activity(self, trip_id: int, activity: Activity) -> int:
        """Save a new activity for a trip."""

        # Both save methods use _persist_activity. This one doesn't pass coordinates;
        # save_activity_with_location passes them.
        return self._persist_activity(trip_id, activity)
    

    def save_activity_with_location(
        self,
        trip_id: int,
        activity: Activity,
        latitude: float,
        longitude: float,
    ) -> int:
        """Save a new activity for a trip with location coordinates."""

        return self._persist_activity(trip_id, activity, latitude, longitude)

    def _persist_activity(
        self,
        trip_id: int,
        activity: Activity,
        latitude: float | None = None,
        longitude: float | None = None,
    ) -> int:

        
        if activity.startTime is None or activity.endTime is None:
            raise ValueError("An activity must have a start and end time.")

        # Each "is None" gives True or False. They are different only when one
        # coordinate is missing, which would leave an incomplete location.
        if (latitude is None) != (longitude is None):
            raise ValueError("Both location coordinates must be provided.")

        # Save the activity first to get its ID, then use that ID for the
        # participant links and optional coordinates in the same transaction.
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO activities
                    (trip_id, name, location, start_time, end_time,
                     estimated_cost, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trip_id,
                    activity.name,
                    activity.location,
                    activity.startTime.isoformat(),
                    activity.endTime.isoformat(),
                    str(activity.estimatedCost),
                    activity.status,
                ),
            )
            activity.activityId = cursor.lastrowid
            # This list comprehension makes an (activity ID, membership ID)
            # pair for each participant. executemany inserts all the links.
            connection.executemany(
                """
                INSERT INTO activity_participants (activity_id, membership_id)
                VALUES (?, ?)
                """,
                [
                    (activity.activityId, member.membershipId)
                    for member in activity.participants
                ],
            )
            if latitude is not None and longitude is not None:
                connection.execute(
                    """
                    INSERT INTO activity_locations
                        (activity_id, latitude, longitude)
                    VALUES (?, ?, ?)
                    """,
                    (activity.activityId, latitude, longitude),
                )
        return activity.activityId

    def get_activity_locations(self, trip_id: int) -> list[dict[str, str | float]]:

        """Retrieve all activity locations for a trip."""
        # This JOIN returns only activities that have coordinates. The return
        # type is a list of dictionaries with string keys and string/float values.
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT a.name, a.location, al.latitude, al.longitude
                FROM activities AS a
                JOIN activity_locations AS al
                    ON al.activity_id = a.activity_id
                WHERE a.trip_id = ? AND a.status <> 'cancelled'
                ORDER BY a.start_time, a.activity_id
                """,
                (trip_id,),
            ).fetchall()
        return [
            {
                "name": row["name"],
                "location": row["location"],
                "latitude": row["latitude"],
                "longitude": row["longitude"],
            }
            for row in rows
        ]

    def update_activity_status(
        self,
        trip_id: int,
        activity_id: int,
        status: str,
    ) -> bool:
        """
        Update the status of an activity for a trip. for example, to 'cancelled' or 'completed'
        return True if the update was successful, False otherwise.
        """
        with self._connection() as connection:
            cursor = connection.execute(
                """
                UPDATE activities
                SET status = ?
                WHERE trip_id = ? AND activity_id = ?
                """,
                (status, trip_id, activity_id),
            )
        # rowcount shows how many rows matched; this comparison gives a bool.
        return cursor.rowcount == 1

    # A static method has no self: it only needs the supplied database row.
    # This conversion is reused for memberships and activity participants.
    @staticmethod
    def _trip_member_from_row(row: sqlite3.Row) -> TripMember:
        """Convert a database row into a TripMember object."""
        user = User(
            userId=row["user_id"],
            username=row["username"] or "",
            name=row["name"],
        )
        return TripMember(
            membershipId=row["membership_id"],
            role=row["role"],
            status=row["status"],
            user=user,
        )
