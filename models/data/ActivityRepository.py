import sqlite3
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Iterator

from models.TripMembership import TripMember
from models.TripPlanning import Activity, Trip
from models.User import User


class ActivityRepository:
    def __init__(self, database_path: str) -> None:
        self.database_path = database_path

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize_schema(self) -> None:
        # Initialize the database schema for trips, users, trip members, activities, activity participants, and activity locations.
        """ 
        trips table(trip_id) , 
        users table(user_id, name), 
        trip_members table(membership_id,trip_id, user_id, role, status), 
        activities table(activity_id, trip_id, name, location, start_time,end_time, estimated_cost, status),
        activity_participants table(activity_id, membership_id),
        activity_locations table(activity_id, latitude, longitude)
        """
        with self._connection() as connection:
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
                """
            )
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


    # ----------------------------------------------------------------
    # Trip-related methods
    #-----------------------------------------------------------------


    def get_trip(self, trip_id: int) -> Trip | None:
        """Retrieve a trip by its ID."""

        with self._connection() as connection:
            trip_row = connection.execute(
                "SELECT trip_id FROM trips WHERE trip_id = ?",
                (trip_id,),
            ).fetchone()
        if trip_row is None:
            return None

        return Trip(tripId=trip_id, activities=self.get_activities(trip_id))

    def get_trip_members(self, trip_id: int) -> list[TripMember]:
        """Retrieve all active members of a trip."""

        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT tm.membership_id, tm.role, tm.status, u.user_id, u.name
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
                SELECT tm.membership_id, tm.role, tm.status, u.user_id, u.name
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
                participant_rows = connection.execute(
                    """
                    SELECT tm.membership_id, tm.role, tm.status, u.user_id, u.name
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

        if (latitude is None) != (longitude is None):
            raise ValueError("Both location coordinates must be provided.")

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
        return cursor.rowcount == 1

    @staticmethod
    def _trip_member_from_row(row: sqlite3.Row) -> TripMember:
        """Convert a database row into a TripMember object."""
        user = User(
            userId=row["user_id"],
            username="",
            name=row["name"],
        )
        return TripMember(
            membershipId=row["membership_id"],
            role=row["role"],
            status=row["status"],
            user=user,
        )
