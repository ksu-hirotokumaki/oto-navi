from django.urls import reverse
from django.utils.functional import cached_property
from rest_framework import serializers

from .catalog_previews import load_catalog_preview_records
from .license import audio_license, safe_public_url
from .listening import REPLIES
from .local_audio import local_audio_file
from .models import AudioCategory, AudioItem, ComparisonFeedback
from .search import search_categories, validate_search_combination


class AudioItemSerializer(serializers.ModelSerializer):
    source = serializers.CharField(source="source.name", read_only=True)
    source_url = serializers.SerializerMethodField()
    license = serializers.SerializerMethodField()

    class Meta:
        model = AudioItem
        fields = [
            "code", "external_id", "kind", "title", "creator", "source", "source_url",
            "tags", "description", "license",
        ]

    def get_source_url(self, item):
        return safe_public_url(item.source_url)

    def get_license(self, item):
        return audio_license(item)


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

    @cached_property
    def catalog_preview_records(self):
        return load_catalog_preview_records()

    def get_preview_url(self, item):
        license_status = self.get_license(item)["status"]
        records = None
        if item.external_id is not None and license_status == "verified":
            records = self.catalog_preview_records
        if local_audio_file(item, license_status, catalog_records=records):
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
    use_model = serializers.BooleanField(default=False)


class ComparisonInputSerializer(serializers.Serializer):
    id = serializers.UUIDField(source="comparison_id")
    revision = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    left_id = serializers.SlugField(max_length=32)
    right_id = serializers.SlugField(max_length=32)
    winner = serializers.ChoiceField(choices=ComparisonFeedback.Winner.choices)
    reason = serializers.CharField(max_length=200)

    def validate(self, attrs):
        if attrs["left_id"] == attrs["right_id"]:
            raise serializers.ValidationError({"pair": "異なる音源を2件選んでください。"})
        return attrs


def serialize_comparison(comparison):
    if comparison is None:
        return None
    return {
        "id": str(comparison.pk),
        "left": {"code": comparison.left_item_id, "title": comparison.left_item.title},
        "right": {"code": comparison.right_item_id, "title": comparison.right_item.title},
        "winner": comparison.winner,
        "reason": comparison.reason,
    }


class ListeningFeedbackInputSerializer(serializers.Serializer):
    id = serializers.UUIDField(source="feedback_id")
    revision = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    text = serializers.CharField(max_length=200)

    def validate(self, attrs):
        unknown = set(self.initial_data) - self.fields.keys()
        if unknown:
            raise serializers.ValidationError(
                {field: "未対応の項目です。" for field in sorted(unknown)}
            )
        if not isinstance(self.initial_data["text"], str):
            raise serializers.ValidationError({"text": "感想を文字で入力してください。"})
        return attrs


def serialize_listening_feedback(entry):
    return {"id": str(entry.pk), "text": entry.text, "reply": REPLIES[entry.outcome]}
