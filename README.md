# Trip Planner

A mobile-first Flask application for planning activities in a shared trip itinerary. Users can sign in to a demo account, create or join trips, and plan activities.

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

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Sign in with a username to see My Trips. Usernames contain 1-32 letters, numbers, or underscores; signing in with a new username creates a demo user. Usernames are case-insensitive.

**Demo only:** there are no passwords, so anyone can sign in as any username. Do not use this as real authentication or expose it to untrusted users. The seeded usernames `alex`, `jamie`, and `taylor` belong to sample trip 1; Alex is its organizer. Open the profile icon and select Sign out to switch users.

On My Trips, choose **Create Trip**, enter the trip details and a USD budget, and submit. The creator becomes the organizer. My Trips displays each trip as a card with its name, location, and dates; select the card to open its Wallet. The Wallet shows the trip's active participants and gives the organizer a reusable invitation code. Share it with another demo user, who can sign in and enter it under **Join Trip**. Participants can view the trip and its activities but cannot add or cancel activities. Trip pages require the signed-in user to be a member.

The app uses a random session signing key by default, so restarting the server signs users out. To keep demo sessions across restarts, set `TRIP_PLANNER_SECRET_KEY` to a private, random value in your environment before starting the server; do not commit it to source control.

The app creates its SQLite database at `instance/trip_planner.sqlite3` by default. To use a different database file, set `TRIP_PLANNER_DATABASE` before starting Flask:

```powershell
$env:TRIP_PLANNER_DATABASE = "C:\path\to\trip_planner.sqlite3"
python -m flask --app app run --debug
```

Existing databases are upgraded on startup with trip details, usernames, invitations, activity descriptions, wallet storage, and expenses while retaining their existing trips and activities. Existing sample members receive the demo usernames above. The previous `TRIP_PLANNER_TEST_USER_MEMBERSHIP_ID` setting is replaced by username sign-in.

Images are stored in an `uploads` directory next to the SQLite database (by default `instance/uploads`); the database stores their filenames. Set `TRIP_PLANNER_UPLOADS` to use another directory. Keep uploads private, use a separate directory for each database, and back up the database and uploads together. Stop older app instances before upgrading. Existing databases with embedded images must have those images backed up or removed before upgrading; the app stops rather than silently discarding them. Older databases may retain empty legacy image columns.

## Current features

- Create an activity with a name, location, start and end times, estimated cost, optional description, and selected trip members.
- Leave the end date blank to use the start date, or choose a different date for a multi-day activity.
- Reject overlapping activities before saving.
- Search for a place or click the map to identify a named location. Select a search result to pin it.
- View saved activity locations as markers on the trip map.
- View activity participants, estimated costs, and same-day or multi-day time ranges.
- Cancel an activity as the trip organizer. Cancelled activities are hidden from the itinerary and do not count as schedule conflicts.

Saved descriptions appear on the itinerary. Existing activities have an empty description after the database upgrade.

Each trip member can manage a personal wallet with a budget, tickets, accommodation, and links. Entering a ticket or accommodation price counts it against that member's wallet budget. Wallet details are stored in SQLite and photos in the upload directory; both can be edited or removed later. PNG, JPEG, GIF, and WebP photos are limited to 5 MB each and 20 MB per save. Wallet totals do not yet include activities or shared expenses.

On Expenses, any trip member can record an amount they paid, choose who shares it, optionally link a trip activity, and upload a receipt photo (PNG, JPEG, GIF, or WebP, up to 5 MB). Expenses and receipts are visible to active trip members, and are preserved when a linked activity is cancelled. The payer shares the expense only when selected. The displayed per-person share is rounded to two decimal places; if it does not divide evenly, members decide how to handle the difference. No cents are assigned or settlements recorded. Finance remains a placeholder.

## Location search and external services

Place search and reverse geocoding are performed by the Flask server through the public OpenStreetMap Nominatim service. Search queries or selected map coordinates are sent to that service when the user searches or clicks the map. The map uses OpenStreetMap tiles through Leaflet. These services and the UI CDNs require an internet connection.

Coordinates are stored in the repository's `activity_locations` table, separate from the UML `Activity` attributes. Existing activities saved before coordinate support do not have map pins until their locations are selected again.

## Project structure

```text
app.py                              Flask application factory and startup
controllers/activity_controller.py Activity routes and HTTP validation
controllers/expense_controller.py  Shared expense routes and HTTP validation
controllers/trip_controller.py     Demo sign-in, trip creation, and invitation joining
controllers/wallet_controller.py   Personal wallet routes and validation
models/TripPlanning.py              Trip and Activity domain classes
models/TripMembership.py            Trip member and permission behavior
models/TripExpenses.py              Expense domain behavior
models/data/SQLiteRepository.py     Shared SQLite connections and schema initialization
models/data/ActivityRepository.py   Activity persistence
models/data/TripRepository.py       Trips, memberships, and invitations
models/data/UserRepository.py       User persistence
models/data/WalletRepository.py     Personal wallet persistence
models/data/ExpenseRepository.py    Shared expense and receipt persistence
services/geocoding.py               Nominatim search and reverse geocoding
services/image_storage.py           Filesystem image storage
views/templates/                    Jinja templates
views/static/                       CSS and browser-side map/form behavior
tests/test_activity_feature.py      Activity feature tests
tests/test_expenses.py              Shared expense feature tests
tests/test_trip_journey.py          Sign-in, trip, invitation, and migration tests
tests/test_wallet_ui.py             Wallet persistence and UI tests
```

## Run tests

```powershell
python -m unittest discover -s tests -v
```

### Itinerary performance check

The optional NFR-1 browser test uses a temporary database and a local server; it
does not modify your trips. Install its separate dependency and Chromium, then run:

```powershell
python -m pip install -r tests\requirements-nfr.txt
python -m playwright install chromium
python -m unittest discover -s tests -p nfr_itinerary_performance.py -v
```

The test loads an itinerary with 100 sample activities 20 times in Chromium with
browser caching disabled. It prints each time from navigation until all activity
cards have layout boxes, and fails if any load takes 3 seconds or more. It uses
a local server and does not wait for map tiles; results depend on the machine,
network, and availability of external UI resources.
