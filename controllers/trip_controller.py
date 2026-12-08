# Handles demo sign-in, trip creation, invitations, and the trip list.
# It renders the trip templates and uses the user and trip repositories to
# persist changes; for example, someone can enter an invitation code to join
# a trip and open their wallet.
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, g, redirect, render_template, request, session, url_for


trip_controller = Blueprint("trip", __name__)

LOGIN_FIELDS = [
    {"name": "username", "label": "Username", "type": "text", "maxlength": 32},
]
TRIP_FIELDS = [
    {"name": "name", "label": "Trip name", "type": "text", "maxlength": 200},
    {"name": "destination", "label": "Destination", "type": "text", "maxlength": 200},
    {"name": "start_date", "label": "Start date", "type": "date"},
    {"name": "end_date", "label": "End date", "type": "date"},
    {"name": "estimatedCost", "label": "Estimated budget (USD)", "type": "number"},
]
JOIN_FIELDS = [
    {"name": "code", "label": "Invitation code", "type": "text", "maxlength": 128},
]


def _form(title, fields, action, values=None, error=None, status=200, help_text=None):
    return render_template(
        "trip_form.html",
        title=title,
        fields=fields,
        action=action,
        values=values or {},
        error=error,
        help_text=help_text,
    ), status


@trip_controller.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return _form(
            "Demo sign in", LOGIN_FIELDS, url_for("trip.login"),
            help_text="Demo only: anyone can sign in as any username; no password is required.",
        )
    username = request.form.get("username", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", username):
        return _form(
            "Demo sign in", LOGIN_FIELDS, url_for("trip.login"),
            {"username": username}, "Use 1-32 letters, numbers, or underscores.", 400,
            "No password is required. Anyone can sign in as any username.",
        )
    repository = current_app.extensions["user_repository"]
    user = repository.find_or_create_user(username)
    session.clear()
    session["user_id"] = user.userId
    return redirect(url_for("trip.trips"))


@trip_controller.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("trip.login"))


@trip_controller.route("/trips")
def trips():
    repository = current_app.extensions["trip_repository"]
    return render_template(
        "my_trips.html",
        trips=repository.get_user_trips(g.user.userId),
        user=g.user,
    )


@trip_controller.route("/trips/create", methods=["GET", "POST"])
def create_trip():
    if request.method == "GET":
        return _form("Create trip", TRIP_FIELDS, url_for("trip.create_trip"))
    values = {field["name"]: request.form.get(field["name"], "").strip() for field in TRIP_FIELDS}
    if not values["name"] or not values["destination"] or any(
        len(values[name]) > 200 for name in ("name", "destination")
    ):
        return _form("Create trip", TRIP_FIELDS, url_for("trip.create_trip"), values,
                     "Enter a trip name and destination, up to 200 characters each.", 400)
    try:
        start = date.fromisoformat(values["start_date"])
        end = date.fromisoformat(values["end_date"])
        cost = Decimal(values["estimatedCost"])
    except (ValueError, InvalidOperation):
        return _form("Create trip", TRIP_FIELDS, url_for("trip.create_trip"), values,
                     "Enter valid dates and an estimated budget.", 400)
    if end < start or not cost.is_finite() or cost < 0:
        return _form("Create trip", TRIP_FIELDS, url_for("trip.create_trip"), values,
                     "The end date must not be before the start date, and the budget cannot be negative.", 400)

    trip = g.user.createTrip(values["name"], values["destination"], start, end, cost)
    repository = current_app.extensions["trip_repository"]
    trip_id = repository.create_trip(trip, g.user)
    return redirect(url_for("wallet.wallet", trip_id=trip_id))


@trip_controller.route("/trips/join", methods=["GET", "POST"])
def join_trip():
    if request.method == "GET":
        return _form("Join trip", JOIN_FIELDS, url_for("trip.join_trip"),
                     help_text="Enter the invitation code shared by the organizer.")
    code = request.form.get("code", "").strip()
    values = {"code": code}
    if not code or len(code) > 128:
        return _form("Join trip", JOIN_FIELDS, url_for("trip.join_trip"), values,
                     "Enter a valid invitation code.", 400)
    repository = current_app.extensions["trip_repository"]
    trip = repository.get_trip_by_invitation(code)
    if trip is None:
        return _form("Join trip", JOIN_FIELDS, url_for("trip.join_trip"), values,
                     "Invitation code not found.", 400)
    member = trip.inviteParticipant(g.user)
    if not repository.add_trip_member(trip.tripId, member):
        return _form("Join trip", JOIN_FIELDS, url_for("trip.join_trip"), values,
                     "You are already a member of this trip.", 409)
    return redirect(url_for("wallet.wallet", trip_id=trip.tripId))
