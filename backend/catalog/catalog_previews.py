import json
import re

from django.conf import settings


CONTENT_TYPES = {"mp3": "audio/mpeg", "ogg": "audio/ogg", "wav": "audio/wav"}
RECORD_FIELDS = {
    "source", "external_id", "source_url", "license_name", "license_url",
    "permission_url", "checked_at", "format", "sha256",
}


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key in preview manifest")
    return result


def load_catalog_preview_records():
    """Read the current approval files, excluding codes present in both."""
    records = {}
    for path in (
        settings.CATALOG_PREVIEW_MANIFEST,
        settings.CATALOG_PREVIEW_ADDITIONAL_MANIFEST,
    ):
        if path is None:
            continue
        try:
            batch = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
        except FileNotFoundError:
            continue
        except (OSError, ValueError, RecursionError):
            # An unreadable file cannot be checked for conflicting approvals.
            return {}
        if not isinstance(batch, dict):
            return {}
        duplicates = records.keys() & batch.keys()
        records.update(batch)
        for code in duplicates:
            del records[code]
    return records


def catalog_preview_record(item, records=None):
    """Resolve an imported item against the separately reviewed preview manifests."""
    if not item.external_id or not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", item.code):
        return None
    evidence = getattr(item, "license_evidence", None)
    if evidence is None:
        return None

    if records is None:
        records = load_catalog_preview_records()
    record = records.get(item.code)
    if not isinstance(record, dict) or record.keys() != RECORD_FIELDS:
        return None
    if not all(isinstance(value, str) and value for value in record.values()):
        return None
    if (
        record["source"] != item.source_id
        or record["external_id"] != item.external_id
        or record["source_url"] != item.source_url
        or record["license_name"] != evidence.name
        or record["license_url"] != evidence.license_url
        or record["permission_url"] != evidence.terms_url
        or record["checked_at"] != evidence.checked_at.isoformat()
        or record["format"] not in CONTENT_TYPES
        or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
    ):
        return None
    return record
