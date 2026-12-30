import json
from pathlib import Path

from .catalog_previews import _unique_object, load_catalog_preview_records
from .license import audio_license
from .local_audio import local_audio_file


DURATION_MANIFEST = Path(__file__).with_name("data") / "cat-02a-button-durations.json"
DURATION_FIELDS = {"source", "external_id", "sha256", "duration_ms"}


def verified_durations(items):
    try:
        records = json.loads(DURATION_MANIFEST.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(records, dict):
        return {}

    approvals = load_catalog_preview_records()
    durations = {}
    for item in items:
        record = records.get(item.code)
        approval = approvals.get(item.code)
        if (
            not isinstance(record, dict) or record.keys() != DURATION_FIELDS
            or type(record["duration_ms"]) is not int or record["duration_ms"] <= 0
            or (record["source"], record["external_id"]) != (item.source_id, item.external_id)
            or not isinstance(approval, dict) or record["sha256"] != approval.get("sha256")
        ):
            continue
        preview = local_audio_file(
            item, audio_license(item)["status"], verify_contents=True, catalog_records=approvals,
        )
        if preview is not None and preview.sha256 == record["sha256"]:
            durations[item.code] = record["duration_ms"]
    return durations
