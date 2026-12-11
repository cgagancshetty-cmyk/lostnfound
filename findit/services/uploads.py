"""Safe handling of uploaded photos.

Security measures:
* extension whitelist (jpg, jpeg, png, webp) AND real content check with Pillow
* size limit (MAX_CONTENT_LENGTH in config + explicit check here)
* random file names (uuid4) -> users cannot overwrite files or guess names
* photo is re-encoded as JPEG: strips EXIF metadata (GPS location!) and any
  payload hidden inside the original file
"""
import os
import uuid

from flask import current_app
from PIL import Image, ImageOps

from ..ai.image_processing import is_valid_image


class UploadError(ValueError):
    pass


def allowed_extension(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]


def _file_size(file_storage):
    stream = file_storage.stream
    pos = stream.tell()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(pos)
    return size


def save_image(file_storage):
    """Validate and store an uploaded image. Returns the stored file name,
    or None when no file was uploaded. Raises UploadError for bad files."""
    if file_storage is None or not getattr(file_storage, "filename", ""):
        return None
    if not allowed_extension(file_storage.filename):
        allowed = ", ".join(sorted(current_app.config["ALLOWED_IMAGE_EXTENSIONS"]))
        raise UploadError(f"Unsupported file type. Allowed: {allowed}.")
    max_mb = current_app.config["MAX_UPLOAD_MB"]
    if _file_size(file_storage) > max_mb * 1024 * 1024:
        raise UploadError(f"Image is too large. Maximum size is {max_mb} MB.")
    if not is_valid_image(file_storage):
        raise UploadError("The file is not a valid image.")

    file_storage.stream.seek(0)
    try:
        img = Image.open(file_storage.stream)
        img = ImageOps.exif_transpose(img).convert("RGB")
        max_side = current_app.config["IMAGE_MAX_SIDE"]
        img.thumbnail((max_side, max_side))
        filename = f"{uuid.uuid4().hex}.jpg"
        folder = current_app.config["UPLOAD_FOLDER"]
        os.makedirs(folder, exist_ok=True)
        img.save(os.path.join(folder, filename), "JPEG", quality=85)
    except (OSError, ValueError) as exc:
        raise UploadError("The image could not be processed.") from exc
    return filename


def image_path(filename):
    if not filename:
        return None
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
    return path if os.path.exists(path) else None


def delete_image(filename):
    path = image_path(filename)
    if path:
        try:
            os.remove(path)
        except OSError:
            pass
