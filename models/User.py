from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from models.TripPlanning import Trip


class User:
    def __init__(
        self,
        userId: int,
        username: str = "",
        name: str = "",
    ) -> None:
        self.userId = userId
        self.username = username
        self.name = name

    def createTrip(
        self,
        name: str,
        destination: str,
        startDate: date,
        endDate: date,
        estimatedCost: Decimal,
    ) -> Trip:
        from models.TripPlanning import Trip

        return Trip(
            tripId=0,
            name=name,
            destination=destination,
            startDate=startDate,
            endDate=endDate,
            estimatedCost=estimatedCost,
            currency="USD",
        )
