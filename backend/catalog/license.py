from django.core.exceptions import ValidationError

from .local_audio import is_original_demo
from .models import validate_evidence_url


def safe_public_url(value):
    try:
        validate_evidence_url(value)
    except ValidationError:
        # Imported data may bypass Django's model validators.
        return None
    return value


def audio_license(item):
    source_url = safe_public_url(item.source_url)
    if is_original_demo(item) and source_url and item.creator.strip():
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
            source_url,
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
