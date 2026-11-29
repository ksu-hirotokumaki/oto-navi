from django.urls import path

from catalog.views import audio_list, audio_search

from .views import health


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/audio-items/", audio_list, name="audio_list"),
    path("api/audio-search/", audio_search, name="audio_search"),
]
