from django.core.exceptions import ValidationError

from .agent_responses import (
    TIMEOUT_SECONDS,
    InvalidResponse,
    ResponsesClient,
    ResponsesRateLimited,
    ResponsesUnavailable,
    parse_decision,
    request_for_decision,
)
from .models import AUDIO_CATEGORIES_BY_KIND
from .search import search_audio_items, validate_search_combination


QUESTIONS = {
    "kind": "BGMと効果音のどちらを探していますか？",
    "category": "どのカテゴリーの音を探していますか？",
    "usage": "どんな場面で使う音を探していますか？",
}
CHANGE_QUESTION = "選択済みの検索条件を変更しますか？"
MANUAL_MESSAGE = "現在の条件を使って手動検索を続けられます。"


def _ask(filters, question):
    return {"action": "ask", "filters": filters, "question": question}


def _fallback(filters, reason):
    return {"action": "fallback", "filters": filters, "reason": reason, "message": MANUAL_MESSAGE}


def _kind_for_category(category):
    return next(
        (kind for kind, categories in AUDIO_CATEGORIES_BY_KIND.items() if category in categories),
        "",
    )


def _question_for_dimension(filters, dimension):
    # A confirmed category also determines a kind, even when kind was omitted.
    if filters.get(dimension) or (dimension == "kind" and filters["category"]):
        dimension = "usage"
    return _ask(filters, QUESTIONS[dimension])


def _execute_search(filters, proposed):
    try:
        validate_search_combination(proposed["kind"], proposed["category"])
    except ValidationError:
        return _fallback(filters, "invalid_response")

    if any(value and proposed[key] not in (None, value) for key, value in filters.items()):
        return _ask(filters, CHANGE_QUESTION)

    resolved = {key: value or proposed[key] or "" for key, value in filters.items()}
    if not any(resolved.values()):
        return _ask(filters, QUESTIONS["kind"])
    try:
        validate_search_combination(resolved["kind"], resolved["category"])
    except ValidationError:
        return _ask(filters, CHANGE_QUESTION)
    if not resolved["kind"]:
        resolved["kind"] = _kind_for_category(resolved["category"])

    return {"action": "search", "filters": resolved, "results": search_audio_items(**resolved)}


def run_exploration_agent(*, preference, kind="", category="", follow_up=None, client: ResponsesClient | None = None):
    filters = {"kind": kind, "category": category}
    if client is None:
        return _fallback(filters, "unavailable")

    try:
        response = client.create_response(
            request=request_for_decision(preference, filters, follow_up=follow_up), timeout=TIMEOUT_SECONDS,
        )
        name, arguments = parse_decision(response)
    except ResponsesRateLimited:
        return _fallback(filters, "rate_limited")
    except TimeoutError:
        return _fallback(filters, "timeout")
    except (ResponsesUnavailable, OSError):
        return _fallback(filters, "unavailable")
    except (InvalidResponse, UnicodeError):
        return _fallback(filters, "invalid_response")

    if name == "ask_clarification":
        return _question_for_dimension(filters, arguments["dimension"])
    return _execute_search(filters, arguments)
