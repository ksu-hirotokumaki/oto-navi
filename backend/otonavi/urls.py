from django.urls import path

from catalog.views import audio_list

from .views import health


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/audio-items/", audio_list, name="audio_list"),
]
