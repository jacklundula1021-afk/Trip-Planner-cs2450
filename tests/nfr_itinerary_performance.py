import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server


class ItineraryPerformanceTests(unittest.TestCase):
    def test_100_activities_display_within_three_seconds(self):
        with tempfile.TemporaryDirectory() as directory:
            database = os.path.join(directory, "performance.sqlite3")
            uploads = os.path.join(directory, "uploads")
            with patch.dict(
                os.environ,
                {"TRIP_PLANNER_DATABASE": database, "TRIP_PLANNER_UPLOADS": uploads},
            ):
                from app import create_app

                app = create_app(
                    {"TESTING": True, "DATABASE": database, "UPLOAD_FOLDER": uploads}
                )

            from models.TripPlanning import Activity

            repository = app.extensions["activity_repository"]
            for index in range(100):
                start = datetime(2030, 7, 4, 8) + timedelta(hours=index)
                activity = Activity(
                    name=f"Test activity {index + 1:03d}",
                    location="Test location",
                    startTime=start,
                    endTime=start + timedelta(minutes=30),
                    estimatedCost=Decimal("10.00"),
                )
                repository.save_activity_with_location(
                    1, activity, 37.7749 + index * 0.0001, -122.4194
                )

            server = make_server("127.0.0.1", 0, app)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                base_url = f"http://127.0.0.1:{server.server_port}"
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    try:
                        page = browser.new_page()
                        page.goto(f"{base_url}/login", wait_until="domcontentloaded")
                        page.get_by_label("Username").fill("jamie")
                        page.get_by_role("button", name="Demo sign in").click()
                        page.wait_for_url("**/trips")

                        cdp = page.context.new_cdp_session(page)
                        cdp.send("Network.enable")
                        cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
                        times = []
                        for attempt in range(1, 21):
                            response = page.goto(
                                f"{base_url}/trips/1/activities",
                                wait_until="domcontentloaded",
                                timeout=20000,
                            )
                            self.assertIsNotNone(response)
                            self.assertEqual(response.status, 200)
                            page.locator(".activity-card").nth(99).wait_for(
                                state="attached", timeout=10000
                            )
                            result = page.evaluate(
                                """async () => {
                                    await new Promise(resolve =>
                                        requestAnimationFrame(() =>
                                            requestAnimationFrame(resolve)));
                                    const cards = [...document.querySelectorAll(".activity-card")];
                                    return {
                                        milliseconds: performance.now(),
                                        count: cards.length,
                                        rendered: cards.filter(card =>
                                            card.getClientRects().length > 0 &&
                                            getComputedStyle(card).visibility !== "hidden"
                                        ).length
                                    };
                                }"""
                            )
                            self.assertEqual(result["count"], 100)
                            self.assertEqual(result["rendered"], 100)
                            seconds = result["milliseconds"] / 1000
                            times.append(seconds)
                            print(f"Load {attempt:02d}: {seconds:.3f} seconds", flush=True)

                        print(
                            f"Threshold: under 3 seconds; slowest: {max(times):.3f} seconds",
                            flush=True,
                        )
                        self.assertLess(max(times), 3.0)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
