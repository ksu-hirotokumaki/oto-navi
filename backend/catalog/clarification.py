from .models import AudioCategory, AudioItem
from .search import search_categories


UNAPPLIED_PREFERENCE = "自由文の希望は今回の絞り込み条件に反映されていません。"


def search_decision(filters, notice=""):
    return {"action": "search", "filters": filters, "notice": notice}


def question(code, prompt, options, notice=""):
    return {
        "action": "ask", "code": code, "prompt": prompt, "options": options, "notice": notice
    }


def option(label, kind="", category=""):
    return {"label": label, "filters": {"kind": kind, "category": category}}


def plan_search(*, kind="", category="", preference=""):
    filters = {"kind": kind, "category": category}
    preference = preference.strip()
    if not preference:
        return search_decision(filters)

    categories = search_categories()
    mentioned = next((item for item in categories if item["label"] == preference), None)
    if mentioned:
        if kind and kind != mentioned["kind"]:
            selected = AudioItem.Kind(kind).label
            if category:
                selected += "・" + AudioCategory(category).label
            return question(
                "kind_conflict",
                "選んだ音の種類と入力したカテゴリーが異なります。どちらで検索しますか？",
                [
                    option(selected + "で検索", kind, category),
                    option(mentioned["label"] + "で検索", mentioned["kind"], mentioned["code"]),
                ],
            )
        if category and category != mentioned["code"]:
            current = next(item for item in categories if item["code"] == category)
            return question(
                "category_conflict",
                "選んだカテゴリーと入力したカテゴリーが異なります。どちらで検索しますか？",
                [
                    option(current["label"] + "で検索", kind, category),
                    option(mentioned["label"] + "で検索", kind, mentioned["code"]),
                ],
            )
        return search_decision({"kind": kind, "category": mentioned["code"]})

    if category:
        return search_decision(filters, UNAPPLIED_PREFERENCE)
    if not kind:
        return question(
            "kind_needed",
            "BGMと効果音のどちらを探していますか？",
            [option(label, value) for value, label in AudioItem.Kind.choices],
            UNAPPLIED_PREFERENCE,
        )

    choices = [item for item in categories if item["kind"] == kind]
    names = "と".join(item["label"] for item in choices)
    return question(
        "category_needed",
        f"{names}なら、どちらがイメージに近いですか？",
        [option(item["label"], kind, item["code"]) for item in choices]
        + [option("どちらでもよい", kind)],
        UNAPPLIED_PREFERENCE,
    )
