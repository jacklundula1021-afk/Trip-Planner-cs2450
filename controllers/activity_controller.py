from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    url_for,
)

from models.data.ActivityRepository import ActivityRepository


activity_controller = Blueprint("activity", __name__)

DEMO_LOCATIONS = [
    {
        "name": "Golden Gate Bridge",
        "location": "Golden Gate Bridge",
        "latitude": 37.8199,
        "longitude": -122.4783,
    }
]

FORM_VALUE_NAMES = (
    "name",
    "location",
    "start_date",
    "start_time",
    "end_date",
    "end_time",
    "estimatedCost",
    "expected_participant_count",
    "description",
)


def _repository() -> ActivityRepository:
    return current_app.extensions["activity_repository"]


def _render_activity_form(
    trip_id: int,
    trip_members: list,
    form_values: dict | None = None,
    selected_member_ids: list[str] | None = None,
    error_message: str | None = None,
    status_code: int = 200,
):
    return (
        render_template(
            "form_template.html",
            trip_id=trip_id,
            show_nav=True,
            active_tab="activities",
            form_action=url_for("activity.add_activity", trip_id=trip_id),
            form_values=form_values or {},
            selected_member_ids=selected_member_ids or [],
            error_message=error_message,
            ui_only=False,
            trip_members=trip_members,
            map_locations=DEMO_LOCATIONS,
        ),
        status_code,
    )


@activity_controller.route("/trips/<int:trip_id>/activities")
def activities(trip_id: int):
    trip = _repository().get_trip(trip_id)
    if trip is None:
        abort(404)

    return render_template(
        "activities.html",
        trip_id=trip_id,
        show_nav=True,
        active_tab="activities",
        activities=trip.activities,
        map_locations=DEMO_LOCATIONS,
    )


@activity_controller.route(
    "/trips/<int:trip_id>/activities/add",
    methods=["GET", "POST"],
)
def add_activity(trip_id: int):
    repository = _repository()
    trip = repository.get_trip(trip_id)
    if trip is None:
        abort(404)

    trip_members = repository.get_trip_members(trip_id)
    if request.method == "GET":
        return _render_activity_form(trip_id, trip_members)

    test_member = repository.get_trip_member(
        trip_id,
        current_app.config["TEST_USER_MEMBERSHIP_ID"],
    )
    if (
        test_member is None
        or not test_member.canEditTrip()
        or test_member.role.casefold() != "organizer"
    ):
        abort(403, description="Only the trip organizer can add activities.")

    form_values = {
        name: request.form.get(name, "").strip()
        for name in FORM_VALUE_NAMES
    }
    selected_member_ids = request.form.getlist("participants")

    if not form_values["name"] or not form_values["location"]:
        return _render_activity_form(
            trip_id,
            trip_members,
            form_values,
            selected_member_ids,
            "Enter an activity name and location.",
            400,
        )

    try:
        start_time = datetime.fromisoformat(
            f"{form_values['start_date']}T{form_values['start_time']}"
        )
        end_time = datetime.fromisoformat(
            f"{form_values['end_date']}T{form_values['end_time']}"
        )
        estimated_cost = Decimal(form_values["estimatedCost"])
        expected_participant_count = int(form_values["expected_participant_count"])
        participant_ids = [int(value) for value in selected_member_ids]
    except (ValueError, InvalidOperation):
        return _render_activity_form(
            trip_id,
            trip_members,
            form_values,
            selected_member_ids,
            "Enter valid dates, times, cost, participant count, and trip members.",
            400,
        )

    if (
        not estimated_cost.is_finite()
        or estimated_cost < 0
        or expected_participant_count < 1
        or start_time >= end_time
    ):
        return _render_activity_form(
            trip_id,
            trip_members,
            form_values,
            selected_member_ids,
            "Check the cost, participant count, and activity time range.",
            400,
        )

    if len(participant_ids) != len(set(participant_ids)):
        return _render_activity_form(
            trip_id,
            trip_members,
            form_values,
            selected_member_ids,
            "Each trip member can only be selected once.",
            400,
        )

    members_by_id = {member.membershipId: member for member in trip_members}
    if (
        len(participant_ids) != expected_participant_count
        or any(member_id not in members_by_id for member_id in participant_ids)
    ):
        return _render_activity_form(
            trip_id,
            trip_members,
            form_values,
            selected_member_ids,
            "Select exactly the expected number of active members from this trip.",
            400,
        )

    try:
        activity = trip.scheduleActivity(
            form_values["name"],
            form_values["location"],
            start_time,
            end_time,
            estimated_cost,
        )
    except ValueError as error:
        return _render_activity_form(
            trip_id,
            trip_members,
            form_values,
            selected_member_ids,
            str(error),
            409,
        )

    activity.saveActivity(
        form_values["name"],
        form_values["location"],
        start_time,
        end_time,
        estimated_cost,
    )
    for member_id in participant_ids:
        if not members_by_id[member_id].joinActivity(activity):
            return _render_activity_form(
                trip_id,
                trip_members,
                form_values,
                selected_member_ids,
                "A selected trip member could not be added to the activity.",
                400,
            )

    repository.save_activity(trip_id, activity)
    return redirect(url_for("activity.activities", trip_id=trip_id))
