from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .agent_responses import get_responses_client
from .exploration_agent import run_exploration_agent
from .serializers import SearchFilterInputSerializer, serialize_search_results


class AgentTextField(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class SearchAgentRequestSerializer(SearchFilterInputSerializer):
    preference = AgentTextField(max_length=200, error_messages={"invalid": "希望を文字で入力してください。"})
    follow_up = serializers.DictField(
        child=AgentTextField(max_length=200, error_messages={"invalid": "文字で入力してください。"}),
        required=False,
    )

    def validate_follow_up(self, value):
        if value.keys() != {"question", "answer"}:
            raise serializers.ValidationError("確認質問と回答を指定してください。")
        return value


@never_cache
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@parser_classes([JSONParser])
@csrf_protect
def search_agent(request):
    serializer = SearchAgentRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    decision = run_exploration_agent(
        **serializer.validated_data, client=get_responses_client(),
    )
    if decision["action"] == "search":
        decision["results"] = serialize_search_results(decision["results"])
    return Response(decision)
