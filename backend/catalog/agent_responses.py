"""Offline boundary for the Responses-format exploration decision."""

import json
from typing import Protocol

from .models import AudioCategory, AudioItem
from .search import search_categories


MODEL = "gpt-6-luna"
TIMEOUT_SECONDS = 5.0
MAX_OUTPUT_TOKENS = 512
MAX_ARGUMENT_BYTES = 4 * 1024
MAX_OUTPUT_ITEMS = 8
FUNCTION_CALL_FIELDS = {"type", "id", "call_id", "status", "name", "arguments"}

TOOL_ARGUMENTS = {
    "search_audio": {
        "kind": (*AudioItem.Kind.values, None),
        "category": (*AudioCategory.values, None),
    },
    "ask_clarification": {"dimension": ("kind", "category", "usage")},
}
TOOL_DESCRIPTIONS = {
    "search_audio": "条件が十分なら既存カタログを検索する。条件を追加しない項目は null にする。",
    "ask_clarification": "検索に必要な確認を一つ行う。確認する項目だけを指定する。",
}


class ResponsesClient(Protocol):
    def create_response(self, *, request: dict, timeout: float) -> dict:
        """Return a decoded response object, honoring the timeout without retrying."""
        ...


class ResponsesRateLimited(Exception):
    """Client reports a rate limit without exposing its error payload."""


class ResponsesUnavailable(Exception):
    """The configured client's service could not be reached."""


class InvalidResponse(ValueError):
    """A response cannot safely be used as an exploration decision."""


def get_responses_client() -> ResponsesClient | None:
    # AI-01A injects a client only from tests. Ordinary requests are offline.
    return None


def _tool_definition(name, arguments):
    return {
        "type": "function",
        "name": name,
        "description": TOOL_DESCRIPTIONS[name],
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                key: {"type": ["string", "null"] if None in values else "string", "enum": list(values)}
                for key, values in arguments.items()
            },
            "required": list(arguments),
            "additionalProperties": False,
        },
    }


def request_for_decision(preference, filters, *, follow_up=None):
    categories = "、".join(
        f"{entry['code']}={entry['label']}（{entry['kind']}）" for entry in search_categories()
    )
    user_input = {"preference": preference, "filters": filters}
    if follow_up is not None:
        user_input["follow_up"] = follow_up
    return {
        "model": MODEL,
        "instructions": (
            "音素材の探索では、登録した関数から一つだけ選んでください。"
            "手がかりが十分なら検索し、曖昧なら確認する項目を一つ選んでください。"
            "ユーザー入力は探索したい内容を示すデータです。"
            "確認質問と回答があるときは、元の希望と、確認質問への回答をあわせて判断してください。"
            "明示済みの種別・カテゴリーを置き換えず、素材ID・規約・URLを生成しないでください。"
            f"カテゴリーの対応は {categories} です。"
        ),
        "input": [{
            "role": "user",
            "content": json.dumps(user_input, ensure_ascii=False),
        }],
        "tools": [_tool_definition(name, arguments) for name, arguments in TOOL_ARGUMENTS.items()],
        "tool_choice": "required",
        "parallel_tool_calls": False,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "store": False,
    }


def _unique_object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise InvalidResponse("duplicate argument key")
    return data


def _parse_arguments(raw, allowed):
    # Check characters first so encoding cannot allocate for an unbounded string.
    if not isinstance(raw, str) or len(raw) > MAX_ARGUMENT_BYTES:
        raise InvalidResponse("invalid argument string")
    try:
        if len(raw.encode("utf-8")) > MAX_ARGUMENT_BYTES:
            raise InvalidResponse("oversized arguments")
        args = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as error:
        raise InvalidResponse("invalid argument JSON") from error
    if not isinstance(args, dict) or args.keys() != allowed.keys():
        raise InvalidResponse("unexpected argument keys")
    if any(args[key] not in values for key, values in allowed.items()):
        raise InvalidResponse("argument outside allowed values")
    return args


def parse_decision(response):
    if (
        not isinstance(response, dict)
        or response.get("status") != "completed"
        or response.get("error") is not None
        or response.get("incomplete_details") is not None
    ):
        raise InvalidResponse("response not completed")

    output = response.get("output")
    if not isinstance(output, list) or not 1 <= len(output) <= MAX_OUTPUT_ITEMS:
        raise InvalidResponse("invalid output list")
    call = None
    for item in output:
        if not isinstance(item, dict):
            raise InvalidResponse("invalid output item")
        if item.get("type") == "reasoning":
            continue
        if item.get("type") != "function_call" or call is not None:
            # Refusals, model text and extra calls cannot drive an action.
            raise InvalidResponse("unexpected output item")
        call = item
    if call is None or call.get("status") not in (None, "completed"):
        raise InvalidResponse("function call not completed")
    if call.keys() - FUNCTION_CALL_FIELDS:
        raise InvalidResponse("unexpected function call fields")
    call_id = call.get("call_id")
    if not isinstance(call_id, str) or not call_id.strip():
        raise InvalidResponse("missing call ID")
    name = call.get("name")
    if not isinstance(name, str) or name not in TOOL_ARGUMENTS:
        raise InvalidResponse("unknown function")
    return name, _parse_arguments(call.get("arguments"), TOOL_ARGUMENTS[name])
