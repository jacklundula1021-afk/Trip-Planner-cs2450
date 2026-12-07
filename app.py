import os

from flask import Flask, abort, g, redirect, request, session, url_for

from controllers.activity_controller import activity_controller
from controllers.expense_controller import expense_controller
from controllers.trip_controller import trip_controller
from controllers.wallet_controller import wallet_controller
from models.data.ActivityRepository import ActivityRepository


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder="views/templates",
        static_folder="views/static",
        instance_relative_config=True,
    )
    app.config.from_mapping(
        DATABASE=os.environ.get(
            "TRIP_PLANNER_DATABASE",
            os.path.join(app.instance_path, "trip_planner.sqlite3"),
        ),
        SECRET_KEY=os.environ.get("TRIP_PLANNER_SECRET_KEY") or os.urandom(32),
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)
    repository = ActivityRepository(app.config["DATABASE"])
    repository.initialize_schema()
    app.extensions["activity_repository"] = repository
    app.register_blueprint(activity_controller)
    app.register_blueprint(expense_controller)
    app.register_blueprint(trip_controller)
    app.register_blueprint(wallet_controller)

    @app.before_request
    def load_user_and_check_trip_access():
        user_id = session.get("user_id")
        g.user = repository.get_user(user_id) if isinstance(user_id, int) else None
        if g.user is None:
            session.clear()
            if request.endpoint not in ("trip.login", "static", None):
                return redirect(url_for("trip.login"))
            return None

        trip_id = (request.view_args or {}).get("trip_id")
        if trip_id is not None:
            if repository.get_trip(trip_id) is None:
                abort(404)
            if repository.get_member_for_user(trip_id, g.user.userId) is None:
                abort(403, description="Join this trip before opening it.")
        return None

    @app.route("/")
    def home():
        return redirect(url_for("trip.trips"))

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
