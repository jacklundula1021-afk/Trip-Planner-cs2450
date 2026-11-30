# Trip Planner

A mobile-first Flask application for planning activities in a shared trip itinerary. The current implementation focuses on adding, viewing, and cancelling activities, including named map locations and schedule-conflict checks.

## Requirements

- Python 3.10 or later
- Internet access for Bootstrap, Bootstrap Icons, Leaflet map tiles, and OpenStreetMap location search

The Python dependencies are listed in `requirement.txt`. SQLite, HTTP requests to the geocoder, and the other standard-library features used by the app do not require additional packages.

## Setup

From the project root, create and activate a virtual environment, then install the dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirement.txt
```

If PowerShell prevents script activation, run the commands using the virtual environment directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirement.txt
```

## Run the application

```powershell
python -m flask --app app run --debug
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). The root page redirects to the sample trip's Activities screen. You can also open:

- Activities: `http://127.0.0.1:5000/trips/1/activities`
- Add Activity: `http://127.0.0.1:5000/trips/1/activities/add`

The app creates its SQLite database at `instance/trip_planner.sqlite3` by default. To use a different database file, set `TRIP_PLANNER_DATABASE` before starting Flask:

```powershell
$env:TRIP_PLANNER_DATABASE = "C:\path\to\trip_planner.sqlite3"
python -m flask --app app run --debug
```

## Current features

- Create an activity with a name, location, start and end times, estimated cost, and selected trip members.
- Leave the end date blank to use the start date, or choose a different date for a multi-day activity.
- Reject overlapping activities before saving.
- Search for a place or click the map to identify a named location. Select a search result to pin it.
- View saved activity locations as markers on the trip map.
- View activity participants, estimated costs, and same-day or multi-day time ranges.
- Cancel an activity as the trip organizer. Cancelled activities are hidden from the itinerary and do not count as schedule conflicts.

Activity descriptions are currently preview-only and are not persisted. Authentication is not implemented; the app uses a temporary server-side demo user for organizer permission checks. The sample trip is trip `1`, with membership `101` as organizer and memberships `102` and `103` as participants.

The demo user is the organizer by default. To preview the participant experience, set the membership ID before starting the app:

```powershell
$env:TRIP_PLANNER_TEST_USER_MEMBERSHIP_ID = "102"
python -m flask --app app run --debug
```

Restart the app without that environment variable to return to the default organizer.

The Wallet screen is a UI preview with sample budget figures; it is not connected to financial data yet. Expenses and Finance are still visual placeholders.

## Location search and external services

Place search and reverse geocoding are performed by the Flask server through the public OpenStreetMap Nominatim service. Search queries or selected map coordinates are sent to that service when the user searches or clicks the map. The map uses OpenStreetMap tiles through Leaflet. These services and the UI CDNs require an internet connection.

Coordinates are stored in the repository's `activity_locations` table, separate from the UML `Activity` attributes. Existing activities saved before coordinate support do not have map pins until their locations are selected again.

## Project structure

```text
app.py                              Flask application factory and startup
controllers/activity_controller.py Activity routes and HTTP validation
models/TripPlanning.py              Trip and Activity domain classes
models/TripMembership.py            Trip member and permission behavior
models/data/ActivityRepository.py   SQLite schema and persistence
services/geocoding.py               Nominatim search and reverse geocoding
views/templates/                    Jinja templates
views/static/                       CSS and browser-side map/form behavior
tests/test_activity_feature.py      Activity feature tests
```

## Run tests

```powershell
python -m unittest discover -s tests -v
```
