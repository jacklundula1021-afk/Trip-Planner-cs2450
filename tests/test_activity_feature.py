import os
import tempfile
import unittest

from app import create_app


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

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    @staticmethod
    def valid_form(**overrides) -> dict[str, str | list[str]]:
        form: dict[str, str | list[str]] = {
            "name": "Museum visit",
            "location": "City museum",
            "start_date": "2030-07-04",
            "start_time": "10:00",
            "end_date": "2030-07-04",
            "end_time": "12:00",
            "estimatedCost": "12.50",
            "expected_participant_count": "1",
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

        repository = self.app.extensions["activity_repository"]
        activities = repository.get_activities(1)
        self.assertEqual(len(activities), 1)
        self.assertEqual(activities[0].participants[0].membershipId, 102)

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
        self.app.config["TEST_USER_MEMBERSHIP_ID"] = 102

        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(),
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            self.app.extensions["activity_repository"].get_activities(1),
            [],
        )

    def test_expected_count_must_match_selected_trip_members(self) -> None:
        response = self.client.post(
            "/trips/1/activities/add",
            data=self.valid_form(expected_participant_count="2"),
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Select exactly the expected number", response.data)
        self.assertEqual(
            self.app.extensions["activity_repository"].get_activities(1),
            [],
        )


if __name__ == "__main__":
    unittest.main()
