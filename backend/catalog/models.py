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
    kind = models.CharField(max_length=3, choices=Kind.choices)
    category = models.CharField(max_length=16, choices=AudioCategory.choices, blank=True)
    title = models.CharField(max_length=200)
    creator = models.CharField(max_length=100, blank=True)
    source_url = models.URLField(max_length=500, validators=[validate_evidence_url])
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["bgm", "sfx"]),
                name="audio_item_known_kind",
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
