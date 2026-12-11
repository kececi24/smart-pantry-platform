"""Server-side validation and storage for feed post images.

Uploaded bytes are never stored as sent: Pillow must decode them as JPEG, PNG or
WebP, the picture is rotated by its EXIF orientation, shrunk to at most
MAX_IMAGE_SIDE pixels, and re-encoded as WebP without any metadata (EXIF/GPS).
The file name is a fresh UUIDv7, so user input never reaches the file system.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re

from PIL import Image, ImageOps, UnidentifiedImageError

from smart_pantry.core.errors import ValidationError
from smart_pantry.core.identifiers import new_uuid7


MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_IMAGE_SIDE = 2048
MAX_SOURCE_PIXELS = 40_000_000
ACCEPTED_FORMATS = {"JPEG", "PNG", "WEBP"}
STORED_MIME_TYPE = "image/webp"
STORAGE_KEY_PATTERN = re.compile(r"^[0-9a-f]{32}\.webp$")


@dataclass(frozen=True)
class ProcessedImage:
    storage_key: str
    data: bytes
    mime_type: str
    width: int
    height: int

    @property
    def file_size_bytes(self) -> int:
        return len(self.data)


def _invalid(message: str) -> ValidationError:
    return ValidationError(message, field_errors={"image": message})


def read_limited(stream, limit: int = MAX_UPLOAD_BYTES) -> bytes:
    """Read at most limit bytes; a larger upload is rejected, not truncated."""
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise _invalid(f"Images must be {limit // (1024 * 1024)} MB or smaller.")
    if not data:
        raise _invalid("Choose an image file.")
    return data


def process_image(raw: bytes) -> ProcessedImage:
    """Decode, normalise and re-encode an upload, or raise ValidationError."""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise _invalid("Images must be 5 MB or smaller.")
    try:
        with Image.open(BytesIO(raw)) as probe:
            source_format = probe.format
            width, height = probe.size
        if source_format not in ACCEPTED_FORMATS:
            raise _invalid("Upload a JPEG, PNG or WebP image.")
        if width < 1 or height < 1 or width * height > MAX_SOURCE_PIXELS:
            raise _invalid("This image is too large to process.")
        with Image.open(BytesIO(raw)) as source:
            source.load()
            picture = ImageOps.exif_transpose(source)
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise _invalid("This file is not a readable image.") from None

    if picture.mode not in ("RGB", "RGBA"):
        picture = picture.convert("RGBA" if "A" in picture.getbands() else "RGB")
    picture.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))

    output = BytesIO()
    # No exif= argument: the re-encoded file carries no camera or GPS metadata.
    picture.save(output, format="WEBP", quality=85, method=4)
    data = output.getvalue()
    if len(data) > MAX_UPLOAD_BYTES:
        raise _invalid("This image is too detailed to store. Try a smaller one.")
    return ProcessedImage(
        storage_key=f"{new_uuid7().hex}.webp",
        data=data,
        mime_type=STORED_MIME_TYPE,
        width=picture.width,
        height=picture.height,
    )


def is_valid_storage_key(storage_key: str) -> bool:
    return bool(STORAGE_KEY_PATTERN.fullmatch(storage_key or ""))


def save_image(directory: Path, image: ProcessedImage) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / image.storage_key
    # "xb" fails instead of overwriting if a key were ever reused.
    with open(path, "xb") as handle:
        handle.write(image.data)
    return path


def feed_upload_dir(override: Path | None = None) -> Path:
    """Folder holding feed photos: the override, the app config, or Config."""
    if override is not None:
        return Path(override)
    from flask import current_app, has_app_context

    if has_app_context():
        return Path(current_app.config["FEED_UPLOAD_DIR"])
    from smart_pantry.config import Config

    return Path(Config.FEED_UPLOAD_DIR)


def remove_images(directory: Path, storage_keys) -> None:
    """Best effort, run after the rows are committed: a file that is already
    gone or cannot be removed must not turn a finished deletion into an error."""
    for key in storage_keys:
        if is_valid_storage_key(key):
            try:
                (directory / key).unlink()
            except OSError:
                pass
