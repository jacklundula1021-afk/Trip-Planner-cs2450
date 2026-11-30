from datetime import datetime
from decimal import Decimal, InvalidOperation
import math

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from models.data.ActivityRepository import ActivityRepository
from services.geocoding import GeocodingError, reverse_geocode, search_places


activity_controller = Blueprint("activity", __name__)

FORM_VALUE_NAMES = (
    "name",
    "location",
    "location_latitude",
    "location_longitude",
    "start_date",
    "start_time",
    "end_date",
    "end_time",
    "estimatedCost",
    "description",
)


def _repository() -> ActivityRepository:
    return current_app.extensions["activity_repository"]


def _is_trip_organizer(trip_id: int) -> bool:
    test_member = _repository().get_trip_member(
        trip_id,
        current_app.config["TEST_USER_MEMBERSHIP_ID"],
    )
    return (
        test_member is not None
        and test_member.canEditTrip()
        and test_member.role.casefold() == "organizer"
    )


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
            map_locations=_repository().get_activity_locations(trip_id),
        ),
        status_code,
    )


@activity_controller.route("/trips/<int:trip_id>/activities")
def activities(trip_id: int):
    repository = _repository()
    trip = repository.get_trip(trip_id)
    if trip is None:
        abort(404)
    can_modify_trip = _is_trip_organizer(trip_id)

    return render_template(
        "activities.html",
        trip_id=trip_id,
        show_nav=True,
        active_tab="activities",
        activities=trip.activities,
        map_locations=repository.get_activity_locations(trip_id),
        can_add_activities=can_modify_trip,
        can_delete_activities=can_modify_trip,
    )


@activity_controller.route("/trips/<int:trip_id>/locations/search")
def search_trip_locations(trip_id: int):
    if _repository().get_trip(trip_id) is None:
        abort(404)
    query = request.args.get("q", "").strip()
    if not query or len(query) > 200:
        return jsonify(error="Enter a location search up to 200 characters."), 400

    try:
        results = search_places(query)
    except GeocodingError as error:
        return jsonify(error=str(error)), 502
    return jsonify(results=results)


@activity_controller.route("/trips/<int:trip_id>/locations/reverse")
def reverse_trip_location(trip_id: int):
    if _repository().get_trip(trip_id) is None:
        abort(404)
    try:
        latitude = float(request.args.get("lat", ""))
        longitude = float(request.args.get("lon", ""))
    except ValueError:
        return jsonify(error="Select a valid point on the map."), 400

    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return jsonify(error="Select a valid point on the map."), 400

    try:
        result = reverse_geocode(latitude, longitude)
    except GeocodingError as error:
        return jsonify(error=str(error)), 502
    if result is None:
        return jsonify(error="No place name could be found for that map point."), 404
    return jsonify(result=result)


@activity_controller.route(
    "/trips/<int:trip_id>/activities/add",
    methods=["GET", "POST"],
)
def add_activity(trip_id: int):
    repository = _repository()
    trip = repository.get_trip(trip_id)
    if trip is None:
        abort(404)

    if not _is_trip_organizer(trip_id):
        abort(403, description="Only the trip organizer can modify this trip.")

    trip_members = repository.get_trip_members(trip_id)
    if request.method == "GET":
        return _render_activity_form(trip_id, trip_members)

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
        latitude = float(form_values["location_latitude"])
        longitude = float(form_values["location_longitude"])
        start_time = datetime.fromisoformat(
            f"{form_values['start_date']}T{form_values['start_time']}"
        )
        end_date = form_values["end_date"] or form_values["start_date"]
        end_time = datetime.fromisoformat(
            f"{end_date}T{form_values['end_time']}"
        )
        estimated_cost = Decimal(form_values["estimatedCost"])
        participant_ids = [int(value) for value in selected_member_ids]
    except (ValueError, InvalidOperation):
        return _render_activity_form(
            trip_id,
            trip_members,
            form_values,
            selected_member_ids,
            "Choose a named location, then enter valid dates, times, cost, and trip members.",
            400,
        )

    if (
        not estimated_cost.is_finite()
        or estimated_cost < 0
        or start_time >= end_time
        or not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return _render_activity_form(
            trip_id,
            trip_members,
            form_values,
            selected_member_ids,
            "Check the cost, activity time range, and selected location.",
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
    if any(member_id not in members_by_id for member_id in participant_ids):
        return _render_activity_form(
            trip_id,
            trip_members,
            form_values,
            selected_member_ids,
            "Select only active members of this trip.",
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

    repository.save_activity_with_location(
        trip_id,
        activity,
        latitude,
        longitude,
    )
    return redirect(url_for("activity.activities", trip_id=trip_id))


@activity_controller.route(
    "/trips/<int:trip_id>/activities/<int:activity_id>/delete",
    methods=["POST"],
)
def delete_activity(trip_id: int, activity_id: int):
    repository = _repository()
    trip = repository.get_trip(trip_id)
    if trip is None:
        abort(404)
    if not _is_trip_organizer(trip_id):
        abort(403, description="Only the trip organizer can delete activities.")

    activity = next(
        (item for item in trip.activities if item.activityId == activity_id),
        None,
    )
    if activity is None:
        abort(404)

    activity.cancel()
    if not repository.update_activity_status(
        trip_id,
        activity_id,
        activity.status,
    ):
        abort(404)

    return redirect(url_for("activity.activities", trip_id=trip_id))
