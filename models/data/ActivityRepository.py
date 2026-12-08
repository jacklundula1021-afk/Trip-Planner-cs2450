# Persists and retrieves activities, their participants, and map coordinates.
# It uses SQLiteRepository for database connections and membership_mapping to
# rebuild participant objects; for example, the activity controller saves a
# museum visit here so it appears in the itinerary after a restart.
from datetime import datetime
from decimal import Decimal

from models.TripPlanning import Activity
from models.data.SQLiteRepository import SQLiteRepository
from models.data.membership_mapping import trip_member_from_row


class ActivityRepository(SQLiteRepository):
    def get_activities(self, trip_id: int) -> list[Activity]:
        """Retrieve all non-cancelled activities for a trip."""

        with self._connection() as connection:
            # <> means "not equal". Results are ordered by start time, then ID if tied.
            rows = connection.execute(
                """
                SELECT activity_id, name, location, start_time, end_time,
                       estimated_cost, status, description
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
                    trip_member_from_row(member_row)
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
                        description=row["description"],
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
                     estimated_cost, status, description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trip_id,
                    activity.name,
                    activity.location,
                    activity.startTime.isoformat(),
                    activity.endTime.isoformat(),
                    str(activity.estimatedCost),
                    activity.status,
                    activity.description,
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
