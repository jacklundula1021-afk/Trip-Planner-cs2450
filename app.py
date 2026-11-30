from flask import Flask, redirect, render_template, url_for


app = Flask(
    __name__,
    template_folder="views/templates",
    static_folder="views/static",
)

DEMO_ACTIVITIES = [
    {
        "name": "Visit Golden Gate Bridge",
        "location": "Golden Gate Bridge",
        "startTime": "Nov 24, 7:00 PM",
        "estimatedCost": "25.00",
        "participantCount": 3,
    }
]

DEMO_LOCATIONS = [
    {
        "name": "Golden Gate Bridge",
        "location": "Golden Gate Bridge",
        "latitude": 37.8199,
        "longitude": -122.4783,
    }
]

DEMO_MEMBERS = [
    {"membershipId": 101, "displayName": "Alex Morgan"},
    {"membershipId": 102, "displayName": "Jamie Chen"},
    {"membershipId": 103, "displayName": "Taylor Rivera"},
]


@app.route("/")
def home():
    return redirect(url_for("activities", trip_id=1))


@app.route("/trips/<int:trip_id>/activities")
def activities(trip_id):
    return render_template(
        "activities.html",
        trip_id=trip_id,
        show_nav=True,
        active_tab="activities",
        activities=DEMO_ACTIVITIES,
        map_locations=DEMO_LOCATIONS,
    )


@app.route("/trips/<int:trip_id>/activities/add")
def add_activity(trip_id):
    return render_template(
        "form_template.html",
        trip_id=trip_id,
        show_nav=True,
        active_tab="activities",
        form_action=url_for("add_activity", trip_id=trip_id),
        trip_members=DEMO_MEMBERS,
        map_locations=DEMO_LOCATIONS,
    )


if __name__ == "__main__":
    app.run(debug=True)
