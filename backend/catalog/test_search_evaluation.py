from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase

from .models import AudioItem, ComparisonFeedback, SearchSession
from .search_documents import DOCUMENT_VERSION, normalize_text, search_document


DATA_DIRECTORY = settings.BASE_DIR / "catalog" / "data"
CASES = DATA_DIRECTORY / "sem-01a-cases.json"
VECTORS = DATA_DIRECTORY / "sem-01a-vectors.json"


class SearchEvaluationTests(TestCase):
    fixtures = ["demo_audio", "demo_button_audio"]

    @classmethod
    def setUpTestData(cls):
        call_command("import_catalog", DATA_DIRECTORY / "catalog-02a.json", stdout=StringIO())

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))

    def write_json(self, name, data):
        path = self.directory / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def evaluate(self, *, cases=CASES, vectors=None):
        output = StringIO()
        options = {"cases": cases, "stdout": output}
        if vectors is not None:
            options["vectors"] = vectors
        call_command("evaluate_catalog_search", **options)
        return json.loads(output.getvalue())

    def codes(self, case, method):
        return [entry["code"] for entry in case["methods"][method]["top_5"]]

    def test_keyword_catalog_cases_and_database_evidence(self):
        report = self.evaluate()
        self.assertEqual(report["data"]["active_items"], 16)
        self.assertEqual(report["data"]["document_version"], DOCUMENT_VERSION)
        self.assertIsNone(report["metrics"]["fixed_vectors"])
        cases = {case["id"]: case for case in report["cases"]}
        self.assertGreaterEqual(len(cases), 10)
        for case_id, first in (
            ("bgm-lydian-en", "CAT2-B01"),
            ("bgm-lydian-ja", "CAT2-B01"),
            ("bgm-mixolydian-en", "CAT2-B02"),
            ("bgm-mixolydian-ja", "CAT2-B02"),
            ("sfx-click-fullwidth", "CAT2-S01"),
            ("sfx-click-en", "CAT2-S01"),
            ("sfx-confirm-verified", "CAT2-S03"),
        ):
            with self.subTest(case=case_id):
                self.assertEqual(self.codes(cases[case_id], "keyword")[0], first)
        self.assertEqual(self.codes(cases["sfx-confirm-paraphrase"], "keyword"), [])
        self.assertEqual(cases["required-wood-mallet"]["candidate_count"], 2)
        self.assertEqual(cases["required-wood-mallet"]["methods"]["keyword"]["reason"], "no_keyword_match")
        self.assertEqual(cases["empty-query"]["methods"]["keyword"]["reason"], "empty_query")
        for case in cases.values():
            for method in ("vector", "hybrid"):
                self.assertEqual(case["methods"][method]["status"], "not_run")

        result = cases["bgm-lydian-en"]["methods"]["keyword"]["top_5"][0]
        item = AudioItem.objects.get(pk=result["code"])
        self.assertEqual(result["catalog"]["source_url"], item.source_url)
        self.assertEqual(result["catalog"]["creator"], item.creator)
        self.assertEqual(result["catalog"]["license"]["terms_url"], item.license_evidence.terms_url)
        self.assertIn("lydian", {
            word for match in result["reason"]["matched_fields"] for word in match["terms"]
        })
        self.assertEqual(report["metrics"]["catalog_keyword"]["mandatory_violations"], 0)

    def test_fixed_vectors_rank_both_kinds_only_after_filtering(self):
        report = self.evaluate(vectors=VECTORS)
        self.assertEqual(report["data"]["vectors"]["source"], "fixture")
        self.assertEqual(report["data"]["vectors"]["usable_items"], 16)
        self.assertEqual(report["data"]["vectors"]["usable_queries"], 10)
        self.assertEqual(report["data"]["vectors"]["missing_query_ids"], [])
        for metrics in report["comparison"]["metrics"].values():
            self.assertEqual(metrics["empty_query_cases"], 1)
        cases = {case["id"]: case for case in report["cases"]}
        self.assertIn("CAT2-B01", self.codes(cases["bgm-lydian-en"], "vector"))
        self.assertIn("CAT2-S03", self.codes(cases["sfx-confirm-en"], "hybrid"))
        for method in ("vector", "hybrid"):
            self.assertCountEqual(self.codes(cases["required-wood-mallet"], method), ["B01", "B02"])
            filtered = cases["sfx-confirm-verified"]
            self.assertEqual(filtered["candidate_count"], 6)
            for result in filtered["methods"][method]["top_5"]:
                self.assertEqual(result["catalog"]["license"]["status"], "verified")
                self.assertEqual(result["catalog"]["category"], "button")
                self.assertEqual(result["catalog"]["kind"], "sfx")
            self.assertEqual(self.codes(cases["empty-query"], method), [])
            self.assertEqual(report["metrics"]["fixed_vectors"][method]["mandatory_violations"], 0)

    def test_exact_cosine_and_rrf_ties_are_ordered_by_code(self):
        case = {
            "id": "tie", "query": "music", "filters": {"kind": "bgm"},
            "expected_codes": ["CAT2-B01"],
        }
        case_path = self.write_json("case.json", {"version": 1, "cases": [case]})
        AudioItem.objects.filter(pk__in=["CAT2-B01", "CAT2-B02"]).update(
            title="music", description="", tags=[],
        )
        sources = {"CAT2-B02": [2, 0], "B03": [0, 1], "CAT2-B01": [1, 0], "B01": [-1, 0]}
        rows = []
        for code, vector in sources.items():
            document = search_document(AudioItem.objects.get(pk=code))
            rows.append({
                "code": code, "model": "tie", "document_version": DOCUMENT_VERSION,
                "content_hash": document.content_hash, "vector": vector,
            })
        fixture = {
            "version": 1, "source": "fixture", "model": "tie", "dimensions": 2, "items": rows,
            "queries": [{"case_id": "tie", "query": "music", "model": "tie", "vector": [1, 0]}],
        }
        result = self.evaluate(cases=case_path, vectors=self.write_json("vectors.json", fixture))["cases"][0]
        self.assertEqual(self.codes(result, "keyword"), ["CAT2-B01", "CAT2-B02"])
        self.assertEqual(self.codes(result, "vector"), ["CAT2-B01", "CAT2-B02", "B03", "B01"])
        self.assertEqual([entry["score"] for entry in result["methods"]["vector"]["top_5"]], [1, 1, 0, -1])
        self.assertAlmostEqual(result["methods"]["hybrid"]["top_5"][0]["score"], 2 / 61)

        fixture["queries"][0]["vector"] = [0, 1]
        rows[0]["vector"] = [0, 1]
        rows[1]["vector"] = [0, -1]
        rows[3]["vector"] = [0, -1]
        result = self.evaluate(cases=case_path, vectors=self.write_json("vectors.json", fixture))["cases"][0]
        self.assertEqual(self.codes(result, "vector")[:2], ["CAT2-B02", "CAT2-B01"])
        self.assertEqual(self.codes(result, "hybrid")[:2], ["CAT2-B01", "CAT2-B02"])
        first, second, *_ = result["methods"]["hybrid"]["top_5"]
        self.assertEqual(first["score"], second["score"])
        self.assertEqual(first["reason"]["keyword_rank"], 1)
        self.assertEqual(first["reason"]["vector_rank"], 2)

    def test_missing_stale_and_inactive_vectors_are_counted_without_losing_keywords(self):
        fixture = json.loads(VECTORS.read_text(encoding="utf-8"))
        fixture["items"] = [row for row in fixture["items"] if row["code"] != "CAT2-B01"]
        for row in fixture["items"]:
            if row["code"] == "CAT2-B02":
                row["content_hash"] = "9" * 64
            if row["code"] == "B02":
                row["document_version"] += 1
        AudioItem.objects.filter(pk="B01").update(is_active=False)
        fixture["queries"] = [row for row in fixture["queries"] if row["case_id"] != "sfx-click-en"]
        result = self.evaluate(vectors=self.write_json("partial.json", fixture))
        self.assertEqual(result["data"]["vectors"]["missing_query_ids"], ["sfx-click-en"])
        excluded = result["data"]["vectors"]["excluded_items"]
        for reason, code in (
            ("missing", "CAT2-B01"), ("stale_content_hash", "CAT2-B02"),
            ("stale_document_version", "B02"), ("inactive", "B01"),
        ):
            self.assertEqual(excluded[reason], {"count": 1, "codes": [code]})
        cases = {case["id"]: case for case in result["cases"]}
        lydian = cases["bgm-lydian-en"]
        self.assertEqual(self.codes(lydian, "keyword")[0], "CAT2-B01")
        self.assertEqual(self.codes(lydian, "vector"), ["B03", "B04"])
        self.assertIn("CAT2-B01", self.codes(lydian, "hybrid"))
        self.assertNotIn("B01", self.codes(lydian, "hybrid"))
        self.assertEqual(cases["sfx-click-en"]["methods"]["vector"]["status"], "not_run")
        self.assertEqual(cases["sfx-click-en"]["methods"]["hybrid"]["reason"], "missing_query_vector")
        self.assertEqual(self.codes(cases["sfx-click-en"], "hybrid"), ["CAT2-S01", "CAT2-S02"])

    def test_no_candidates_and_no_usable_vectors_report_empty(self):
        fixture = json.loads(VECTORS.read_text(encoding="utf-8"))
        fixture["items"] = []
        AudioItem.objects.filter(kind="bgm").update(is_active=False)
        report = self.evaluate(vectors=self.write_json("empty-vectors.json", fixture))
        cases = {case["id"]: case for case in report["cases"]}
        for method in ("keyword", "vector", "hybrid"):
            self.assertEqual(cases["bgm-lydian-en"]["methods"][method]["reason"], "no_candidates")
            self.assertEqual(self.codes(cases["bgm-lydian-en"], method), [])
        self.assertEqual(cases["sfx-click-en"]["methods"]["vector"]["reason"], "no_usable_item_vectors")
        self.assertEqual(self.codes(cases["sfx-click-en"], "hybrid"), ["CAT2-S01", "CAT2-S02"])

    def test_invalid_vector_input_reports_path_and_reason(self):
        fixture = json.loads(VECTORS.read_text(encoding="utf-8"))
        for field, value, reason in (
            ("model", "other", "model mismatch"),
            ("code", "UNKNOWN", "unknown item code"),
            ("code", fixture["items"][1]["code"], "duplicate item code"),
            ("vector", [], "empty vector"),
            ("vector", [1, 0], "dimension mismatch"),
            ("vector", [0] * 8, "zero-norm vector"),
            ("vector", [float("nan")] + [1] * 7, "non-finite value"),
            ("vector", [float("inf")] + [1] * 7, "non-finite value"),
            ("vector", [True] + [1] * 7, "expected a number"),
            ("content_hash", "broken", "expected SHA-256"),
        ):
            with self.subTest(field=field, reason=reason):
                document = deepcopy(fixture)
                document["items"][0][field] = value
                path = self.write_json("bad-vectors.json", document)
                with self.assertRaises(CommandError) as raised:
                    self.evaluate(vectors=path)
                self.assertIn(f"{path}:items[", str(raised.exception))
                self.assertIn(f".{field}", str(raised.exception))
                self.assertIn(reason, str(raised.exception))
        for field, value, reason in (
            ("case_id", "unknown", "unknown case ID"),
            ("case_id", fixture["queries"][1]["case_id"], "duplicate case ID"),
            ("query", "changed", "case query mismatch"),
            ("model", "other", "model mismatch"),
        ):
            with self.subTest(field=field, reason=reason):
                document = deepcopy(fixture)
                # For duplicate ID, keep the new query consistent until the duplicate is detected.
                if reason == "duplicate case ID":
                    document["queries"][0] = deepcopy(document["queries"][1])
                document["queries"][0][field] = value
                path = self.write_json("bad-query.json", document)
                with self.assertRaisesMessage(CommandError, reason):
                    self.evaluate(vectors=path)

    def test_invalid_cases_and_malformed_json_fail_clearly(self):
        examples = json.loads(CASES.read_text(encoding="utf-8"))
        for field, value, reason in (
            ("filters", {"kind": "bgm", "category": "button"}, "incompatible kind"),
            ("filters", {"license_verified": 1}, "expected a boolean"),
            ("filters", {"kind": "other"}, "unknown kind"),
            ("expected_codes", ["UNKNOWN"], "unknown item code"),
            ("id", examples["cases"][1]["id"], "duplicate case ID"),
        ):
            with self.subTest(field=field):
                document = deepcopy(examples)
                document["cases"][0][field] = value
                path = self.write_json("bad-cases.json", document)
                with self.assertRaisesMessage(CommandError, reason):
                    self.evaluate(cases=path)
        path = self.directory / "malformed.json"
        path.write_text('{\n "version": }', encoding="utf-8")
        with self.assertRaisesRegex(CommandError, r"malformed\.json:2:\d+"):
            self.evaluate(cases=path)
        path.write_text('{"version": 1, "version": 1, "cases": []}', encoding="utf-8")
        with self.assertRaisesMessage(CommandError, "duplicate JSON key"):
            self.evaluate(cases=path)

    def test_evaluation_uses_only_selects_and_preserves_history(self):
        session = SearchSession.objects.create(pk=uuid4(), kind="bgm", category="wood_mallet")
        saved = ComparisonFeedback.objects.create(
            pk=uuid4(), session=session, revision=1, left_item_id="B01", right_item_id="B02",
            winner="a", reason="既存の比較",
        )
        commands = []

        def track(execute, sql, params, many, context):
            commands.append(sql.split()[0].upper())
            return execute(sql, params, many, context)

        with connection.execute_wrapper(track):
            self.evaluate(vectors=VECTORS)
        self.assertIn("SELECT", commands)
        self.assertLessEqual(set(commands), {"SELECT", "SAVEPOINT", "RELEASE", "BEGIN"})
        self.assertEqual(SearchSession.objects.get(pk=session.pk).revision, 1)
        self.assertEqual(ComparisonFeedback.objects.get(pk=saved.pk).reason, "既存の比較")
        self.assertEqual(AudioItem.objects.count(), 16)

    def test_document_hash_normalizes_width_case_and_whitespace(self):
        item = AudioItem.objects.get(pk="CAT2-B01")
        original = search_document(item)
        item.title = "  ＡＳＣＥＮＤＥＤ\tＮＯＳＴＡＬＧＩＡ　"
        self.assertEqual(original.content_hash, search_document(item).content_hash)
        item.title = "changed"
        self.assertNotEqual(original.content_hash, search_document(item).content_hash)
        self.assertEqual(normalize_text("  ＵＩ　 \tＣｌｉｃｋ "), "ui click")
