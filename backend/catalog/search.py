from django.core.exceptions import ValidationError

from .models import AUDIO_CATEGORIES_BY_KIND, AudioCategory, AudioItem


def active_audio_items():
    return AudioItem.objects.filter(is_active=True).select_related(
        "source", "license_evidence"
    )


def validate_search_combination(kind, category):
    if kind and category and category not in AUDIO_CATEGORIES_BY_KIND[kind]:
        raise ValidationError(
            {"category": "選択した音の種類に対応するカテゴリーを指定してください。"}
        )


def search_audio_items(*, kind=None, category=None):
    """Return the ordered candidates and the reason for a match or an empty list."""
    items = active_audio_items()
    match_reason = None
    if kind:
        items = items.filter(kind=kind)
        match_reason = {
            "code": "kind_match",
            "label": f"音の種類「{AudioItem.Kind(kind).label}」に一致",
        }
    if category:
        items = items.filter(category=category)
        match_reason = {
            "code": "category_match",
            "label": f"カテゴリー「{AudioCategory(category).label}」に一致",
        }

    items = list(items.order_by("code"))
    if items:
        return items, match_reason, None
    return items, None, "no_matches" if kind or category else "catalog_empty"


def search_categories():
    return [
        {"code": category.value, "label": category.label, "kind": kind}
        for kind, categories in AUDIO_CATEGORIES_BY_KIND.items()
        for category in categories
    ]
