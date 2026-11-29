from unicodedata import normalize

from .license import audio_license
from .local_audio import local_audio_file
from .models import ComparisonFeedback


# Preserve the origin as well as the candidate code when applying measured attributes.
# See docs/research/demo-audio-candidates.md for the measurements and source.
FEATURE_VALUES = {
    "tempo": {("otologic", "B01"): 95, ("otologic", "B02"): 84},
    "tail": {
        ("otonavi-demo", "S05"): 0,
        ("otonavi-demo", "S06"): 10 ** (-35.58 / 20),
    },
}
AXES = {
    "tempo": ("テンポ", ("テンポ", "速さ", "速度", "bpm", "ゆっくり", "遅め", "速め")),
    "tail": ("余韻", ("余韻", "残響", "リバーブ", "響きが残", "音が残")),
}


def kept_order(code, explanation):
    return {"status": "kept", "code": code, "message": explanation + "候補は通常の順番です。"}


def rank_with_feedback(items, comparison):
    if comparison is None:
        return items, None

    by_code = {item.code: item for item in items}
    pair = (by_code.get(comparison.left_item_id), by_code.get(comparison.right_item_id))
    if any(item is None for item in pair):
        return items, kept_order(
            "pair_outside_results", "比較した2件が現在の検索結果に揃っていません。"
        )

    reason = normalize("NFKC", comparison.reason).casefold()
    axes = [
        axis for axis, (_, terms) in AXES.items() if any(term in reason for term in terms)
    ]
    if len(axes) != 1:
        return items, kept_order(
            "reason_not_supported", "理由からテンポか余韻のどちらか一つを特定できません。"
        )

    axis = axes[0]
    label = AXES[axis][0]
    values = {
        item.code: FEATURE_VALUES[axis].get((item.source_id, item.code)) for item in items
    }
    if not all(
        values[item.code] is not None and local_audio_file(item, audio_license(item)["status"])
        for item in pair
    ):
        return items, kept_order(
            "comparison_unavailable", f"比較した2件の試聴ファイルか{label}の確認値が不足しています。"
        )

    selected = pair[0] if comparison.winner == ComparisonFeedback.Winner.LEFT else pair[1]
    target = values[selected.code]
    distances = {code: abs(value - target) for code, value in values.items() if value is not None}
    # Equal distances retain the original order, with the selected candidate first.
    ranked = sorted(
        items,
        key=lambda item: (distances.get(item.code, float("inf")), item.code != selected.code),
    )
    reasons = {
        code: f"選んだ音と{label}を比較" for code in distances if code != selected.code
    }
    reasons[selected.code] = "比較で選んだ音源"
    return ranked, {
        "status": "applied",
        "axis": axis,
        "message": f"比較で選んだ「{selected.title}」の{label}に近い順に表示しました。",
        "reasons": reasons,
    }
