from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_safe
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .license import audio_license
from .local_audio import local_audio_file
from .search import active_audio_items, search_audio_items
from .search_agent import plan_agent_search
from .serializers import (
    AudioItemSerializer,
    AudioSearchQuerySerializer,
    SearchClarificationSerializer,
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


@never_cache
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@parser_classes([JSONParser])
@csrf_protect
def search_clarification(request):
    serializer = SearchClarificationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    return Response(plan_agent_search(**serializer.validated_data))


@never_cache
@require_safe
def audio_preview(_request, code):
    item = get_object_or_404(active_audio_items(), pk=code)
    license_status = audio_license(item)["status"]
    preview = local_audio_file(item, license_status)
    if preview is None:
        raise Http404
    path, content_type = preview
    try:
        audio_file = path.open("rb")
    except (FileNotFoundError, PermissionError) as error:
        raise Http404 from error
    return FileResponse(audio_file, content_type=content_type)
