# Represents a user's membership, role, and participation in a trip.
# Controllers and repositories use TripMember with User and Activity objects;
# for example, it determines whether an active organizer can edit a trip and
# lets an active member join an activity.
from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from models.User import User

if TYPE_CHECKING:
    from models.TripPlanning import Activity


class TripMember:
    def __init__(
        self,
        membershipId: int,
        role: str,
        status: str,
        personalBudget: Decimal = Decimal("0.00"),
        user: User | None = None,
        activities: list[Activity] | None = None,
    ) -> None:
        self.membershipId = membershipId
        self.role = role
        self.status = status
        self.personalBudget = Decimal(personalBudget)
        self.user = user
        self.activities = activities if activities is not None else []

    def joinActivity(self, activity: Activity) -> bool:
        if self.status.casefold() != "active":
            return False
        if self in activity.participants:
            return False

        activity.participants.append(self)
        self.activities.append(activity)
        return True

    def canEditTrip(self) -> bool:
        return self.role.casefold() == "organizer" and self.status.casefold() == "active"
