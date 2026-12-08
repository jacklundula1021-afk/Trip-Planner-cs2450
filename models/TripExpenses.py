# Defines an expense and its equal-share calculation for the expense feature.
# The expense controller attaches a validated receipt to an Expense, then the
# expense repository saves it; for example, a member can attach a photo when
# recording a shared meal.
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from models.TripMembership import TripMember


def rounded_share(amount: Decimal, count: int) -> Decimal:
    if count <= 0:
        raise ValueError("Select at least one trip member.")
    return (amount / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Expense:
    def __init__(self, description: str = "", expenseId: int | None = None) -> None:
        self.expenseId = expenseId
        self.description = description
        self.amount = Decimal("0.00")
        self.paidAt = datetime.now(timezone.utc)
        self.payer: TripMember | None = None
        self.beneficiaries: list[TripMember] = []
        self.receipt: tuple[bytes, str] | None = None

    def recordExpense(
        self, amount: Decimal, payer: TripMember, beneficiaries: list[TripMember]
    ) -> None:
        if not amount.is_finite() or amount <= 0 or amount != amount.quantize(Decimal("0.01")):
            raise ValueError("Enter an amount greater than zero with at most two decimal places.")
        if not beneficiaries or len({member.membershipId for member in beneficiaries}) != len(beneficiaries):
            raise ValueError("Select at least one distinct trip member.")
        self.amount = amount
        self.payer = payer
        self.beneficiaries = list(beneficiaries)

    def splitEqually(self) -> Decimal:
        return rounded_share(self.amount, len(self.beneficiaries))

    def attachReceipt(self, image: tuple[bytes, str]) -> None:
        self.receipt = image