import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction

from catalog.embedding_evaluation import EmbeddingError, MockEmbeddings, generate_embeddings
from catalog.search_documents import search_document
from catalog.search_evaluation import catalog_snapshot
from catalog.search_evaluation_inputs import EvaluationInputError, load_cases

from .evaluate_catalog_search import _read_json


CATALOG_DIR = Path(__file__).resolve().parents[2]
FIXED_CASE_FILES = ("sem-01a-cases.json", "sem-01b-cases.json")


def _openai_client():
    try:
        import openai
    except ImportError as error:
        raise CommandError("install the official openai Python SDK in the evaluation environment") from error
    try:
        client = openai.OpenAI(base_url="https://api.openai.com/v1", timeout=10.0, max_retries=0)
    except openai.OpenAIError as error:
        raise CommandError("OpenAI client setup failed; check the evaluation environment") from error

    def create(**kwargs):
        try:
            return client.embeddings.create(**kwargs)
        except openai.RateLimitError as error:
            raise EmbeddingError("embedding request rate limited (HTTP 429)") from error
        except openai.APITimeoutError as error:
            raise EmbeddingError("embedding request timed out") from error
        except openai.APIResponseValidationError as error:
            raise EmbeddingError("invalid embedding API response") from error
        except openai.APIError as error:
            raise EmbeddingError("embedding API request failed") from error

    return SimpleNamespace(embeddings=SimpleNamespace(create=create))


def _write_cache(path, cache):
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(cache, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Command(BaseCommand):
    help = "Generate an offline evaluation cache from a local catalog and fixed cases."

    def add_arguments(self, parser):
        parser.add_argument("--cases", required=True, type=Path)
        parser.add_argument("--provider", required=True, choices=("mock", "openai"))
        parser.add_argument("--output", required=True, type=Path)
        parser.add_argument("--confirm-api-access", action="store_true")

    def handle(self, *args, **options):
        source = options["provider"]
        if source == "openai" and not options["confirm_api_access"]:
            raise CommandError("confirm course API permission, model access and budget before using OpenAI")

        path = options["output"].resolve()
        repo = CATALOG_DIR.parents[1]
        if path.is_relative_to(repo) or any((parent / ".git").exists() for parent in path.parents):
            raise CommandError("embedding cache must be outside Git worktrees")
        if path.exists() or not path.parent.is_dir():
            raise CommandError("choose a new cache filename in an existing directory")

        cases_data, _ = _read_json(options["cases"])
        if source == "openai" and not any(
            cases_data == _read_json(CATALOG_DIR / "data" / name)[0] for name in FIXED_CASE_FILES
        ):
            raise CommandError("OpenAI generation requires one of the shipped fixed case sets")
        try:
            with transaction.atomic():
                items, known_codes = catalog_snapshot()
                cases = load_cases(cases_data, known_codes)
                documents = {code: search_document(item) for code, item in items.items()}
            client = _openai_client() if source == "openai" else SimpleNamespace(embeddings=MockEmbeddings())
            cache = generate_embeddings(documents, cases, client, source=source)
            _write_cache(path, cache)
        except (EmbeddingError, EvaluationInputError, OSError, DatabaseError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps({"source": source, "output": str(path), **cache["generation"]}))
