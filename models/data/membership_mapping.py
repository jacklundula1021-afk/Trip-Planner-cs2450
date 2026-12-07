import sqlite3

from models.TripMembership import TripMember
from models.User import User


def trip_member_from_row(row: sqlite3.Row) -> TripMember:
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
