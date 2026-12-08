# Defines the Trip and Activity objects used to organize an itinerary.
# Controllers create and update these objects, while repositories load and
# save them; for example, scheduling a museum visit checks that its time does
# not overlap another non-cancelled activity.
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from models.TripMembership import TripMember
    from models.User import User


class Activity:
    def __init__(
        self,
        activityId: int | None = None,
        name: str = "",
        location: str = "",
        startTime: datetime | None = None,
        endTime: datetime | None = None,
        estimatedCost: Decimal = Decimal("0.00"),
        status: str = "scheduled",
        participants: list[TripMember] | None = None,
        description: str = "",
    ) -> None:
        self.activityId = activityId
        self.name = name
        self.location = location
        self.startTime = startTime
        self.endTime = endTime
        self.estimatedCost = Decimal(estimatedCost)
        self.status = status
        self.participants = participants if participants is not None else []
        self.description = description

    def saveActivity(
        self,
        name: str,
        location: str,
        startTime: datetime,
        endTime: datetime,
        estimatedCost: Decimal,
    ) -> None:
        self.name = name
        self.location = location
        self.startTime = startTime
        self.endTime = endTime
        self.estimatedCost = Decimal(estimatedCost)
        if not self.status:
            self.status = "scheduled"

    def cancel(self) -> None:
        self.status = "cancelled"


class Trip:
    def __init__(
        self,
        tripId: int,
        name: str | None = None,
        destination: str | None = None,
        startDate: date | None = None,
        endDate: date | None = None,
        estimatedCost: Decimal | None = None,
        currency: str | None = None,
        activities: list[Activity] | None = None,
    ) -> None:
        self.tripId = tripId
        self.name = name
        self.destination = destination
        self.startDate = startDate
        self.endDate = endDate
        self.estimatedCost = Decimal(estimatedCost) if estimatedCost is not None else None
        self.currency = currency
        self.activities = activities if activities is not None else []

    def inviteParticipant(self, user: User) -> TripMember:
        from models.TripMembership import TripMember

        return TripMember(membershipId=0, role="participant", status="active", user=user)

    def scheduleActivity(
        self,
        name: str,
        location: str,
        startTime: datetime,
        endTime: datetime,
        estimatedCost: Decimal,
    ) -> Activity:
        if endTime <= startTime:
            raise ValueError("The activity end time must be after its start time.")
        if self.hasTimeConflict(startTime, endTime):
            raise ValueError("This activity overlaps an existing activity.")

        activity = Activity(
            name=name,
            location=location,
            startTime=startTime,
            endTime=endTime,
            estimatedCost=estimatedCost,
        )
        self.activities.append(activity)
        return activity

    def hasTimeConflict(self, startTime: datetime, endTime: datetime) -> bool:
        return any(
            activity.status.casefold() != "cancelled"
            and activity.startTime is not None
            and activity.endTime is not None
            and startTime < activity.endTime
            and endTime > activity.startTime
            for activity in self.activities
        )
