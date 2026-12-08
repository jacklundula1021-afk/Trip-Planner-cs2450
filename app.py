# Creates the Flask app and connects its controllers, repositories, database,
# and shared image storage. For example, when a member uploads a ticket, the
# wallet repository uses the upload directory configured here to save it; the
# default directory is uploads next to the SQLite database.
import os

from flask import Flask, abort, g, redirect, request, session, url_for

from controllers.activity_controller import activity_controller
from controllers.expense_controller import expense_controller
from controllers.trip_controller import trip_controller
from controllers.wallet_controller import wallet_controller
from models.data.ActivityRepository import ActivityRepository
from models.data.ExpenseRepository import ExpenseRepository
from models.data.SQLiteRepository import Database
from models.data.TripRepository import TripRepository
from models.data.UserRepository import UserRepository
from models.data.WalletRepository import WalletRepository
from services.image_storage import ImageStorage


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
    database_path = app.config["DATABASE"]
    upload_path = app.config.get("UPLOAD_FOLDER") or os.environ.get(
        "TRIP_PLANNER_UPLOADS",
        os.path.join(os.path.dirname(os.path.abspath(database_path)), "uploads"),
    )
    app.config["UPLOAD_FOLDER"] = upload_path
    image_storage = ImageStorage(upload_path)
    Database(database_path).initialize_schema()
    activity_repository = ActivityRepository(database_path)
    trip_repository = TripRepository(database_path, activity_repository)
    user_repository = UserRepository(database_path)
    app.extensions["activity_repository"] = activity_repository
    app.extensions["trip_repository"] = trip_repository
    app.extensions["user_repository"] = user_repository
    app.extensions["wallet_repository"] = WalletRepository(database_path, image_storage)
    app.extensions["expense_repository"] = ExpenseRepository(database_path, image_storage)
    app.register_blueprint(activity_controller)
    app.register_blueprint(expense_controller)
    app.register_blueprint(trip_controller)
    app.register_blueprint(wallet_controller)

    @app.before_request
    def load_user_and_check_trip_access():
        user_id = session.get("user_id")
        g.user = user_repository.get_user(user_id) if isinstance(user_id, int) else None
        if g.user is None:
            session.clear()
            if request.endpoint not in ("trip.login", "static", None):
                return redirect(url_for("trip.login"))
            return None

        trip_id = (request.view_args or {}).get("trip_id")
        if trip_id is not None:
            if trip_repository.get_trip(trip_id) is None:
                abort(404)
            if trip_repository.get_member_for_user(trip_id, g.user.userId) is None:
                abort(403, description="Join this trip before opening it.")
        return None

    @app.route("/")
    def home():
        return redirect(url_for("trip.trips"))

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
