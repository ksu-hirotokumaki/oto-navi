from unicodedata import normalize

from .clarification import option, plan_search, question
from .models import AudioItem
from .ollama import ModelUnavailable, suggest_category
from .search import search_categories


KIND_CONTEXT = {
    AudioItem.Kind.BGM: ("木琴", "マリンバ", "シロフォン", "ピアノ", "鍵盤", "演奏", "伴奏"),
    AudioItem.Kind.SOUND_EFFECT: (
        "画面", "アプリ", "ボタン", "クリック", "タップ", "押す", "操作",
        "拾", "入手", "取得", "手に入", "アイテム", "宝箱", "コイン",
    ),
}
NO_SUGGESTION = "AIの提案に使えるカテゴリーを一つに絞れませんでした。"


def plan_agent_search(*, kind="", category="", preference="", use_model=False):
    decision = plan_search(kind=kind, category=category, preference=preference)
    if not use_model:
        return decision

    # Every model request, including fallback, ends at a choice without writing a session.
    if decision["action"] == "search":
        decision = question(
            "confirm_filters", "検索に使う条件を確認してください。",
            [option("表示中の条件で検索", **decision["filters"])], decision["notice"],
        )

    categories = {entry["code"]: entry for entry in search_categories()}
    if not preference or any(preference == entry["label"] for entry in categories.values()):
        return decision | {"agent_message": "表示された選択肢から検索条件を確認できます。"}

    # A sound-use cue corroborates the kind. The model still chooses the category.
    normalized = normalize("NFKC", preference).casefold()
    relevant_kinds = {
        candidate_kind for candidate_kind, terms in KIND_CONTEXT.items()
        if any(term in normalized for term in terms)
    }
    mentioned_categories = sum(entry["label"] in normalized for entry in categories.values())
    if not relevant_kinds or mentioned_categories > 1:
        return decision | {"agent_message": NO_SUGGESTION}

    try:
        suggested_code = suggest_category(preference, categories)
    except ModelUnavailable:
        return decision | {
            "agent_message": "AIの提案を利用できません。下の選択肢から検索を続けられます。",
        }
    if suggested_code is None or categories[suggested_code]["kind"] not in relevant_kinds:
        return decision | {"agent_message": NO_SUGGESTION}

    suggested = categories[suggested_code]
    matches_kind = not kind or kind == suggested["kind"]
    matches_category = not category or category == suggested["code"]
    message = "AIが入力から検索条件を提案しました。適用すると検索します。"
    if not matches_kind or not matches_category:
        message = "AIの提案は選んだ条件と異なります。適用すると検索条件が変わります。"
        current = option("現在の条件で検索", kind, category)
        if not any(choice["filters"] == current["filters"] for choice in decision["options"]):
            decision["options"] = [current, *decision["options"]]

    label = f"{AudioItem.Kind(suggested['kind']).label}・{suggested['label']}"
    return decision | {
        "agent_message": message,
        "suggestion": option(label, suggested["kind"], suggested["code"]),
    }
