import json
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from flask import Blueprint, Response, abort, current_app, g, jsonify, render_template, request, url_for


wallet_controller = Blueprint("wallet", __name__)
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_REQUEST_BYTES = 20 * 1024 * 1024
MAX_ENTRIES = 100


def _member(trip_id: int):
    member = current_app.extensions["activity_repository"].get_member_for_user(
        trip_id, g.user.userId
    )
    if member is None:
        abort(403)
    return member


def _wallet_data(trip_id: int, membership_id: int) -> dict:
    wallet = current_app.extensions["activity_repository"].get_wallet(membership_id)
    result = {
        "budget": wallet["budget_cents"] / 100 if wallet["budget_cents"] is not None else None,
        "tickets": [],
        "stays": [],
        "links": wallet["links"],
    }
    for item in wallet["items"]:
        entry = {
            "id": item["item_id"],
            "type": item["kind"],
            "title": item["title"],
            "price": item["price_cents"] / 100 if item["price_cents"] is not None else None,
            "image": (
                url_for("wallet.wallet_image", trip_id=trip_id, item_id=item["item_id"])
                if item["has_image"] else None
            ),
        }
        result["tickets" if item["kind"] == "ticket" else "stays"].append(entry)
    return result


def _money(value) -> int | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,9}(?:\.\d{1,2})?", value):
        raise ValueError("Enter a non-negative amount with at most two decimal places.")
    try:
        return int(Decimal(value) * 100)
    except InvalidOperation as error:
        raise ValueError("Enter a valid amount.") from error


def _image(upload) -> tuple[bytes, str]:
    data = upload.stream.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Each image must be no larger than 5 MB.")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith((b"GIF87a", b"GIF89a")):
        mime = "image/gif"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise ValueError("Use a PNG, JPEG, GIF, or WebP image.")
    return data, mime


def _parse_wallet() -> tuple[int | None, list[dict], list[dict]]:
    try:
        data = json.loads(request.form.get("wallet", ""))
    except (ValueError, TypeError) as error:
        raise ValueError("The wallet form could not be read.") from error
    if not isinstance(data, dict):
        raise ValueError("The wallet form could not be read.")
    budget = _money(data.get("budget"))
    raw_items = data.get("items")
    raw_links = data.get("links")
    if not isinstance(raw_items, list) or not isinstance(raw_links, list):
        raise ValueError("The wallet entries could not be read.")
    if len(raw_items) > MAX_ENTRIES or len(raw_links) > MAX_ENTRIES:
        raise ValueError("A wallet can contain at most 100 items and 100 links.")

    items = []
    for index, item in enumerate(raw_items):
        if not isinstance(item, dict) or item.get("kind") not in ("ticket", "stay"):
            raise ValueError("Enter a valid ticket or accommodation.")
        title = item.get("title")
        limit = 80 if item["kind"] == "ticket" else 100
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > limit:
            raise ValueError("Enter a valid ticket name or accommodation location.")
        image_id = item.get("image_id")
        if image_id is not None and (type(image_id) is not int or image_id <= 0):
            raise ValueError("The saved image reference is invalid.")
        upload = request.files.get(f"image_{index}")
        items.append({
            "kind": item["kind"],
            "title": title.strip(),
            "price_cents": _money(item.get("price")),
            "image_id": image_id if upload is None else None,
            "image": _image(upload) if upload is not None else None,
        })

    links = []
    for link in raw_links:
        if not isinstance(link, dict):
            raise ValueError("Enter a valid link.")
        name, url = link.get("name"), link.get("url")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError("Enter a link name up to 60 characters.")
        if not isinstance(url, str) or len(url) > 2048 or any(ord(char) < 33 for char in url):
            raise ValueError("Enter a valid http:// or https:// link.")
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.port is not None and not 1 <= parsed.port <= 65535:
                raise ValueError("Enter a valid http:// or https:// link.")
        except ValueError as error:
            raise ValueError("Enter a valid http:// or https:// link.") from error
        links.append({"name": name.strip(), "url": url})
    return budget, items, links


@wallet_controller.route("/trips/<int:trip_id>/wallet")
def wallet(trip_id: int):
    repository = current_app.extensions["activity_repository"]
    member = _member(trip_id)
    return render_template(
        "wallet.html",
        trip_id=trip_id,
        show_nav=True,
        active_tab="wallet",
        wallet_data=_wallet_data(trip_id, member.membershipId),
        invitation_code=repository.get_invitation_code(trip_id) if member.canEditTrip() else None,
        participants=repository.get_trip_members(trip_id),
    )


@wallet_controller.route("/trips/<int:trip_id>/wallet/manage", methods=["GET", "POST"])
def manage_wallet(trip_id: int):
    member = _member(trip_id)
    if request.method == "POST":
        if request.content_length is not None and request.content_length > MAX_REQUEST_BYTES:
            return jsonify(error="The wallet upload exceeds the 20 MB limit."), 413
        try:
            budget, items, links = _parse_wallet()
            current_app.extensions["activity_repository"].save_wallet(
                member.membershipId, budget, items, links
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(wallet_url=url_for("wallet.wallet", trip_id=trip_id))

    return render_template(
        "wallet_manage.html",
        trip_id=trip_id,
        show_nav=True,
        active_tab="wallet",
        back_url=url_for("wallet.wallet", trip_id=trip_id),
        wallet_data=_wallet_data(trip_id, member.membershipId),
    )


@wallet_controller.route("/trips/<int:trip_id>/wallet/images/<int:item_id>")
def wallet_image(trip_id: int, item_id: int):
    member = _member(trip_id)
    image = current_app.extensions["activity_repository"].get_wallet_image(member.membershipId, item_id)
    if image is None:
        abort(404)
    response = Response(image[0], mimetype=image[1])
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response
