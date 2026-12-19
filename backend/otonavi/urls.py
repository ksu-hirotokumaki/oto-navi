from django.urls import path

from catalog.exploration_agent_views import search_agent

from catalog.session_views import (
    search_session_comparisons,
    search_session_create,
    search_session_detail,
    search_session_listening_feedback,
)
from catalog.views import audio_list, audio_preview, audio_search, search_clarification

from .views import health


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/audio-items/", audio_list, name="audio_list"),
    path("api/audio-items/<slug:code>/preview/", audio_preview, name="audio_preview"),
    path("api/audio-search/", audio_search, name="audio_search"),
    path("api/search-agent/", search_agent, name="search_agent"),
    path("api/search-clarification/", search_clarification, name="search_clarification"),
    path("api/search-sessions/", search_session_create, name="search_session_create"),
    path(
        "api/search-sessions/<uuid:session_id>/",
        search_session_detail,
        name="search_session_detail",
    ),
    path(
        "api/search-sessions/<uuid:session_id>/comparisons/",
        search_session_comparisons,
        name="search_session_comparisons",
    ),
    path(
        "api/search-sessions/<uuid:session_id>/listening-feedback/",
        search_session_listening_feedback,
        name="search_session_listening_feedback",
    ),
]
