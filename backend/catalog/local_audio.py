from django.conf import settings


ORIGINAL_DEMO_SOURCE = "otonavi-demo"
ORIGINAL_DEMO_CODES = {"S05", "S06"}


def is_original_demo(item):
    return item.source_id == ORIGINAL_DEMO_SOURCE and item.code in ORIGINAL_DEMO_CODES


def local_audio_file(item, license_status):
    if not item.is_active:
        return None

    if is_original_demo(item) and license_status == "demo_only":
        suffix, content_type = "wav", "audio/wav"
    elif item.source_id == "otologic" and item.code in {"B01", "B02"} and license_status == "verified":
        suffix, content_type = "mp3", "audio/mpeg"
    else:
        return None

    candidate = settings.DEMO_AUDIO_DIRECTORY / f"{item.code}.{suffix}"
    if not candidate.is_symlink() and candidate.is_file():
        return candidate, content_type
    return None
