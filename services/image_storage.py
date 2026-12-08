# Keeps uploaded photos as files instead of database blobs. The wallet and
# expense repositories use ImageStorage to save, read, and remove files with
# generated filenames; for example, a ticket photo is saved in the uploads
# directory and its filename is stored with the wallet item.
import logging
import os
import re
import secrets
from pathlib import Path


EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
}
MIME_TYPES = {extension: mime for mime, extension in EXTENSIONS.items()}
FILENAME = re.compile(r"[0-9a-f]{32}\.(png|jpg|gif|webp)")


class ImageStorage:
    def __init__(self, directory: str) -> None:
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, filename: str) -> Path:
        if not FILENAME.fullmatch(filename):
            raise ValueError("Invalid image filename in database.")
        path = self.directory / filename
        if path.resolve().parent != self.directory:
            raise ValueError("Image path is outside the upload directory.")
        return path

    def save(self, data: bytes, mime: str) -> str:
        extension = EXTENSIONS.get(mime)
        if extension is None:
            raise ValueError("Unsupported image format.")
        filename = f"{secrets.token_hex(16)}.{extension}"
        path = self._path(filename)
        created = False
        try:
            with path.open("xb") as file:
                created = True
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
        except Exception:
            if created:
                path.unlink(missing_ok=True)
            raise
        return filename

    def read(self, filename: str) -> tuple[bytes, str]:
        path = self._path(filename)
        return path.read_bytes(), MIME_TYPES[path.suffix[1:]]

    def delete(self, filename: str) -> None:
        try:
            self._path(filename).unlink()
        except FileNotFoundError:
            logging.warning("Image was already absent during cleanup: %s", filename)
