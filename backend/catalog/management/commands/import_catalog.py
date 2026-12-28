from dataclasses import dataclass
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from catalog.catalog_import import CatalogImportError, import_catalog


@dataclass(frozen=True)
class _DuplicateKey:
    name: str


def _decode_object(pairs):
    # The hook runs before enclosing arrays and objects have a known path.
    result = {}
    for key, value in pairs:
        if key in result:
            return _DuplicateKey(key)
        result[key] = value
    return result


def _reject_duplicate_keys(value, path="$"):
    if isinstance(value, _DuplicateKey):
        raise CatalogImportError(path, f"JSONキー {json.dumps(value.name)} が重複しています。")
    if isinstance(value, dict):
        for key, child in value.items():
            if key.isascii() and key.isidentifier():
                child_path = f"{path}.{key}"
            else:
                child_path = f"{path}[{json.dumps(key)}]"
            _reject_duplicate_keys(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _reject_duplicate_keys(child, f"{path}[{index}]")


class Command(BaseCommand):
    help = "UTF-8 JSONの音素材カタログを検証し、外部通信なしで取り込みます。"

    def add_arguments(self, parser):
        parser.add_argument("path", type=Path)
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="入力とDB衝突を検証し、保存せずに予定件数を表示します。",
        )

    def handle(self, *args, **options):
        path = options["path"]
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise CommandError(
                f"{path}: UTF-8として読めません（バイト位置 {error.start}）。"
            ) from error
        except OSError as error:
            raise CommandError(f"{path}: ファイルを読めません: {error}") from error

        try:
            document = json.loads(text, object_pairs_hook=_decode_object)
            _reject_duplicate_keys(document)
        except json.JSONDecodeError as error:
            raise CommandError(
                f"{path}:{error.lineno}:{error.colno}: JSONの形式が不正です: {error.msg}"
            ) from error
        except CatalogImportError as error:
            raise CommandError(f"{path}:{error}") from error
        except (ValueError, RecursionError) as error:
            raise CommandError(f"{path}: JSONの値または入れ子を処理できません: {error}") from error

        try:
            summary = import_catalog(document, dry_run=options["dry_run"])
        except CatalogImportError as error:
            raise CommandError(f"{path}:{error.path}: {error.message}") from error

        mode = "dry-run" if options["dry_run"] else "import"
        self.stdout.write(
            f"{mode}: sources new={summary.sources_created} matched={summary.sources_matched}; "
            f"items new={summary.items_created} matched={summary.items_matched}"
        )
