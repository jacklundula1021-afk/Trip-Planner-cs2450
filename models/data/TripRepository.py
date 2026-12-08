# Persists trips, memberships, and invitations and loads trip details.
# Controllers use this repository for access and trip journeys, while it uses
# ActivityRepository to populate each trip's itinerary; for example, joining
# with an invitation creates a membership for the new participant.
import secrets
from datetime import date
from decimal import Decimal

from models.TripMembership import TripMember
from models.TripPlanning import Trip
from models.User import User
from models.data.ActivityRepository import ActivityRepository
from models.data.SQLiteRepository import SQLiteRepository
from models.data.membership_mapping import trip_member_from_row


class TripRepository(SQLiteRepository):
    def __init__(self, database_path: str, activity_repository: ActivityRepository) -> None:
        super().__init__(database_path)
        self.activity_repository = activity_repository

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
            activities=self.activity_repository.get_activities(trip_id),
        )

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
        return trip_member_from_row(row) if row is not None else None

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
        return [trip_member_from_row(row) for row in rows]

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
        return trip_member_from_row(row) if row is not None else None

