from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .comparisons import latest_comparison, record_comparison
from .listening import latest_tempo_feedback, rank_by_tempo, record_listening_feedback
from .models import SearchSession
from .recommendations import duration_reason, rank_with_feedback
from .serializers import (
    ComparisonInputSerializer,
    ListeningFeedbackInputSerializer,
    SearchSessionCreateSerializer,
    SearchSessionUpdateSerializer,
    serialize_comparison,
    serialize_listening_feedback,
    serialize_search_results,
)
from .session_use_cases import SearchSessionConflict, load_search, refine_search, start_search


def search_session_payload(session, results):
    comparison = latest_comparison(session)
    if comparison and comparison.revision != session.revision and duration_reason(comparison.reason) is not None:
        comparison = None
    items, match_reason, empty_reason = results
    tempo_feedback = latest_tempo_feedback(session, comparison)
    listening_ranking = feedback_ranking = None
    if tempo_feedback is not None:
        ranked, listening_ranking = rank_by_tempo(items, tempo_feedback)
    else:
        ranked, feedback_ranking = rank_with_feedback(items, comparison, session)
    history = list(session.listening_feedback.all()[:20])
    return {
        "session": {
            "id": str(session.pk),
            "kind": session.kind,
            "category": session.category,
            "revision": session.revision,
        },
        "latest_comparison": serialize_comparison(comparison),
        "feedback_ranking": feedback_ranking,
        "listening_ranking": listening_ranking,
        "listening_history": [serialize_listening_feedback(entry) for entry in reversed(history)],
        **serialize_search_results((ranked, match_reason, empty_reason)),
    }


def conflict_response():
    return Response(
        {"detail": "保存済みの探索条件を読み直してください。"},
        status=status.HTTP_409_CONFLICT,
    )


@never_cache
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@parser_classes([JSONParser])
@csrf_protect
def search_session_create(request):
    serializer = SearchSessionCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    filters = dict(serializer.validated_data)
    session_id = filters.pop("id")
    try:
        session, results, created = start_search(session_id, **filters)
    except SearchSessionConflict:
        return conflict_response()
    return Response(
        search_session_payload(session, results),
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@never_cache
@ensure_csrf_cookie
@api_view(["GET", "PATCH"])
@authentication_classes([])
@permission_classes([AllowAny])
@parser_classes([JSONParser])
@csrf_protect
def search_session_detail(request, session_id):
    session = get_object_or_404(SearchSession, pk=session_id)
    if request.method == "GET":
        return Response(search_session_payload(session, load_search(session)))

    serializer = SearchSessionUpdateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    changes = dict(serializer.validated_data)
    revision = changes.pop("revision")
    try:
        results = refine_search(session, revision, changes)
    except ValidationError as error:
        return Response(error.message_dict, status=status.HTTP_400_BAD_REQUEST)
    except SearchSessionConflict:
        return conflict_response()
    return Response(search_session_payload(session, results))


@never_cache
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@parser_classes([JSONParser])
@csrf_protect
def search_session_comparisons(request, session_id):
    session = get_object_or_404(SearchSession, pk=session_id)
    serializer = ComparisonInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        comparison, created = record_comparison(session, **serializer.validated_data)
    except ValidationError as error:
        return Response(error.message_dict, status=status.HTTP_400_BAD_REQUEST)
    except SearchSessionConflict:
        return conflict_response()
    return Response(
        serialize_comparison(comparison),
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@never_cache
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@parser_classes([JSONParser])
@csrf_protect
def search_session_listening_feedback(request, session_id):
    session = get_object_or_404(SearchSession, pk=session_id)
    serializer = ListeningFeedbackInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        entry, created = record_listening_feedback(session, **serializer.validated_data)
    except SearchSessionConflict:
        return conflict_response()
    session.refresh_from_db()
    return Response(
        {
            **search_session_payload(session, load_search(session)),
            "submitted_feedback": serialize_listening_feedback(entry),
        },
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )
