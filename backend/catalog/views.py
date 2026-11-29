from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import AudioItem
from .serializers import AudioItemSerializer


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def audio_list(_request):
    items = AudioItem.objects.filter(is_active=True).select_related(
        "source", "license_evidence"
    )
    return Response(AudioItemSerializer(items, many=True).data)
