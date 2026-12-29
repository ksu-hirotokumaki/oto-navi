from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from .duration_evidence import DURATION_MANIFEST
from .models import ComparisonFeedback, SearchSession


BASE = ["CAT2-S01", "CAT2-S02", "CAT2-S03", "CAT2-S04", "S03", "S04", "S05", "S06"]
EXPECTED = ["CAT2-S03", "CAT2-S01", "CAT2-S04", "CAT2-S02", *BASE[4:]]
A_REASON = "Aの方が短いので好み"


class ComparisonDurationTests(APITestCase):
    fixtures = ["demo_audio", "demo_button_audio"]

    @classmethod
    def setUpTestData(cls):
        call_command("import_catalog", DURATION_MANIFEST.parent / "catalog-02a.json", stdout=StringIO())

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        (self.root / "catalog").mkdir()
        self.durations_path = self.root / "durations.json"
        self.preview_path = self.root / "previews.json"
        self.durations = json.loads(DURATION_MANIFEST.read_text(encoding="utf-8"))
        all_approvals = json.loads((DURATION_MANIFEST.parent / "catalog-02a-previews.json").read_text(encoding="utf-8"))
        self.previews = {}
        for code, entry in self.durations.items():
            self.assertEqual(entry["sha256"], all_approvals[code]["sha256"])
            self.assertEqual(entry["source"], all_approvals[code]["source"])
            self.assertEqual(entry["external_id"], all_approvals[code]["external_id"])
            audio = f"test bytes for {code}".encode()
            (self.root / "catalog" / f"{code}.ogg").write_bytes(audio)
            entry["sha256"] = sha256(audio).hexdigest()
            self.previews[code] = all_approvals[code] | {"sha256": entry["sha256"]}
        self.write(self.durations_path, self.durations)
        self.write(self.preview_path, self.previews)
        self.enterContext(override_settings(
            DEMO_AUDIO_DIRECTORY=self.root, CATALOG_PREVIEW_MANIFEST=self.preview_path,
            CATALOG_PREVIEW_ADDITIONAL_MANIFEST=None,
        ))
        self.enterContext(patch("catalog.duration_evidence.DURATION_MANIFEST", self.durations_path))
        self.session = SearchSession.objects.create(id=uuid4(), kind="sfx", category="button")

    def write(self, path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    def detail(self, session=None):
        return reverse("search_session_detail", args=[(session or self.session).pk])

    def results(self, session=None):
        response = self.client.get(self.detail(session))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def comparison(self, reason=A_REASON, winner="a", left="CAT2-S03", right="CAT2-S04", session=None):
        session = session or self.session
        response = self.client.post(
            reverse("search_session_comparisons", args=[session.pk]),
            {"id": uuid4(), "revision": session.revision, "left_id": left, "right_id": right,
             "winner": winner, "reason": reason},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def assert_kept(self, expected_code, comparison):
        result = self.results()
        self.assertEqual([item["code"] for item in result["items"]], BASE)
        ranking = result["feedback_ranking"]
        self.assertEqual((ranking["status"], ranking["code"]), ("kept", expected_code))
        self.assertNotIn("reasons", ranking)
        self.assertEqual(result["latest_comparison"], comparison)

    def test_measured_distances_keep_conditions_catalog_evidence_and_comparison(self):
        before = self.results()
        self.assertEqual([item["code"] for item in before["items"]], BASE)
        comparison = self.comparison()
        result = self.results()
        self.assertEqual(result["session"], before["session"])
        self.assertEqual(result["match_reason"], before["match_reason"])
        self.assertEqual(result["latest_comparison"], comparison)
        self.assertEqual([item["code"] for item in result["items"]], EXPECTED)
        self.assertEqual({item["code"]: item for item in result["items"]},
                         {item["code"]: item for item in before["items"]})
        ranking = result["feedback_ranking"]
        self.assertEqual((ranking["status"], ranking["axis"]), ("applied", "duration"))
        self.assertIn("実測 290 ms", ranking["message"])
        for code, duration, distance in (
            ("CAT2-S01", 100, 190), ("CAT2-S02", 10, 280), ("CAT2-S04", 539, 249),
        ):
            self.assertIn(f"実測 {duration} ms", ranking["reasons"][code])
            self.assertIn(f"差 {distance} ms", ranking["reasons"][code])
        self.assertEqual(set(ranking["reasons"]), set(BASE[:4]))
        self.assertEqual(self.results(), result)

    def test_winner_b_and_equal_distances_keep_catalog_order(self):
        winner = self.comparison("Bの方が短いので好み", "b", "CAT2-S04", "CAT2-S03")
        result = self.results()
        self.assertEqual(result["latest_comparison"], winner)
        self.assertEqual(result["feedback_ranking"]["axis"], "duration")
        self.assertEqual([item["code"] for item in result["items"]], EXPECTED)

        self.durations["CAT2-S01"]["duration_ms"] = 280
        self.durations["CAT2-S02"]["duration_ms"] = 300
        self.write(self.durations_path, self.durations)
        comparison = self.comparison("　Ｂのほうが短いので、好みです。 ", "b", "CAT2-S04", "CAT2-S03")
        result = self.results()
        self.assertEqual(result["latest_comparison"], comparison)
        self.assertEqual([item["code"] for item in result["items"]], [
            "CAT2-S03", "CAT2-S01", "CAT2-S02", "CAT2-S04", *BASE[4:],
        ])
        self.assertIn("実測 290 ms", result["feedback_ranking"]["reasons"]["CAT2-S03"])

    def test_ambiguous_negated_mixed_and_contradictory_claims_keep_order(self):
        for text, winner, code in (
            ("短い", "a", "duration_reason_not_supported"),
            ("Aの方が短いので好み？", "a", "duration_reason_not_supported"),
            ("Aの方が短いわけではない", "a", "duration_reason_not_supported"),
            ("Aの方が短いので好みですが、余韻も好み", "a", "duration_multiple_axes"),
            ("再生時間が短く、余韻を短く抑えられるから", "a", "duration_multiple_axes"),
            ("再生時間と余韻を短く抑えられるから", "a", "duration_multiple_axes"),
            ("再生時間と、余韻を短く抑えられるから", "a", "duration_multiple_axes"),
            ("短いし、テンポも気に入った", "a", "duration_multiple_axes"),
            (A_REASON, "b", "duration_winner_mismatch"),
            ("Bの方が短いので好み", "b", "duration_not_shorter"),
        ):
            with self.subTest(text=text, winner=winner):
                self.assert_kept(code, self.comparison(text, winner))
        comparison = self.comparison()
        self.durations["CAT2-S04"]["duration_ms"] = self.durations["CAT2-S03"]["duration_ms"]
        self.write(self.durations_path, self.durations)
        self.assert_kept("duration_not_shorter", comparison)

    def test_unverified_pair_clears_reasons_but_keeps_saved_comparison(self):
        comparison = self.comparison()
        other = "CAT2-S04"
        audio = self.root / "catalog" / f"{other}.ogg"
        original = audio.read_bytes()
        for record in ({}, self.durations[other] | {"duration_ms": None},
                       self.durations[other] | {"external_id": "other"},
                       self.durations[other] | {"sha256": "0" * 64}):
            with self.subTest(record=record):
                self.write(self.durations_path, self.durations | {other: record})
                self.assert_kept("duration_unavailable", comparison)
        self.write(self.durations_path, self.durations)
        self.write(self.preview_path, {code: row for code, row in self.previews.items() if code != other})
        self.assert_kept("duration_unavailable", comparison)
        self.write(self.preview_path, self.previews)
        audio.unlink()
        self.assert_kept("duration_unavailable", comparison)
        audio.write_bytes(b"replacement")
        self.assert_kept("duration_unavailable", comparison)
        audio.write_bytes(original)
        self.assertEqual(self.results()["feedback_ranking"]["axis"], "duration")

    def test_unverified_non_pair_candidates_stay_behind_in_catalog_order(self):
        self.comparison()
        (self.root / "catalog" / "CAT2-S01.ogg").write_bytes(b"replacement")
        self.durations.pop("CAT2-S02")
        self.write(self.durations_path, self.durations)
        result = self.results()
        self.assertEqual([item["code"] for item in result["items"]], [
            "CAT2-S03", "CAT2-S04", "CAT2-S01", "CAT2-S02", *BASE[4:],
        ])
        self.assertEqual(set(result["feedback_ranking"]["reasons"]), {"CAT2-S03", "CAT2-S04"})

    def test_other_category_search_and_revision_are_isolated(self):
        other = SearchSession.objects.create(id=uuid4(), kind="sfx", category="")
        comparison = self.comparison(session=other)
        broad = self.results(other)
        self.assertEqual(broad["latest_comparison"], comparison)
        self.assertEqual(broad["feedback_ranking"]["code"], "duration_category_not_supported")
        fresh = self.results()
        self.assertIsNone(fresh["latest_comparison"])
        self.assertIsNone(fresh["feedback_ranking"])
        selected = self.comparison()
        for revision, category in ((1, ""), (2, "button")):
            response = self.client.patch(
                self.detail(), {"revision": revision, "category": category}, format="json",
            )
            self.assertEqual(response.status_code, 200)
            self.assertIsNone(response.json()["latest_comparison"])
            self.assertIsNone(response.json()["feedback_ranking"])
        self.assertEqual([item["code"] for item in self.results()["items"]], BASE)
        self.assertTrue(ComparisonFeedback.objects.filter(pk=selected["id"], revision=1).exists())
