import re
from unicodedata import normalize

from .duration_evidence import verified_durations
from .license import audio_license
from .local_audio import local_audio_file
from .models import AudioCategory, AudioItem, ComparisonFeedback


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
DURATION_PROMPT = re.compile(r"([ab])の(?:方|ほう)が短い(?:ので|から)[、,]?好み(?:です)?[。.!]?")
TAIL_LENGTH = re.compile(
    r"(?P<shared>(?:再生時間|音の長さ)(?:[とや][、,]?|[、,]))?"
    r"(?:余韻|残響|リバーブ|(?:響き|音)が残る時間)(?:(?:が|は|の|を)[、,]?)?"
    r"(?:もう少し|少し|もっと)?短(?:い|く|め|さ|かった)"
    r"|短(?:い|めの)(?:余韻|残響|リバーブ|(?:響き|音)が残る)"
)
SHORTNESS = re.compile(r"短(?:い|く|め|さ|かった)")


def kept_order(code, explanation):
    return {"status": "kept", "code": code, "message": explanation + "候補は通常の順番です。"}


def duration_reason(reason):
    compact = "".join(normalize("NFKC", reason).casefold().split())
    # Only remove shortness that describes tail alone.
    remaining = TAIL_LENGTH.sub(lambda match: match[0] if match["shared"] else "", compact)
    if SHORTNESS.search(remaining):
        return compact
    return None


def rank_by_duration(items, session, comparison, pair, reason, other_axes):
    if other_axes:
        return items, kept_order("duration_multiple_axes", "再生時間とほかの比較軸が混ざっています。")
    match = DURATION_PROMPT.fullmatch(reason)
    if match is None:
        return items, kept_order(
            "duration_reason_not_supported", "再生時間の比較理由は「Aの方が短いので好み」などと指定してください。",
        )
    if match[1] != comparison.winner:
        return items, kept_order("duration_winner_mismatch", "選んだ音源と比較理由のA/Bが一致しません。")
    if (session.kind, session.category) != (AudioItem.Kind.SOUND_EFFECT, AudioCategory.BUTTON):
        return items, kept_order("duration_category_not_supported", "再生時間の比較は効果音・ボタン操作で使えます。")

    selected, other = pair if comparison.winner == ComparisonFeedback.Winner.LEFT else pair[::-1]
    durations = verified_durations(items)
    if selected.code not in durations or other.code not in durations:
        return items, kept_order(
            "duration_unavailable", "比較した2件の再生時間の根拠か試聴ファイルを確認できません。",
        )
    target = durations[selected.code]
    if target >= durations[other.code]:
        return items, kept_order(
            "duration_not_shorter", "選んだ音源は実測上、比較相手より短くありません。",
        )

    distances = {code: abs(value - target) for code, value in durations.items()}
    ranked = sorted(items, key=lambda item: (item.code != selected.code, distances.get(item.code, float("inf"))))
    reasons = {
        code: f"配布OGGの実測 {value} ms（選んだ音源との差 {distances[code]} ms）"
        for code, value in durations.items()
    }
    reasons[selected.code] = f"比較で選んだ音源の配布OGGを実測 {target} ms"
    return ranked, {
        "status": "applied",
        "axis": "duration",
        "message": f"比較で選んだ「{selected.title}」の再生時間（実測 {target} ms）に近い順に表示しました。",
        "reasons": reasons,
    }


def rank_with_feedback(items, comparison, session):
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
    duration = duration_reason(comparison.reason)
    if duration is not None:
        return rank_by_duration(items, session, comparison, pair, duration, axes)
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
