from django.core.exceptions import ValidationError
from rest_framework import serializers

from .models import AudioItem, validate_evidence_url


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
