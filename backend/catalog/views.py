from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .search import active_audio_items, search_audio_items, search_categories
from .serializers import (
    AudioItemSerializer,
    AudioSearchItemSerializer,
    AudioSearchQuerySerializer,
)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def audio_list(_request):
    items = active_audio_items()
    return Response(AudioItemSerializer(items, many=True).data)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def audio_search(request):
    query = AudioSearchQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    items, match_reason, empty_reason = search_audio_items(**query.validated_data)
    return Response(
        {
            "items": AudioSearchItemSerializer(items, many=True).data,
            "match_reason": match_reason,
            "empty_reason": empty_reason,
            "categories": search_categories(),
        }
    )
