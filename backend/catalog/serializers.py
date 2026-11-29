from django.core.exceptions import ValidationError
from django.urls import reverse
from rest_framework import serializers

from .local_audio import is_original_demo, local_audio_file
from .models import AudioCategory, AudioItem, validate_evidence_url
from .search import search_categories, validate_search_combination


def safe_public_url(value):
    try:
        validate_evidence_url(value)
    except ValidationError:
        # Imported data may bypass Django's model validators.
        return None
    return value


class AudioItemSerializer(serializers.ModelSerializer):
    source = serializers.CharField(source="source.name", read_only=True)
    source_url = serializers.SerializerMethodField()
    license = serializers.SerializerMethodField()

    class Meta:
        model = AudioItem
        fields = ["code", "kind", "title", "creator", "source", "source_url", "license"]

    def get_source_url(self, item):
        return safe_public_url(item.source_url)

    def get_license(self, item):
        if is_original_demo(item) and self.get_source_url(item) and item.creator.strip():
            return {
                "status": "demo_only",
                "reason": "この授業デモ用に合成しました。外部利用の条件は要確認です。",
            }

        evidence = getattr(item, "license_evidence", None)
        if evidence is None:
            return {
                "status": "needs_review",
                "reason": "利用条件の確認記録がありません。",
            }

        terms_url = safe_public_url(evidence.terms_url)
        license_url = safe_public_url(evidence.license_url)
        if not all(
            (
                self.get_source_url(item),
                item.source.name.strip(),
                item.title.strip(),
                item.creator.strip(),
                evidence.name.strip(),
                terms_url,
                license_url,
                evidence.checked_at,
            )
        ):
            return {
                "status": "needs_review",
                "reason": "出典または利用条件の根拠が不足しています。",
            }

        return {
            "status": "verified",
            "name": evidence.name,
            "license_url": license_url,
            "terms_url": terms_url,
            "checked_at": evidence.checked_at.isoformat(),
            "credit": f"「{item.title}」／{item.creator}／{evidence.name}",
        }


class AudioSearchQuerySerializer(serializers.Serializer):
    kind = serializers.ChoiceField(
        choices=AudioItem.Kind.choices, required=False, allow_blank=True
    )
    category = serializers.ChoiceField(
        choices=AudioCategory.choices, required=False, allow_blank=True
    )

    def validate(self, attrs):
        validate_search_combination(attrs.get("kind"), attrs.get("category"))
        return attrs


class AudioSearchItemSerializer(AudioItemSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    preview_url = serializers.SerializerMethodField()

    class Meta(AudioItemSerializer.Meta):
        fields = [
            *AudioItemSerializer.Meta.fields, "category", "category_label", "preview_url",
        ]

    def get_preview_url(self, item):
        if local_audio_file(item, self.get_license(item)["status"]):
            return reverse("audio_preview", kwargs={"code": item.code})
        return None


def serialize_search_results(results):
    items, match_reason, empty_reason = results
    return {
        "items": AudioSearchItemSerializer(items, many=True).data,
        "match_reason": match_reason,
        "empty_reason": empty_reason,
        "categories": search_categories(),
    }


class SearchFilterInputSerializer(AudioSearchQuerySerializer):
    def validate(self, attrs):
        unknown = set(self.initial_data) - self.fields.keys()
        if unknown:
            raise serializers.ValidationError(
                {field: "未対応の項目です。" for field in sorted(unknown)}
            )
        return super().validate(attrs)


class SearchSessionCreateSerializer(SearchFilterInputSerializer):
    id = serializers.UUIDField()


class SearchSessionUpdateSerializer(SearchFilterInputSerializer):
    revision = serializers.IntegerField(min_value=1, max_value=2**31 - 1)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "kind" not in attrs and "category" not in attrs:
            raise serializers.ValidationError("変更する検索条件を指定してください。")
        return attrs


class SearchClarificationSerializer(SearchFilterInputSerializer):
    preference = serializers.CharField(required=False, allow_blank=True, max_length=200)
