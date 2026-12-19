from dataclasses import dataclass
from datetime import date
import re
from urllib.parse import unquote, urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import validate_slug
from django.db import DatabaseError, transaction
from django.db.models import Q

from .models import (
    AUDIO_CATEGORIES_BY_KIND,
    AudioCategory,
    AudioItem,
    LicenseEvidence,
    Source,
    validate_evidence_url,
)


MAX_TAGS = 20
MAX_TAG_LENGTH = 50
AUDIO_FILE_EXTENSION = re.compile(r"\.(?:wav|mp3|ogg|flac|m4a)(?=$|[/;])", re.IGNORECASE)


class CatalogImportError(ValueError):
    def __init__(self, path, message):
        self.path = path
        self.message = message
        super().__init__(f"{path}: {message}")


@dataclass(frozen=True)
class SourceSpec:
    code: str
    name: str


@dataclass(frozen=True)
class LicenseSpec:
    name: str
    license_url: str
    terms_url: str
    checked_at: date


@dataclass(frozen=True)
class ItemSpec:
    code: str
    source: str
    external_id: str
    kind: str
    category: str
    title: str
    creator: str
    source_url: str
    tags: tuple[str, ...]
    description: str
    license: LicenseSpec | None


@dataclass(frozen=True)
class CatalogSpec:
    sources: tuple[SourceSpec, ...]
    items: tuple[ItemSpec, ...]


@dataclass(frozen=True)
class ImportSummary:
    sources_created: int
    sources_matched: int
    items_created: int
    items_matched: int


def _mapping(value, path):
    if type(value) is not dict:
        raise CatalogImportError(path, "オブジェクトを指定してください。")
    return value


def _list(value, path):
    if type(value) is not list:
        raise CatalogImportError(path, "配列を指定してください。")
    return value


def _fields(value, path, *, required, optional=()):
    data = _mapping(value, path)
    allowed = set(required) | set(optional)
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise CatalogImportError(f"{path}.{unknown[0]}", "未知の項目です。")
    missing = sorted(set(required) - set(data))
    if missing:
        raise CatalogImportError(f"{path}.{missing[0]}", "必須項目がありません。")
    return data


def _string(value, path, *, max_length, allow_blank=False):
    if type(value) is not str:
        raise CatalogImportError(path, "文字列を指定してください。")
    if not allow_blank and not value.strip():
        raise CatalogImportError(path, "空欄にはできません。")
    if len(value) > max_length:
        raise CatalogImportError(path, f"{max_length}文字以内で指定してください。")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise CatalogImportError(path, "単独のサロゲートは指定できません。") from error
    return value


def _slug(value, path, *, max_length=32):
    value = _string(value, path, max_length=max_length)
    try:
        validate_slug(value)
    except ValidationError as error:
        raise CatalogImportError(path, "英数字、ハイフン、アンダースコアで指定してください。") from error
    return value


def _url(value, path):
    value = _string(value, path, max_length=500)
    try:
        validate_evidence_url(value)
    except ValidationError as error:
        raise CatalogImportError(path, "HTTPS URLを指定してください。") from error
    return value


def _source_page_url(value, path):
    value = _url(value, path)
    if AUDIO_FILE_EXTENSION.search(unquote(urlsplit(value).path)):
        raise CatalogImportError(
            path, "音声ファイルへの直リンクは使えません。HTTPSの素材ページを指定してください。"
        )
    return value


def _license(value, path):
    if value is None:
        return None
    data = _fields(
        value,
        path,
        required={"name", "license_url", "terms_url", "checked_at"},
    )
    checked_at_text = _string(data["checked_at"], f"{path}.checked_at", max_length=10)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", checked_at_text):
        raise CatalogImportError(f"{path}.checked_at", "ISO日付（YYYY-MM-DD）を指定してください。")
    try:
        checked_at = date.fromisoformat(checked_at_text)
    except ValueError as error:
        raise CatalogImportError(
            f"{path}.checked_at", "実在するISO日付（YYYY-MM-DD）を指定してください。"
        ) from error
    return LicenseSpec(
        name=_string(data["name"], f"{path}.name", max_length=100),
        license_url=_url(data["license_url"], f"{path}.license_url"),
        terms_url=_url(data["terms_url"], f"{path}.terms_url"),
        checked_at=checked_at,
    )


def _source(value, index):
    path = f"sources[{index}]"
    data = _fields(value, path, required={"code", "name"})
    return SourceSpec(
        code=_slug(data["code"], f"{path}.code"),
        name=_string(data["name"], f"{path}.name", max_length=100),
    )


def _item(value, index):
    path = f"items[{index}]"
    data = _fields(
        value,
        path,
        required={
            "code", "source", "external_id", "kind", "title", "creator", "source_url",
            "license",
        },
        optional={"category", "tags", "description"},
    )
    kind = _string(data["kind"], f"{path}.kind", max_length=3)
    if kind not in AudioItem.Kind.values:
        raise CatalogImportError(f"{path}.kind", "bgm または sfx を指定してください。")

    category = _string(
        data.get("category", ""), f"{path}.category", max_length=16, allow_blank=True
    )
    if category and category not in AudioCategory.values:
        raise CatalogImportError(f"{path}.category", "登録済みのカテゴリーを指定してください。")
    if category and category not in AUDIO_CATEGORIES_BY_KIND[kind]:
        raise CatalogImportError(f"{path}.category", "音の種類に対応するカテゴリーを指定してください。")

    tags_data = _list(data.get("tags", []), f"{path}.tags")
    if len(tags_data) > MAX_TAGS:
        raise CatalogImportError(f"{path}.tags", f"{MAX_TAGS}件以内で指定してください。")
    tags = tuple(
        _string(tag, f"{path}.tags[{tag_index}]", max_length=MAX_TAG_LENGTH)
        for tag_index, tag in enumerate(tags_data)
    )
    if len(set(tags)) != len(tags):
        raise CatalogImportError(f"{path}.tags", "同じタグを重複して指定できません。")

    return ItemSpec(
        code=_slug(data["code"], f"{path}.code"),
        source=_slug(data["source"], f"{path}.source"),
        external_id=_string(data["external_id"], f"{path}.external_id", max_length=200),
        kind=kind,
        category=category,
        title=_string(data["title"], f"{path}.title", max_length=200),
        creator=_string(data["creator"], f"{path}.creator", max_length=100),
        source_url=_source_page_url(data["source_url"], f"{path}.source_url"),
        tags=tags,
        description=_string(
            data.get("description", ""), f"{path}.description", max_length=2000, allow_blank=True
        ),
        license=_license(data["license"], f"{path}.license"),
    )


def validate_catalog(document):
    root = _fields(document, "$", required={"version", "sources", "items"})
    if type(root["version"]) is not int or root["version"] != 1:
        raise CatalogImportError("$.version", "整数の 1 を指定してください。")

    sources = tuple(
        _source(value, index) for index, value in enumerate(_list(root["sources"], "$.sources"))
    )
    items = tuple(
        _item(value, index) for index, value in enumerate(_list(root["items"], "$.items"))
    )

    source_codes = set()
    for index, source in enumerate(sources):
        if source.code in source_codes:
            raise CatalogImportError(f"sources[{index}].code", "入力内で配布元コードが重複しています。")
        source_codes.add(source.code)

    item_codes = set()
    external_ids = set()
    for index, item in enumerate(items):
        if item.source not in source_codes:
            raise CatalogImportError(f"items[{index}].source", "sources にない配布元です。")
        if item.code in item_codes:
            raise CatalogImportError(f"items[{index}].code", "入力内で素材コードが重複しています。")
        pair = (item.source, item.external_id)
        if pair in external_ids:
            raise CatalogImportError(
                f"items[{index}].external_id", "同じ配布元内で外部IDが重複しています。"
            )
        item_codes.add(item.code)
        external_ids.add(pair)

    return CatalogSpec(sources=sources, items=items)


def _item_differences(current, expected):
    differences = []
    for field, value in (
        ("source", expected.source),
        ("external_id", expected.external_id),
        ("kind", expected.kind),
        ("category", expected.category),
        ("title", expected.title),
        ("creator", expected.creator),
        ("source_url", expected.source_url),
        ("tags", list(expected.tags)),
        ("description", expected.description),
    ):
        current_value = current.source_id if field == "source" else getattr(current, field)
        if current_value != value:
            differences.append(field)

    evidence = getattr(current, "license_evidence", None)
    if expected.license is not None:
        if evidence is None:
            differences.append("license")
        else:
            for field in ("name", "license_url", "terms_url", "checked_at"):
                if getattr(evidence, field) != getattr(expected.license, field):
                    differences.append(f"license.{field}")
    return differences


def _import_validated_catalog(catalog, *, dry_run):
    source_codes = [source.code for source in catalog.sources]
    item_codes = [item.code for item in catalog.items]
    external_ids = [item.external_id for item in catalog.items]

    existing_sources = {
        source.pk: source
        for source in Source.objects.select_for_update().filter(pk__in=source_codes)
    }
    new_sources = []
    for index, source in enumerate(catalog.sources):
        current = existing_sources.get(source.code)
        if current is None:
            new_sources.append(source)
        elif current.name != source.name:
            raise CatalogImportError(
                f"sources[{index}].name", "既存の配布元コードに別の名前が登録されています。"
            )

    candidates = list(
        AudioItem.objects.select_for_update()
        .select_related("license_evidence")
        .filter(
            Q(pk__in=item_codes)
            | Q(source_id__in=source_codes, external_id__in=external_ids)
        )
    )
    by_code = {item.pk: item for item in candidates}
    by_external_id = {
        (item.source_id, item.external_id): item
        for item in candidates
        if item.external_id is not None
    }

    new_items = []
    matched_items = 0
    for index, item in enumerate(catalog.items):
        current_by_code = by_code.get(item.code)
        current_by_external_id = by_external_id.get((item.source, item.external_id))
        if current_by_code is not None and current_by_external_id is not None:
            if current_by_code.pk != current_by_external_id.pk:
                raise CatalogImportError(
                    f"items[{index}].code",
                    "素材コードと配布元内の外部IDが別々の既存素材を指しています。",
                )
            differences = _item_differences(current_by_code, item)
            if differences:
                raise CatalogImportError(
                    f"items[{index}].{differences[0]}", "既存素材の登録内容と一致しません。"
                )
            matched_items += 1
        elif current_by_code is not None:
            raise CatalogImportError(f"items[{index}].code", "既存の素材コードと衝突しています。")
        elif current_by_external_id is not None:
            raise CatalogImportError(
                f"items[{index}].external_id", "同じ配布元内の外部IDが別の素材コードで登録済みです。"
            )
        else:
            new_items.append(item)

    if not dry_run:
        Source.objects.bulk_create(
            [Source(code=source.code, name=source.name) for source in new_sources]
        )
        AudioItem.objects.bulk_create(
            [
                AudioItem(
                    code=item.code,
                    source_id=item.source,
                    external_id=item.external_id,
                    kind=item.kind,
                    category=item.category,
                    title=item.title,
                    creator=item.creator,
                    source_url=item.source_url,
                    tags=list(item.tags),
                    description=item.description,
                )
                for item in new_items
            ]
        )
        LicenseEvidence.objects.bulk_create(
            [
                LicenseEvidence(
                    item_id=item.code,
                    name=item.license.name,
                    license_url=item.license.license_url,
                    terms_url=item.license.terms_url,
                    checked_at=item.license.checked_at,
                )
                for item in new_items
                if item.license is not None
            ]
        )

    return ImportSummary(
        sources_created=len(new_sources),
        sources_matched=len(catalog.sources) - len(new_sources),
        items_created=len(new_items),
        items_matched=matched_items,
    )


def import_catalog(document, *, dry_run=False):
    catalog = validate_catalog(document)
    try:
        with transaction.atomic():
            return _import_validated_catalog(catalog, dry_run=dry_run)
    except CatalogImportError:
        raise
    except DatabaseError as error:
        raise CatalogImportError("database", "DB競合または保存エラーのため全件を取り消しました。") from error
