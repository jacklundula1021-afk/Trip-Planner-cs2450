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

        self.app.config["TEST_USER_MEMBERSHIP_ID"] = 102
        participant_page = self.client.get("/trips/1/activities")
        self.assertNotIn(b"activity-delete-button", participant_page.data)
        denied_response = self.client.post(delete_url)
        self.assertEqual(denied_response.status_code, 403)
        self.assertEqual(
            len(self.app.extensions["activity_repository"].get_activities(1)),
            1,
        )

        self.app.config["TEST_USER_MEMBERSHIP_ID"] = 101
        delete_response = self.client.post(delete_url)
        self.assertEqual(delete_response.status_code, 302)
        self.assertEqual(
            self.app.extensions["activity_repository"].get_activities(1),
            [],
        )


if __name__ == "__main__":
    unittest.main()
