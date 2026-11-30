import os

from flask import Flask, redirect, url_for

from controllers.activity_controller import activity_controller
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
        TEST_USER_MEMBERSHIP_ID=int(
            os.environ.get("TRIP_PLANNER_TEST_USER_MEMBERSHIP_ID", "101")
        ),
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)
    repository = ActivityRepository(app.config["DATABASE"])
    repository.initialize_schema()
    app.extensions["activity_repository"] = repository
    app.register_blueprint(activity_controller)
    app.register_blueprint(wallet_controller)

    @app.route("/")
    def home():
        return redirect(url_for("activity.activities", trip_id=1))

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
