"""Store uploaded product photos on Cloudinary instead of the local disk.

Used when the CLOUDINARY_URL environment variable is set (the Cloudinary SDK reads it automatically).
Hosts without a persistent disk, like Render's free plan, would otherwise lose uploads on every restart.
"""
import posixpath
import uuid

import cloudinary.uploader
import cloudinary.utils
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible

FOLDER = "tejvika"


@deconstructible
class CloudinaryMediaStorage(Storage):
    def _public_id(self, name):
        return f"{FOLDER}/{posixpath.splitext(name)[0]}"

    def get_available_name(self, name, max_length=None):
        # A random suffix keeps names unique without an API call per upload.
        stem, ext = posixpath.splitext(name)
        return f"{stem}_{uuid.uuid4().hex[:8]}{ext}"

    def _save(self, name, content):
        content.seek(0)
        cloudinary.uploader.upload(content, public_id=self._public_id(name), resource_type="image", overwrite=False)
        return name

    def exists(self, name):
        return False

    def url(self, name):
        ext = posixpath.splitext(name)[1].lstrip(".")
        url, _ = cloudinary.utils.cloudinary_url(
            self._public_id(name), secure=True, format=ext or None, fetch_format="auto", quality="auto"
        )
        return url

    def delete(self, name):
        cloudinary.uploader.destroy(self._public_id(name), resource_type="image")

    def _open(self, name, mode="rb"):
        raise NotImplementedError("Cloudinary files are served by URL, not opened locally.")
