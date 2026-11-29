from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .search import active_audio_items, search_audio_items
from .serializers import (
    AudioItemSerializer,
    AudioSearchQuerySerializer,
    serialize_search_results,
)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def audio_list(_request):
    items = active_audio_items()
    return Response(AudioItemSerializer(items, many=True).data)


@ensure_csrf_cookie
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def audio_search(request):
    query = AudioSearchQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    results = search_audio_items(**query.validated_data)
    return Response(serialize_search_results(results))
