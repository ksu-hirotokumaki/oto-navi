from .models import SearchSession
from .search import search_audio_items, validate_search_combination


class SearchSessionConflict(Exception):
    pass


def load_search(session):
    return search_audio_items(kind=session.kind, category=session.category)


def start_search(session_id, *, kind="", category=""):
    results = search_audio_items(kind=kind, category=category)
    session, created = SearchSession.objects.get_or_create(
        pk=session_id, defaults={"kind": kind, "category": category}
    )
    if not created and (session.revision, session.kind, session.category) != (1, kind, category):
        raise SearchSessionConflict
    return session, results, created


def refine_search(session, revision, changes):
    if session.revision != revision:
        raise SearchSessionConflict
    filters = {"kind": session.kind, "category": session.category} | changes
    validate_search_combination(**filters)
    results = search_audio_items(**filters)
    next_revision = revision + 1
    # SQLite compares the revision and writes both fields in a single statement.
    updated = SearchSession.objects.filter(pk=session.pk, revision=revision).update(
        **filters, revision=next_revision
    )
    if not updated:
        raise SearchSessionConflict
    session.kind = filters["kind"]
    session.category = filters["category"]
    session.revision = next_revision
    return results
