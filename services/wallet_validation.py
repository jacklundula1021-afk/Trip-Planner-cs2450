# Provides shared checks for wallet and expense inputs. Both controllers use
# parse_image to check a photo's size and file signature before passing its
# bytes and image type to a repository; for example, an oversized receipt is
# rejected before it can be saved.
import re
from decimal import Decimal, InvalidOperation


MAX_IMAGE_BYTES = 5 * 1024 * 1024


def parse_money(value) -> int | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,9}(?:\.\d{1,2})?", value):
        raise ValueError("Enter a non-negative amount with at most two decimal places.")
    try:
        return int(Decimal(value) * 100)
    except InvalidOperation as error:
        raise ValueError("Enter a valid amount.") from error


def parse_image(upload) -> tuple[bytes, str]:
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
