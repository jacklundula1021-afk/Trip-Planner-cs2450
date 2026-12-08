# Looks up named places and map coordinates using OpenStreetMap's Nominatim
# service, with caching and request spacing. The activity controller exposes
# these results to activities_map.js; for example, a user can search for a
# museum or select a map point when creating an activity.
import json
import math
import threading
import time
from functools import lru_cache
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


NOMINATIM_URL = "https://nominatim.openstreetmap.org"
USER_AGENT = "TripPlanner/1.0 (Flask trip planning application)"
_request_lock = threading.Lock()
_last_request_time = 0.0


class GeocodingError(Exception):
    pass


def _wait_for_request_slot() -> None:
    global _last_request_time
    with _request_lock:
        elapsed = time.monotonic() - _last_request_time
        if elapsed < 1:
            time.sleep(1 - elapsed)
        _last_request_time = time.monotonic()


def _get_json(url: str) -> object:
    _wait_for_request_slot()
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urlopen(request, timeout=10) as response:
            payload = response.read().decode("utf-8")
    except (URLError, TimeoutError) as error:
        raise GeocodingError("The location service is temporarily unavailable.") from error

    try:
        return json.loads(payload)
    except json.JSONDecodeError as error:
        raise GeocodingError("The location service returned an invalid response.") from error


def _normalize_place(result: object) -> dict[str, str | float] | None:
    if not isinstance(result, dict):
        return None
    try:
        latitude = float(result["lat"])
        longitude = float(result["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return None

    display_name = str(result.get("display_name", "")).strip()
    name = str(result.get("name") or display_name.split(",", 1)[0]).strip()
    if not display_name or not name:
        return None
    return {
        "name": name,
        "displayName": display_name,
        "latitude": latitude,
        "longitude": longitude,
    }


@lru_cache(maxsize=256)
def _search_places(query: str) -> tuple[dict[str, str | float], ...]:
    parameters = urlencode(
        {
            "q": query,
            "format": "jsonv2",
            "addressdetails": 1,
            "limit": 5,
        }
    )
    results = _get_json(f"{NOMINATIM_URL}/search?{parameters}")
    if not isinstance(results, list):
        raise GeocodingError("The location service returned an invalid response.")
    return tuple(
        place
        for result in results
        if (place := _normalize_place(result)) is not None
    )


def search_places(query: str) -> list[dict[str, str | float]]:
    return list(_search_places(query))


@lru_cache(maxsize=256)
def _reverse_geocode(
    latitude: float,
    longitude: float,
) -> dict[str, str | float] | None:
    parameters = urlencode(
        {
            "lat": f"{latitude:.6f}",
            "lon": f"{longitude:.6f}",
            "format": "jsonv2",
            "zoom": 18,
        }
    )
    result = _get_json(f"{NOMINATIM_URL}/reverse?{parameters}")
    return _normalize_place(result)


def reverse_geocode(latitude: float, longitude: float) -> dict[str, str | float] | None:
    return _reverse_geocode(round(latitude, 6), round(longitude, 6))
