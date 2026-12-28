from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F

from .license import audio_license
from .local_audio import local_audio_file
from .models import ComparisonFeedback, SearchSession
from .session_use_cases import SearchSessionConflict, load_search


def latest_comparison(session):
    return session.comparisons.select_related("left_item", "right_item").first()


def record_comparison(session, *, comparison_id, revision, left_id, right_id, winner, reason):
    fields = {
        "session_id": session.pk,
        "revision": revision,
        "left_item_id": left_id,
        "right_item_id": right_id,
        "winner": winner,
        "reason": reason,
    }
    with transaction.atomic():
        # Make the revision check a write so SQLite holds the lock through the insert.
        matches = SearchSession.objects.filter(pk=session.pk, revision=revision).update(
            revision=F("revision")
        )
        existing = ComparisonFeedback.objects.filter(pk=comparison_id).first()
        if existing:
            if all(getattr(existing, key) == value for key, value in fields.items()):
                return existing, False
            raise SearchSessionConflict
        if not matches:
            raise SearchSessionConflict

        session.refresh_from_db()
        items, _, _ = load_search(session)
        candidates = {item.code: item for item in items}
        left, right = candidates.get(left_id), candidates.get(right_id)
        if left is None or right is None or left.kind != right.kind:
            raise ValidationError({"pair": "現在の検索から同じ種類の音源を2件選んでください。"})
        if not all(
            local_audio_file(item, audio_license(item)["status"], verify_contents=True)
            for item in (left, right)
        ):
            raise ValidationError({"pair": "試聴できる音源を2件選んでください。"})
        return ComparisonFeedback.objects.create(pk=comparison_id, **fields), True
