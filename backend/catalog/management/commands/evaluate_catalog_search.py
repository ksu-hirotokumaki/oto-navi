from hashlib import sha256
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction

from catalog.search_evaluation import EvaluationFileError, evaluate_catalog_search


def _unique_object(pairs):
    value = {}
    for key, member in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key {key!r}")
        value[key] = member
    return value


def _read_json(path):
    try:
        data = path.read_bytes()
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
        return document, sha256(data).hexdigest()
    except json.JSONDecodeError as error:
        raise CommandError(f"{path}:{error.lineno}:{error.colno}: {error.msg}") from error
    except (OSError, ValueError, RecursionError) as error:
        raise CommandError(f"{path}: {error}") from error


class Command(BaseCommand):
    help = "Evaluate catalog search using local JSON cases and optional vectors (read-only)."

    def add_arguments(self, parser):
        parser.add_argument("--cases", type=Path, required=True)
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--vectors", type=Path)
        group.add_argument("--embeddings", type=Path)

    def handle(self, *args, **options):
        if options["vectors"] and options["embeddings"]:
            raise CommandError("choose either --vectors or --embeddings")
        cases_path = options["cases"]
        vectors_path = options["embeddings"] or options["vectors"]
        generated = options["embeddings"] is not None
        cases, cases_hash = _read_json(cases_path)
        vectors, vectors_hash = _read_json(vectors_path) if vectors_path else (None, None)
        try:
            with transaction.atomic():
                report = evaluate_catalog_search(
                    cases, vectors, vectors_provided=vectors_path is not None, generated=generated,
                )
        except EvaluationFileError as error:
            path = cases_path if error.input_name == "cases" else vectors_path
            raise CommandError(f"{path}:{error}") from error
        except DatabaseError as error:
            raise CommandError(f"catalog database: {error}") from error
        report["data"]["cases_sha256"] = cases_hash
        report["data"]["vectors_sha256"] = vectors_hash
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
