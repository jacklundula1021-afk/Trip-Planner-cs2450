# Tests activity routes and persistence through the Flask app with a temporary
# database. For example, it checks that an organizer can save a museum visit
# with participants and coordinates, and that invalid or conflicting entries
# are rejected.
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

from app import create_app
from models.data.ActivityRepository import ActivityRepository
from models.data.SQLiteRepository import Database


class ActivityFeatureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        database_path = os.path.join(self.temporary_directory.name, "test.sqlite3")
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": database_path,
            }
        )
        self.client = self.app.test_client()
        self.client.post("/login", data={"username": "alex"})

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    @staticmethod
    def valid_form(**overrides) -> dict[str, str | list[str]]:
        form: dict[str, str | list[str]] = {
            "name": "Museum visit",
            "location": "City museum",
            "location_latitude": "37.7749",
            "location_longitude": "-122.4194",
            "start_date": "2030-07-04",
            "start_time": "10:00",
            "end_date": "2030-07-04",
            "end_time": "12:00",
            "estimatedCost": "12.50",
            "participants": ["102"],
        }
        form.update(overrides)
        return form

    def test_activity_and_participants_are_saved_and_displayed(self) -> None:
        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(),
        )

        self.assertEqual(response.status_code, 302)
        page = self.client.get(response.headers["Location"])
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Museum visit", page.data)
        self.assertIn(b'aria-label="1 participants"', page.data)
        rendered_text = " ".join(page.get_data(as_text=True).split())
        self.assertIn("Jul 04, 10:00 AM - 12:00 PM", rendered_text)

        repository = self.app.extensions["activity_repository"]
        activities = repository.get_activities(1)
        self.assertEqual(len(activities), 1)
        self.assertEqual(activities[0].participants[0].membershipId, 102)
        locations = repository.get_activity_locations(1)
        self.assertEqual(len(locations), 1)
        self.assertEqual(locations[0]["location"], "City museum")
        self.assertAlmostEqual(locations[0]["latitude"], 37.7749)
        self.assertAlmostEqual(locations[0]["longitude"], -122.4194)

    def test_description_is_saved_and_displayed_after_reload(self) -> None:
        description = "Meet at the entrance\nBring <tickets>"
        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(description=description),
        )

        self.assertEqual(response.status_code, 302)
        repository = ActivityRepository(self.app.config["DATABASE"])
        self.assertEqual(repository.get_activities(1)[0].description, description)
        page = self.client.get(response.headers["Location"])
        self.assertIn(b"Meet at the entrance\nBring &lt;tickets&gt;", page.data)
        self.assertNotIn(b"preview-only", page.data)

    def test_description_is_optional_and_retained_on_validation_error(self) -> None:
        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(name="", description="Bring tickets"),
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Bring tickets</textarea>", response.data)

        response = self.client.post("/trips/1/activities/add", data=self.valid_form())
        self.assertEqual(response.status_code, 302)
        activity = self.app.extensions["activity_repository"].get_activities(1)[0]
        self.assertEqual(activity.description, "")
        self.assertNotIn(b'class="activity-description"', self.client.get(response.headers["Location"]).data)

    def test_existing_database_is_upgraded_without_losing_activities(self) -> None:
        database_path = os.path.join(self.temporary_directory.name, "legacy.sqlite3")
        with closing(sqlite3.connect(database_path)) as connection, connection:
            connection.execute(
                """CREATE TABLE activities (
                    activity_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    location TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    estimated_cost TEXT NOT NULL,
                    status TEXT NOT NULL
                )"""
            )
            connection.execute(
                """INSERT INTO activities
                   (trip_id, name, location, start_time, end_time, estimated_cost, status)
                   VALUES (1, 'Old visit', 'Museum', '2030-07-04T10:00:00',
                           '2030-07-04T12:00:00', '12.50', 'scheduled')"""
            )

        database = Database(database_path)
        database.initialize_schema()
        database.initialize_schema()
        activities = ActivityRepository(database_path).get_activities(1)
        self.assertEqual(len(activities), 1)
        self.assertEqual(activities[0].name, "Old visit")
        self.assertEqual(activities[0].description, "")

    def test_activity_requires_a_selected_place_with_coordinates(self) -> None:
        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(location_latitude="", location_longitude=""),
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Choose a named location", response.data)
        self.assertEqual(
            self.app.extensions["activity_repository"].get_activities(1),
            [],
        )

    def test_add_activity_form_is_connected_to_trip_location_search(self) -> None:
        response = self.client.get("/trips/1/activities/add")
        page = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn('data-map-search="location-picker-map"', page)
        self.assertIn(
            'data-location-search-url="/trips/1/locations/search"',
            page,
        )
        self.assertIn(
            'data-location-reverse-url="/trips/1/locations/reverse"',
            page,
        )
        self.assertIn(
            'id="location-picker-map-search-results"',
            page,
        )

    @patch("controllers.activity_controller.search_places")
    def test_place_search_returns_named_results(self, search_places_mock) -> None:
        search_places_mock.return_value = [
            {
                "name": "Golden Gate Bridge",
                "displayName": "Golden Gate Bridge, San Francisco, California",
                "latitude": 37.8199,
                "longitude": -122.4783,
            }
        ]

        response = self.client.get(
            "/trips/1/locations/search?q=Golden%20Gate%20Bridge"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json["results"][0]["name"],
            "Golden Gate Bridge",
        )
        search_places_mock.assert_called_once_with("Golden Gate Bridge")

    @patch("controllers.activity_controller.reverse_geocode")
    def test_reverse_geocode_returns_a_place_name(self, reverse_geocode_mock) -> None:
        reverse_geocode_mock.return_value = {
            "name": "Ferry Building",
            "displayName": "Ferry Building, San Francisco, California",
            "latitude": 37.7955,
            "longitude": -122.3937,
        }

        response = self.client.get(
            "/trips/1/locations/reverse?lat=37.7955&lon=-122.3937"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["result"]["name"], "Ferry Building")
        reverse_geocode_mock.assert_called_once_with(37.7955, -122.3937)

    def test_conflicting_activity_is_not_saved(self) -> None:
        self.client.post("/trips/1/activities/add", data=self.valid_form())
        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(
                name="Overlapping walk",
                start_time="11:30",
                end_time="12:30",
                participants=["103"],
            ),
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn(b"overlaps an existing activity", response.data)
        self.assertIn(b"Overlapping walk", response.data)
        activities = self.app.extensions["activity_repository"].get_activities(1)
        self.assertEqual(len(activities), 1)

    def test_non_organizer_cannot_save_an_activity(self) -> None:
        organizer_page = self.client.get("/trips/1/activities")
        self.assertIn(b'href="/trips/1/activities/add"', organizer_page.data)
        self.assertNotIn(b"add-activity-button-denied", organizer_page.data)
        self.assertEqual(
            self.client.get("/trips/1/activities/add").status_code,
            200,
        )

        self.client.post("/login", data={"username": "jamie"})

        activities_page = self.client.get("/trips/1/activities")
        self.assertEqual(activities_page.status_code, 200)
        self.assertIn(b"add-activity-button-denied", activities_page.data)
        self.assertIn(b'aria-disabled="true"', activities_page.data)
        self.assertIn(
            b"Only organizers can modify the trip.",
            activities_page.data,
        )

        form_page = self.client.get("/trips/1/activities/add")
        self.assertEqual(form_page.status_code, 403)

        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(),
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            self.app.extensions["activity_repository"].get_activities(1),
            [],
        )

    def test_demo_user_can_be_selected_by_username(self) -> None:
        self.client.post("/login", data={"username": "jamie"})
        response = self.client.get("/trips/1/activities")
        self.assertIn(b"add-activity-button-denied", response.data)

    def test_blank_end_date_defaults_to_start_date(self) -> None:
        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(end_date="", participants=[]),
        )

        self.assertEqual(response.status_code, 302)
        activity = self.app.extensions["activity_repository"].get_activities(1)[0]
        self.assertEqual(activity.startTime.date(), activity.endTime.date())
        self.assertEqual(activity.participants, [])

    def test_activity_card_shows_both_dates_for_a_multiday_activity(self) -> None:
        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(
                end_date="2030-07-05",
                start_time="22:00",
                end_time="01:00",
            ),
        )

        page = self.client.get(response.headers["Location"])
        rendered_text = " ".join(page.get_data(as_text=True).split())
        self.assertIn("Jul 04, 10:00 PM - Jul 05, 01:00 AM", rendered_text)

    def test_only_organizer_can_delete_an_activity(self) -> None:
        create_response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(),
        )
        self.assertEqual(create_response.status_code, 302)
        activity = self.app.extensions["activity_repository"].get_activities(1)[0]
        delete_url = f"/trips/1/activities/{activity.activityId}/delete"

        organizer_page = self.client.get("/trips/1/activities")
        self.assertIn(b"activity-delete-button", organizer_page.data)

        self.client.post("/login", data={"username": "jamie"})
        participant_page = self.client.get("/trips/1/activities")
        self.assertNotIn(b"activity-delete-button", participant_page.data)
        denied_response = self.client.post(delete_url)
        self.assertEqual(denied_response.status_code, 403)
        self.assertEqual(
            len(self.app.extensions["activity_repository"].get_activities(1)),
            1,
        )

        self.client.post("/login", data={"username": "alex"})
        delete_response = self.client.post(delete_url)
        self.assertEqual(delete_response.status_code, 302)
        self.assertEqual(
            self.app.extensions["activity_repository"].get_activities(1),
            [],
        )


if __name__ == "__main__":
    unittest.main()
