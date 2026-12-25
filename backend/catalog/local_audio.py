from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
import stat
from tempfile import SpooledTemporaryFile

from django.conf import settings

from .catalog_previews import CONTENT_TYPES, catalog_preview_record


ORIGINAL_DEMO_SOURCE = "otonavi-demo"
ORIGINAL_DEMO_CODES = {"S05", "S06"}
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


@contextmanager
def _audio_directory(catalog):
    # Anchor both lookups to directory descriptors so a symlink cannot redirect
    # either the catalog directory or the actual file at open time.
    root = os.open(settings.DEMO_AUDIO_DIRECTORY, DIRECTORY_FLAGS)
    try:
        if catalog:
            directory = os.open("catalog", DIRECTORY_FLAGS, dir_fd=root)
            try:
                yield directory
            finally:
                os.close(directory)
        else:
            yield root
    finally:
        os.close(root)


@dataclass(frozen=True)
class LocalAudio:
    filename: str
    content_type: str
    sha256: str | None = None

    def available(self):
        try:
            with self._open_file():
                return True
        except OSError:
            return False

    def _open_file(self):
        with _audio_directory(self.sha256 is not None) as directory:
            fd = os.open(
                self.filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory,
            )
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError("Preview is not a regular file")
            return os.fdopen(fd, "rb")
        except OSError:
            os.close(fd)
            raise

    def open(self):
        audio = self._open_file()
        if self.sha256 is None:
            return audio

        # Serve the verified bytes even if someone edits the original in place.
        with audio:
            verified = SpooledTemporaryFile(max_size=2 * 1024 * 1024)
            try:
                digest = hashlib.sha256()
                for chunk in iter(lambda: audio.read(1024 * 1024), b""):
                    digest.update(chunk)
                    verified.write(chunk)
                if digest.hexdigest() != self.sha256:
                    raise OSError("Preview file differs from the reviewed catalog")
                verified.seek(0)
                return verified
            except BaseException:
                verified.close()
                raise


def is_original_demo(item):
    return (
        item.external_id is None
        and item.source_id == ORIGINAL_DEMO_SOURCE
        and item.code in ORIGINAL_DEMO_CODES
    )


def local_audio_file(item, license_status, *, verify_contents=False, catalog_records=None):
    if not item.is_active:
        return None

    if item.external_id is not None:
        if license_status != "verified":
            return None
        record = catalog_preview_record(item, catalog_records)
        if record is None:
            return None
        suffix = record["format"]
        preview = LocalAudio(f"{item.code}.{suffix}", CONTENT_TYPES[suffix], record["sha256"])
    elif is_original_demo(item) and license_status == "demo_only":
        preview = LocalAudio(f"{item.code}.wav", CONTENT_TYPES["wav"])
    elif item.source_id == "otologic" and item.code in {"B01", "B02"} and license_status == "verified":
        preview = LocalAudio(f"{item.code}.mp3", CONTENT_TYPES["mp3"])
    else:
        return None

    if not preview.available():
        return None
    if verify_contents and preview.sha256 is not None:
        try:
            preview.open().close()
        except OSError:
            return None
    return preview
