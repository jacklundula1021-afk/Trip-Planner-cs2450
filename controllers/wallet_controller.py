from flask import Blueprint, abort, current_app, g, render_template


wallet_controller = Blueprint("wallet", __name__)

WALLET_PREVIEW = {
    "flight_cost": "450.00",
    "hotel_cost": "780.00",
    "money_left": "1,170.00",
    "budget": "2,500.00",
    "spent": "1,330.00",
    "spent_percentage": 53,
}


@wallet_controller.route("/trips/<int:trip_id>/wallet")
def wallet(trip_id: int):
    repository = current_app.extensions["activity_repository"]
    if repository.get_trip(trip_id) is None:
        abort(404)

    member = repository.get_member_for_user(trip_id, g.user.userId)
    invitation_code = (
        repository.get_invitation_code(trip_id)
        if member is not None and member.canEditTrip()
        else None
    )
    return render_template(
        "wallet.html",
        trip_id=trip_id,
        show_nav=True,
        active_tab="wallet",
        wallet=WALLET_PREVIEW,
        invitation_code=invitation_code,
        participants=repository.get_trip_members(trip_id),
    )
