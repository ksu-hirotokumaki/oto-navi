from re import fullmatch
from unicodedata import normalize

from django.db import transaction
from django.db.models import F

from .license import audio_license
from .local_audio import local_audio_file
from .models import AudioCategory, AudioItem, ListeningFeedback, SearchSession
from .recommendations import FEATURE_VALUES
from .session_use_cases import SearchSessionConflict, load_search


Outcome = ListeningFeedback.Outcome
TEMPO_REQUESTS = {
    Outcome.SLOWER: r"ゆっくり(?:に)?|遅め(?:に)?|(?:テンポを)?遅く|テンポを落として",
    Outcome.FASTER: r"速め(?:に)?|(?:テンポを)?速く",
}
REPLIES = {
    Outcome.SLOWER: "木琴BGMの条件で、公式BPMが小さい順に並べました。",
    Outcome.FASTER: "木琴BGMの条件で、公式BPMが大きい順に並べました。",
    Outcome.UNSUPPORTED: "この感想では条件を変えませんでした。「もう少しゆっくり」や「もう少し速く」を試せます。",
    Outcome.UNAVAILABLE: "テンポを確認済みで試聴できる木琴BGMが2件揃っていないため、条件を変えませんでした。",
}


def tempo_request(text):
    normalized = normalize("NFKC", text).rstrip("。.!?").strip()
    for outcome, phrases in TEMPO_REQUESTS.items():
        if fullmatch(rf"(?:もう少し|少し|もっと)?\s*(?:{phrases})(?:してください|して)?", normalized):
            return outcome
    return Outcome.UNSUPPORTED


def playable_tempos(items):
    tempos = {}
    for item in items:
        bpm = FEATURE_VALUES["tempo"].get((item.source_id, item.code))
        if bpm is not None and local_audio_file(item, audio_license(item)["status"]):
            tempos[item.code] = bpm
    return tempos


def record_listening_feedback(session, *, feedback_id, revision, text):
    with transaction.atomic():
        # Hold the same SQLite write lock used for comparison records.
        matches = SearchSession.objects.filter(pk=session.pk, revision=revision).update(
            revision=F("revision")
        )
        existing = ListeningFeedback.objects.filter(pk=feedback_id).first()
        if existing:
            if (existing.session_id, existing.revision, existing.text) == (session.pk, revision, text):
                return existing, False
            raise SearchSessionConflict
        if not matches:
            raise SearchSessionConflict

        session.refresh_from_db()
        outcome = tempo_request(text)
        if outcome in TEMPO_REQUESTS:
            if (session.kind, session.category) != (AudioItem.Kind.BGM, AudioCategory.WOOD_MALLET):
                outcome = Outcome.UNAVAILABLE
            else:
                items, _, _ = load_search(session)
                if len(playable_tempos(items)) < 2:
                    outcome = Outcome.UNAVAILABLE
        feedback = ListeningFeedback.objects.create(
            pk=feedback_id, session=session, revision=revision, text=text, outcome=outcome,
        )
        return feedback, True


def latest_tempo_feedback(session, comparison):
    active = session.listening_feedback.filter(revision=session.revision, outcome__in=TEMPO_REQUESTS)
    if comparison is not None:
        active = active.filter(created_at__gt=comparison.created_at)
    return active.first()


def rank_by_tempo(items, feedback):
    tempos = playable_tempos(items)
    if len(tempos) < 2:
        return items, {"message": REPLIES[Outcome.UNAVAILABLE]}

    direction = 1 if feedback.outcome == Outcome.SLOWER else -1
    sort_keys = {code: direction * bpm for code, bpm in tempos.items()}
    ranked = sorted(items, key=lambda item: sort_keys.get(item.code, float("inf")))
    return ranked, {
        "message": f"テンポの希望は「{feedback.get_outcome_display()}」です。{REPLIES[feedback.outcome]}",
        "reasons": {code: f"公式テンポは {bpm} BPM" for code, bpm in tempos.items()},
    }
