# Handles the expense page, receipt uploads, and receipt requests. It validates
# a submitted photo using wallet_validation and passes the expense to
# ExpenseRepository; for example, a trip member can save a meal receipt and
# other trip members can open it from the expense list.
from decimal import Decimal

from flask import Blueprint, Response, abort, current_app, g, redirect, render_template, request, url_for

from models.TripExpenses import Expense, rounded_share
from services.wallet_validation import parse_image, parse_money


expense_controller = Blueprint("expense", __name__)
MAX_REQUEST_BYTES = 6 * 1024 * 1024


def _render_page(trip_id: int, values: dict, selected: list[str], error: str | None = None, status: int = 200):
    expenses = current_app.extensions["expense_repository"].get_expenses(trip_id)
    for expense in expenses:
        count = len(expense["beneficiaries"])
        expense["amount"] = Decimal(expense["amount_cents"]) / 100
        expense["share"] = rounded_share(expense["amount"], count)
        expense["rounded"] = expense["amount_cents"] % count != 0
    return render_template(
        "expenses.html",
        trip_id=trip_id,
        show_nav=True,
        active_tab="expenses",
        members=current_app.extensions["trip_repository"].get_trip_members(trip_id),
        activities=current_app.extensions["activity_repository"].get_activities(trip_id),
        expenses=expenses,
        values=values,
        selected=selected,
        error=error,
    ), status


@expense_controller.route("/trips/<int:trip_id>/expenses", methods=["GET", "POST"])
def expenses(trip_id: int):
    trip_repository = current_app.extensions["trip_repository"]
    if request.method == "GET":
        return _render_page(trip_id, {}, [])
    if request.content_length is not None and request.content_length > MAX_REQUEST_BYTES:
        return _render_page(trip_id, {}, [], "The receipt upload exceeds the size limit.", 413)

    values = {name: request.form.get(name, "").strip() for name in ("description", "amount", "activity_id")}
    selected = request.form.getlist("beneficiaries")
    try:
        if not values["description"] or len(values["description"]) > 120:
            raise ValueError("Enter a description up to 120 characters.")
        amount_cents = parse_money(values["amount"])
        if amount_cents is None or amount_cents <= 0:
            raise ValueError("Enter an amount greater than zero.")
        try:
            member_ids = [int(value) for value in selected]
            activity_id = int(values["activity_id"]) if values["activity_id"] else None
        except ValueError as error:
            raise ValueError("Select valid trip members and an available activity.") from error
        if not member_ids or len(member_ids) != len(set(member_ids)):
            raise ValueError("Select at least one trip member, without duplicates.")
        members = {member.membershipId: member for member in trip_repository.get_trip_members(trip_id)}
        if any(member_id not in members for member_id in member_ids):
            raise ValueError("Select only active members of this trip.")
        payer = trip_repository.get_member_for_user(trip_id, g.user.userId)
        if payer is None:
            abort(403)
        expense = Expense(description=values["description"])
        expense.recordExpense(Decimal(amount_cents) / 100, payer, [members[member_id] for member_id in member_ids])
        receipt = request.files.get("receipt")
        if receipt and receipt.filename:
            expense.attachReceipt(parse_image(receipt))
        current_app.extensions["expense_repository"].save_expense(trip_id, expense, activity_id)
    except ValueError as error:
        return _render_page(trip_id, values, selected, str(error), 400)
    return redirect(url_for("expense.expenses", trip_id=trip_id))


@expense_controller.route("/trips/<int:trip_id>/expenses/<int:expense_id>/receipt")
def receipt(trip_id: int, expense_id: int):
    image = current_app.extensions["expense_repository"].get_expense_receipt(trip_id, expense_id)
    if image is None:
        abort(404)
    response = Response(image[0], mimetype=image[1])
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response
