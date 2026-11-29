from django.conf import settings


# Only candidates whose distribution files were checked for the local demo.
LOCAL_AUDIO_CODES = {"B01", "B02"}


def local_audio_path(item, license_status):
    if (
        not item.is_active
        or item.source_id != "otologic"
        or item.code not in LOCAL_AUDIO_CODES
        or license_status != "verified"
    ):
        return None

    candidate = settings.DEMO_AUDIO_DIRECTORY / f"{item.code}.mp3"
    if not candidate.is_symlink() and candidate.is_file():
        return candidate
    return None
