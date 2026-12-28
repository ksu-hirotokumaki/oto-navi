from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .embedding_evaluation import EmbeddingError, MockEmbeddings
from .license import audio_license, safe_public_url
from .models import AudioItem
from .search_documents import embedding_input_hash, normalize_text


DATA_DIRECTORY = settings.BASE_DIR / "catalog" / "data"
CASES = DATA_DIRECTORY / "sem-01a-cases.json"
EXPANDED_CASES = DATA_DIRECTORY / "sem-01b-cases.json"
COMMAND = "catalog.management.commands.generate_catalog_embeddings"


class EmbeddingEvaluationTests(TestCase):
    fixtures = ["demo_audio", "demo_button_audio"]

    @classmethod
    def setUpTestData(cls):
        call_command("import_catalog", DATA_DIRECTORY / "catalog-02a.json", stdout=StringIO())

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.cache = self.directory / "embeddings.json"

    def generate(self, cases=CASES, *, provider="mock", confirm=False):
        output = StringIO()
        call_command(
            "generate_catalog_embeddings", cases=cases, provider=provider, output=self.cache,
            confirm_api_access=confirm, stdout=output,
        )
        return json.loads(output.getvalue())

    def evaluate(self, cases=CASES):
        output = StringIO()
        call_command("evaluate_catalog_search", cases=cases, embeddings=self.cache, stdout=output)
        return json.loads(output.getvalue())

    def test_fixed_collections_have_complete_paired_metrics_and_database_evidence(self):
        original = json.loads(CASES.read_bytes())["cases"]
        expanded = json.loads(EXPANDED_CASES.read_bytes())["cases"]
        self.assertEqual(expanded[:len(original)], original)
        self.assertEqual(len(expanded), 18)
        for count, case_file, cases, requests in ((16, CASES, original, 2), (39, EXPANDED_CASES, expanded, 4)):
            with self.subTest(count=count):
                if count == 39:
                    catalog_path = os.environ.get("SEM_EVAL_CATALOG_02B")
                    if not catalog_path:
                        self.skipTest("Set SEM_EVAL_CATALOG_02B to the verified catalog for the 39-item case.")
                    call_command("import_catalog", Path(catalog_path), stdout=StringIO())
                generation = self.generate(case_file)
                report = self.evaluate(case_file)
                self.cache.unlink()
                self.assertEqual(generation["source"], "mock")
                self.assertEqual(generation["sent_items"], count)
                self.assertEqual(generation["sent_queries"], len(cases) - 1)
                self.assertEqual(generation["requests"], requests)
                self.assertEqual(generation["api_requests"], 0)
                self.assertEqual(generation["total_tokens"], 0)
                self.assertEqual(report["data"]["active_items"], count)
                self.assertEqual(report["data"]["vectors"]["source"], "mock")
                self.assertEqual(report["data"]["vectors"]["usable_items"], count)
                self.assertEqual(report["data"]["vectors"]["missing_query_ids"], [])
                self.assertEqual(report["data"]["vectors"]["excluded_queries"], {})
                self.assertIsNone(report["metrics"]["fixed_vectors"])
                comparison = report["comparison"]
                self.assertEqual(comparison["excluded_case_count"], 0)
                self.assertEqual(comparison["case_ids"], [case["id"] for case in cases])
                for metrics in comparison["metrics"].values():
                    self.assertEqual(metrics["mandatory_violations"], 0)
                    self.assertEqual(metrics["hit_at_5_cases"], 9 if count == 16 else 15)
                    self.assertEqual(metrics["no_relevance_cases"], 1 if count == 16 else 2)
                    self.assertEqual(metrics["empty_query_cases"], 1)
                    self.assertEqual(metrics["not_run"], {})
                items = AudioItem.objects.select_related("source", "license_evidence").in_bulk()
                for case in report["cases"]:
                    for method, result in case["methods"].items():
                        rank = result["first_relevant_rank"]
                        if result["hit_at_5"] is not None:
                            self.assertEqual(result["hit_at_5"], rank is not None and rank <= 5)
                        for entry in result["top_5"]:
                            item = items[entry["code"]]
                            evidence = entry["catalog"]
                            self.assertEqual(evidence["source_code"], item.source_id)
                            self.assertEqual(evidence["source_url"], safe_public_url(item.source_url))
                            self.assertEqual(evidence["license"], audio_license(item))
                            for field in ("kind", "category"):
                                if field in case["filters"]:
                                    self.assertEqual(evidence[field], case["filters"][field])
                            if case["filters"].get("license_verified"):
                                self.assertEqual(evidence["license"]["status"], "verified")
                            if method == "vector":
                                self.assertEqual(entry["reason"]["vector_source"], "mock")

    def test_requests_use_only_normalized_text_and_index_matches_reversed_response(self):
        mock = MockEmbeddings()
        by_hash = {}

        def create(**kwargs):
            response = mock.create(**kwargs)
            for row in response.data:
                value = kwargs["input"][row.index]
                by_hash[embedding_input_hash(value)] = row.embedding
            for value in kwargs["input"]:
                self.assertTrue(value.strip())
                if value.startswith("{"):
                    self.assertEqual(set(json.loads(value)), {"title", "category", "tags", "description"})
                else:
                    self.assertIn(value, allowed_queries)
                self.assertNotIn("CAT2-B01", value)
            self.assertEqual(kwargs["encoding_format"], "float")
            return response

        allowed_queries = {normalize_text(case["query"]) for case in json.loads(CASES.read_bytes())["cases"]}
        with patch(f"{COMMAND}.MockEmbeddings", return_value=SimpleNamespace(create=create)):
            self.generate()
        cache = json.loads(self.cache.read_bytes())
        for row in cache["items"] + cache["queries"]:
            self.assertEqual(row["vector"], by_hash[row["input_hash"]])

    def test_stale_and_missing_embeddings_are_excluded_from_the_paired_set(self):
        self.generate()
        cache = json.loads(self.cache.read_bytes())
        items = {row["code"]: row for row in cache["items"]}
        items["B01"]["document_version"] += 1
        items["B02"]["input_hash"] = "0" * 64
        AudioItem.objects.filter(pk="CAT2-B01").update(description="updated")
        cache["items"].remove(items["CAT2-B02"])
        queries = {row["case_id"]: row for row in cache["queries"]}
        queries["sfx-click-en"]["input_hash"] = "0" * 64
        cache["queries"].remove(queries["sfx-confirm-en"])
        self.cache.write_text(json.dumps(cache), encoding="utf-8")

        report = self.evaluate()
        vectors = report["data"]["vectors"]
        self.assertEqual(vectors["missing_query_ids"], ["sfx-click-en", "sfx-confirm-en"])
        for reason, code in (
            ("stale_document_version", "B01"), ("stale_input_hash", "B02"),
            ("stale_content_hash", "CAT2-B01"), ("missing", "CAT2-B02"),
        ):
            self.assertEqual(vectors["excluded_items"][reason]["codes"], [code])
        self.assertEqual(vectors["excluded_queries"], {
            "sfx-click-en": "stale_query_input_hash", "sfx-confirm-en": "missing_query_vector",
        })
        excluded = report["comparison"]["excluded_cases"]
        self.assertIn("missing_eligible_item_vectors", excluded["bgm-lydian-en"])
        self.assertEqual(excluded["sfx-click-en"], ["stale_query_input_hash"])
        self.assertIn("no_usable_item_vectors", excluded["required-wood-mallet"])
        self.assertIn("empty-query", report["comparison"]["case_ids"])
        self.assertEqual(report["metrics"]["generated_vectors"]["vector"]["not_run"], {
            "stale_query_input_hash": 1, "missing_query_vector": 1, "no_usable_item_vectors": 1,
        })

    def test_invalid_second_batch_never_publishes_a_partial_cache(self):
        for problem, message in (
            ("429", "rate limited"), ("timeout", "timed out"), ("model", "model mismatch"),
            ("count", "count mismatch"), ("duplicate", "duplicate index"),
            ("index", "invalid or duplicate index"), ("dimensions", "dimension mismatch"),
            ("zero", "zero-norm"), ("nonfinite", "non-finite"),
        ):
            with self.subTest(problem=problem):
                mock = MockEmbeddings()
                calls = 0

                def create(**kwargs):
                    nonlocal calls
                    calls += 1
                    response = mock.create(**kwargs)
                    if calls == 1:
                        return response
                    row = response.data[0]
                    if problem == "429":
                        raise EmbeddingError("embedding request rate limited (HTTP 429)")
                    if problem == "timeout":
                        raise TimeoutError
                    if problem == "model":
                        response.model = "different"
                    elif problem == "count":
                        response.data.pop()
                    elif problem == "duplicate":
                        row.index = response.data[1].index
                    elif problem == "index":
                        row.index = len(response.data)
                    elif problem == "dimensions":
                        row.embedding.pop()
                    elif problem == "zero":
                        row.embedding = [0] * len(row.embedding)
                    elif problem == "nonfinite":
                        row.embedding[0] = float("inf")
                    return response

                with patch(f"{COMMAND}.MockEmbeddings", return_value=SimpleNamespace(create=create)):
                    with self.assertRaisesMessage(CommandError, message):
                        self.generate()
                self.assertEqual(calls, 2)
                self.assertEqual(list(self.directory.iterdir()), [])

    def test_openai_requires_confirmation_and_fixed_cases_before_client_creation(self):
        with patch(f"{COMMAND}._openai_client") as client:
            with self.assertRaisesMessage(CommandError, "confirm course API permission"):
                self.generate(provider="openai")
            modified = self.directory / "custom.json"
            modified.write_text('{"version": 1, "cases": []}', encoding="utf-8")
            with self.assertRaisesMessage(CommandError, "shipped fixed case sets"):
                self.generate(modified, provider="openai", confirm=True)
            client.assert_not_called()

    def test_sdk_contract_and_error_mapping_with_fake_sdk_module(self):
        class APIError(Exception):
            pass

        class RateLimitError(APIError):
            pass

        class APITimeoutError(APIError):
            pass

        class APIResponseValidationError(APIError):
            pass

        with patch(f"{COMMAND}.MockEmbeddings") as default_mock:
            client = SimpleNamespace(embeddings=MockEmbeddings())
            fake_sdk = SimpleNamespace(
                APIError=APIError, RateLimitError=RateLimitError,
                APITimeoutError=APITimeoutError, APIResponseValidationError=APIResponseValidationError,
                OpenAIError=APIError,
            )
            with patch.dict("sys.modules", {"openai": fake_sdk}):
                with patch.object(fake_sdk, "OpenAI", create=True, return_value=client) as sdk_factory:
                    for error, message in (
                        (RateLimitError, "HTTP 429"), (APITimeoutError, "timed out"),
                        (APIResponseValidationError, "invalid embedding API response"),
                    ):
                        with patch.object(client.embeddings, "create", side_effect=error):
                            with self.assertRaisesMessage(CommandError, message):
                                self.generate(provider="openai", confirm=True)
                        self.assertFalse(self.cache.exists())
                    self.generate(provider="openai", confirm=True)
                    sdk_factory.assert_called_with(
                        base_url="https://api.openai.com/v1", timeout=10.0, max_retries=0,
                    )
            default_mock.assert_not_called()
        report = self.evaluate()
        self.assertEqual(report["comparison"]["source"], "openai")
        self.assertEqual(report["metrics"]["generated_vectors"]["vector"]["measurement"], "openai_path")

    def test_existing_and_repository_output_paths_are_rejected(self):
        self.cache.write_text("preserve", encoding="utf-8")
        with self.assertRaisesMessage(CommandError, "choose a new cache filename"):
            self.generate()
        self.assertEqual(self.cache.read_text(encoding="utf-8"), "preserve")
        self.cache = DATA_DIRECTORY / "out.json"
        with self.assertRaisesMessage(CommandError, "outside Git worktrees"):
            self.generate()
