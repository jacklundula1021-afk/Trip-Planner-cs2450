# Tests sign-in, trip creation, invitations, and membership through Flask and
# the repositories using temporary databases. For example, it checks that a
# participant can join an organizer's trip and that the trip survives restart.
import os
import sqlite3
import tempfile
import unittest
# closing() closes the SQLite connection after setting up the old database.
from contextlib import closing
from datetime import date
# Decimal represents money without floating-point rounding surprises.
from decimal import Decimal
from unittest.mock import patch

from app import create_app


# Big picture: these are integration tests. A test client sends requests
# through Flask's routes. The controllers use the repository to read/write a
# temporary SQLite database, and assertions check responses and saved results.
# Each method tests a user journey, not just one isolated function.
#
# (unittest.TestCase) gives this class unittest's test tools.
# unittest finds methods named "test_*" and reports failed assertions.
class TripJourneyTests(unittest.TestCase):
    # self is the current test instance; -> None means this returns no value.
    def setUp(self) -> None:
        # setUp runs before each test. A fresh database keeps the tests
        # independent and leaves the regular database unchanged. This configuration
        # dictionary replaces create_app's normal DATABASE setting.
        self.directory = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.directory.name, "trips.sqlite3")
        self.app = create_app({"TESTING": True, "DATABASE": self.path})
        # Each client has its own cookies and login session, but both use the
        # same test app and database. No web server needs to be started.
        self.organizer = self.app.test_client()
        self.participant = self.app.test_client()
        self.organizer.post("/login", data={"username": "alex"})

    def tearDown(self) -> None:
        # unittest runs tearDown after each test to remove the temporary files.
        self.directory.cleanup()

    def create_trip(self):
        # This is a helper, not a test. POST sends the dictionary as form fields to
        # the controller; it creates the trip and redirects to its wallet.
        response = self.organizer.post(
            "/trips/create",
            data={
                "name": "Summer trip",
                "destination": "Paris",
                "start_date": "2030-07-04",
                "end_date": "2030-07-10",
                "estimatedCost": "500.50",
            },
        )
        # 302 means a successful submission redirects to another page.
        self.assertEqual(response.status_code, 302)
        # For example, splitting "/trips/2/wallet" on "/" gives ["", "trips",
        # "2", "wallet"]. Index [2] selects "2"; int() turns it into a number.
        trip_id = int(response.headers["Location"].split("/")[2])
        # The repository is stored in app.extensions. Returning two values
        # makes a tuple, unpacked as "trip_id, code" in the tests below.
        repository = self.app.extensions["trip_repository"]
        return trip_id, repository.get_invitation_code(trip_id)

    def test_create_trip_persists_details_organizer_and_invitation(self):
        # Assertions compare actual results with expected results.
        # A mismatch fails the test. Tuples compare related fields together.
        trip_id, code = self.create_trip()
        repository = self.app.extensions["trip_repository"]
        trip = repository.get_trip(trip_id)
        self.assertEqual((trip.name, trip.destination, trip.currency), ("Summer trip", "Paris", "USD"))
        self.assertEqual((trip.startDate, trip.endDate), (date(2030, 7, 4), date(2030, 7, 10)))
        self.assertEqual(trip.estimatedCost, Decimal("500.50"))
        # User ID 1 is the sample user Alex; the membership controls edit permission.
        self.assertTrue(repository.get_member_for_user(trip_id, 1).canEditTrip())
        # f"..." puts trip_id in the URL. response.data is bytes, so
        # encode() to turn the invitation string into bytes before searching.
        self.assertIn(code.encode(), self.organizer.get(f"/trips/{trip_id}/wallet").data)
        self.assertEqual(self.organizer.get(f"/trips/{trip_id}/activities/add").status_code, 200)

        # Another app using the same database simulates a restart.
        restarted = create_app({"TESTING": True, "DATABASE": self.path})
        restored = restarted.extensions["trip_repository"]
        self.assertEqual(restored.get_trip(trip_id).name, "Summer trip")
        self.assertEqual(restored.get_invitation_code(trip_id), code)

    def test_trip_creation_rolls_back_if_invitation_insert_fails(self):
        repository = self.app.extensions["trip_repository"]
        invitation = repository.get_invitation_code(1)
        trips_before = repository.get_user_trips(1)
        with patch("models.data.TripRepository.secrets.token_urlsafe", return_value=invitation):
            with self.assertRaises(sqlite3.IntegrityError):
                self.organizer.post("/trips/create", data={
                    "name": "Duplicate invitation", "destination": "Paris",
                    "start_date": "2030-07-04", "end_date": "2030-07-10",
                    "estimatedCost": "500",
                })
        self.assertEqual(repository.get_user_trips(1), trips_before)

    def test_my_trips_shows_created_trip_details_in_a_card(self):
        trip_id, code = self.create_trip()
        # GET asks the trips controller for HTML using the saved data.
        # as_text=True turns the response bytes into a Python string.
        page = self.organizer.get("/trips").get_data(as_text=True)
        # split divides the HTML at each card opening tag; cards[1:] skips the text
        # before the first card. The generator checks the remaining parts, and
        # next(...) returns the first one containing the new trip's name.
        cards = page.split('<a class="activity-card trip-card"')
        card = next(part for part in cards[1:] if "Summer trip" in part)
        self.assertIn(f'href="/trips/{trip_id}/wallet"', card)
        self.assertIn("Location: Paris", card)
        self.assertIn('datetime="2030-07-04">2030-07-04', card)
        self.assertIn('datetime="2030-07-10">2030-07-10', card)
        # assertNotIn checks that the invitation is not on My Trips;
        # it stays on the organizer's wallet instead.
        self.assertNotIn(code, page)
        self.assertNotIn("Role:", card)
        self.assertNotIn("Open Wallet", card)
        self.assertNotIn(f'href="/trips/{trip_id}/activities"', card)
        # The sample trip has no location or dates, so it displays "Not set".
        self.assertIn("Location: Not set", cards[1])
        self.assertIn("Start: Not set", cards[1])
        self.assertIn("End: Not set", cards[1])

    def test_reusable_invitation_joins_users_and_enforces_membership(self):
        trip_id, code = self.create_trip()
        self.participant.post("/login", data={"username": "jamie"})
        # The before-request check rejects a non-member with 403. Once Jamie
        # joins, the new membership should allow access to the redirected page.
        self.assertEqual(self.participant.get(f"/trips/{trip_id}/wallet").status_code, 403)
        response = self.participant.post("/trips/join", data={"code": code})
        self.assertEqual(response.status_code, 302)
        page = self.participant.get(response.headers["Location"])
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(code.encode(), page.data)
        # b"..." creates bytes for direct comparison with response.data.
        trips_page = self.participant.get("/trips").data
        self.assertNotIn(code.encode(), trips_page)
        self.assertIn(b"Summer trip", trips_page)
        self.assertIn(b"Location: Paris", trips_page)
        self.assertIn(b"2030-07-04", trips_page)
        self.assertIn(b"2030-07-10", trips_page)
        # Participants can't add activities or join twice (409).
        self.assertEqual(self.participant.get(f"/trips/{trip_id}/activities/add").status_code, 403)
        self.assertEqual(self.participant.post("/trips/join", data={"code": code}).status_code, 409)

        # Check that another user can reuse the same invitation.
        other = self.app.test_client()
        other.post("/login", data={"username": "new_user"})
        self.assertEqual(other.post("/trips/join", data={"code": code}).status_code, 302)
        members = self.app.extensions["trip_repository"].get_trip_members(trip_id)
        # This list comprehension collects each member's role in order.
        self.assertEqual([member.role for member in members], ["organizer", "participant", "participant"])
        self.assertEqual(members[1].user.username, "jamie")
        # The activity form expects participant IDs as strings in a list.
        # The participant's client should then see the saved activity.
        response = self.organizer.post(
            f"/trips/{trip_id}/activities/add",
            data={"name": "Museum", "location": "Museum", "location_latitude": "48.86",
                  "location_longitude": "2.35", "start_date": "2030-07-04", "start_time": "10:00",
                  "end_date": "2030-07-04", "end_time": "11:00", "estimatedCost": "10",
                  "participants": [str(members[1].membershipId)]},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(b"Museum", self.participant.get(f"/trips/{trip_id}/activities").data)

    def test_login_and_invalid_input(self):
        # A new client starts signed out. Invalid form data should return 400.
        client = self.app.test_client()
        self.assertEqual(client.get("/trips").status_code, 302)
        self.assertEqual(client.post("/login", data={"username": "bad name"}).status_code, 400)
        # Usernames ignore case, so JAMIE finds the sample Jamie account.
        client.post("/login", data={"username": "JAMIE"})
        self.assertIn(b"Trip #1", client.get("/trips").data)
        self.assertEqual(client.post("/trips/join", data={"code": "invalid"}).status_code, 400)
        response = client.post(
            "/trips/create",
            data={"name": "Trip", "destination": "Paris", "start_date": "2030-07-10",
                  "end_date": "2030-07-04", "estimatedCost": "-5"},
        )
        self.assertEqual(response.status_code, 400)
        # The rejected form keeps the name so it can be corrected.
        self.assertIn(b"Trip", response.data)
        client.post("/logout")
        self.assertEqual(client.get("/trips").status_code, 302)

    def test_profile_menu_sign_out_is_available_on_trip_pages(self):
        # The tuple after "in" gives the loop one path at a time. Check that
        # each page uses the shared layout and shows one logout form.
        for path in ("/trips", "/trips/1/activities", "/trips/1/wallet"):
            page = self.organizer.get(path).get_data(as_text=True)
            self.assertIn('<details class="profile-menu">', page)
            self.assertIn('action="/logout"', page)
            self.assertEqual(page.count(">Sign out</button>"), 1)

        # After logout, expect a redirect to login and no logout form there.
        self.organizer.post("/logout")
        self.assertEqual(self.organizer.get("/trips").status_code, 302)
        login_page = self.organizer.get("/login").get_data(as_text=True)
        self.assertNotIn('action="/logout"', login_page)

    def test_existing_database_is_migrated_without_losing_activities(self):
        # Build a database with the old schema, then let app startup migrate
        # it. This checks existing data, not just a fresh installation.
        path = os.path.join(self.directory.name, "legacy.sqlite3")
        # "with" closes the connection even if setup fails. executescript runs
        # the SQL statements from the triple-quoted string in order.
        with closing(sqlite3.connect(path)) as connection:
            connection.executescript(
                """
                CREATE TABLE trips (trip_id INTEGER PRIMARY KEY);
                CREATE TABLE users (user_id INTEGER PRIMARY KEY, name TEXT NOT NULL);
                CREATE TABLE trip_members (membership_id INTEGER PRIMARY KEY, trip_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL, role TEXT NOT NULL, status TEXT NOT NULL, UNIQUE (trip_id, user_id));
                CREATE TABLE activities (activity_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER NOT NULL, name TEXT NOT NULL, location TEXT NOT NULL,
                    start_time TEXT NOT NULL, end_time TEXT NOT NULL, estimated_cost TEXT NOT NULL, status TEXT NOT NULL);
                INSERT INTO trips VALUES (1);
                INSERT INTO users VALUES (1, 'Alex Morgan');
                INSERT INTO trip_members VALUES (101, 1, 1, 'organizer', 'active');
                INSERT INTO activities (trip_id, name, location, start_time, end_time, estimated_cost, status)
                    VALUES (1, 'Existing activity', 'Museum', '2030-07-04T10:00:00',
                            '2030-07-04T11:00:00', '10.00', 'scheduled');
                """
            )
        # create_app initializes the schema to add missing columns
        # and seed the old user's username and invitation. Check that the old
        # activity is still visible through the normal login and activities routes.
        app = create_app({"TESTING": True, "DATABASE": path})
        client = app.test_client()
        client.post("/login", data={"username": "alex"})
        page = client.get("/trips/1/activities")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Existing activity", page.data)
        self.assertIsNotNone(app.extensions["trip_repository"].get_invitation_code(1))


if __name__ == "__main__":
    # This allows the file to run directly with Python's unittest runner.
    unittest.main()
