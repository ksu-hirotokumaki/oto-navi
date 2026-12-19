from django.core.validators import URLValidator
from django.db import models
from django.db.models import Q


validate_evidence_url = URLValidator(schemes=["https"])


class AudioCategory(models.TextChoices):
    WOOD_MALLET = "wood_mallet", "木琴"
    POP_PIANO = "pop_piano", "ポップス・ピアノ"
    GAME_ITEM = "game_item", "アイテム取得"
    BUTTON = "button", "ボタン操作"


AUDIO_CATEGORIES_BY_KIND = {
    "bgm": (AudioCategory.WOOD_MALLET, AudioCategory.POP_PIANO),
    "sfx": (AudioCategory.GAME_ITEM, AudioCategory.BUTTON),
}


class Source(models.Model):
    code = models.SlugField(primary_key=True, max_length=32)
    name = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~Q(name=""), name="source_has_name"),
        ]


class AudioItem(models.Model):
    class Kind(models.TextChoices):
        BGM = "bgm", "BGM"
        SOUND_EFFECT = "sfx", "効果音"

    code = models.SlugField(primary_key=True, max_length=32)
    source = models.ForeignKey(Source, on_delete=models.PROTECT)
    external_id = models.CharField(max_length=200, null=True, blank=True)
    kind = models.CharField(max_length=3, choices=Kind.choices)
    category = models.CharField(max_length=16, choices=AudioCategory.choices, blank=True)
    title = models.CharField(max_length=200)
    creator = models.CharField(max_length=100, blank=True)
    source_url = models.URLField(max_length=500, validators=[validate_evidence_url])
    tags = models.JSONField(default=list, blank=True)
    description = models.TextField(max_length=2000, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["bgm", "sfx"]),
                name="audio_item_known_kind",
            ),
            models.CheckConstraint(
                condition=Q(external_id__isnull=True) | ~Q(external_id=""),
                name="audio_item_external_id_not_empty",
            ),
            models.CheckConstraint(
                condition=~Q(title="") & ~Q(source_url=""),
                name="audio_item_has_title_and_source",
            ),
            models.CheckConstraint(
                condition=(
                    Q(category="")
                    | Q(kind="bgm", category__in=AUDIO_CATEGORIES_BY_KIND["bgm"])
                    | Q(kind="sfx", category__in=AUDIO_CATEGORIES_BY_KIND["sfx"])
                ),
                name="audio_item_category_matches_kind",
            ),
            models.UniqueConstraint(
                fields=["source", "external_id"],
                condition=Q(external_id__isnull=False),
                name="audio_item_source_external_id_unique",
            ),
        ]


class LicenseEvidence(models.Model):
    item = models.OneToOneField(
        AudioItem,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="license_evidence",
    )
    name = models.CharField(max_length=100)
    license_url = models.URLField(max_length=500, validators=[validate_evidence_url])
    terms_url = models.URLField(max_length=500, validators=[validate_evidence_url])
    checked_at = models.DateField()


class SearchSession(models.Model):
    id = models.UUIDField(primary_key=True, editable=False)
    kind = models.CharField(max_length=3, choices=AudioItem.Kind.choices, blank=True)
    category = models.CharField(max_length=16, choices=AudioCategory.choices, blank=True)
    revision = models.PositiveIntegerField(default=1)


class ComparisonFeedback(models.Model):
    class Winner(models.TextChoices):
        LEFT = "a", "A"
        RIGHT = "b", "B"

    id = models.UUIDField(primary_key=True, editable=False)
    session = models.ForeignKey(SearchSession, on_delete=models.CASCADE, related_name="comparisons")
    revision = models.PositiveIntegerField()
    left_item = models.ForeignKey(AudioItem, on_delete=models.PROTECT, related_name="+")
    right_item = models.ForeignKey(AudioItem, on_delete=models.PROTECT, related_name="+")
    winner = models.CharField(max_length=1, choices=Winner.choices)
    reason = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(left_item=models.F("right_item")),
                name="comparison_distinct_items",
            ),
            models.CheckConstraint(
                condition=Q(winner__in=["a", "b"]) & ~Q(reason=""),
                name="comparison_has_choice_and_reason",
            ),
        ]


class ListeningFeedback(models.Model):
    class Outcome(models.TextChoices):
        SLOWER = "slower", "ゆっくり"
        FASTER = "faster", "速め"
        UNSUPPORTED = "unsupported", "未対応"
        UNAVAILABLE = "unavailable", "比較できない"

    id = models.UUIDField(primary_key=True, editable=False)
    session = models.ForeignKey(SearchSession, on_delete=models.CASCADE, related_name="listening_feedback")
    revision = models.PositiveIntegerField()
    text = models.CharField(max_length=200)
    outcome = models.CharField(max_length=16, choices=Outcome.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
