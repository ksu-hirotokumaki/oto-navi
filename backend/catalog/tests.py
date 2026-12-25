from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import AudioItem, LicenseEvidence, Source


class AudioCatalogTests(APITestCase):
    fixtures = ["demo_audio"]

    def test_catalog_returns_eight_items_with_official_evidence(self):
        response = self.client.get(reverse("audio_list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        items = response.json()
        self.assertEqual(
            [(item["code"], item["kind"]) for item in items],
            [
                ("B01", "bgm"),
                ("B02", "bgm"),
                ("B03", "bgm"),
                ("B04", "bgm"),
                ("S01", "sfx"),
                ("S02", "sfx"),
                ("S03", "sfx"),
                ("S04", "sfx"),
            ],
        )
        for item in items:
            with self.subTest(code=item["code"]):
                self.assertEqual(item["source"], "OtoLogic")
                self.assertEqual(item["creator"], "OtoLogic")
                self.assertTrue(item["source_url"].startswith("https://otologic.jp/free/"))
                self.assertEqual(
                    item["license"],
                    {
                        "status": "verified",
                        "name": "CC BY 4.0",
                        "license_url": "https://creativecommons.org/licenses/by/4.0/deed.ja",
                        "terms_url": "https://otologic.jp/free/license",
                        "checked_at": "2026-11-29",
                        "credit": f"「{item['title']}」／OtoLogic／CC BY 4.0",
                    },
                )

    def test_fixture_can_be_reloaded_without_duplicates(self):
        call_command("loaddata", "demo_audio", verbosity=0)

        self.assertEqual(Source.objects.count(), 1)
        self.assertEqual(AudioItem.objects.count(), 8)
        self.assertEqual(LicenseEvidence.objects.count(), 8)

    def test_missing_evidence_returns_reason_and_omits_license_claims(self):
        LicenseEvidence.objects.filter(item_id="B01").delete()

        item = self.client.get(reverse("audio_list")).json()[0]

        self.assertEqual(item["code"], "B01")
        self.assertEqual(
            item["source_url"], "https://otologic.jp/free/bgm/wood_mallet01.html"
        )
        self.assertEqual(
            item["license"],
            {"status": "needs_review", "reason": "利用条件の確認記録がありません。"},
        )

    def test_incomplete_evidence_returns_reason_and_omits_license_claims(self):
        LicenseEvidence.objects.filter(item_id="B01").update(terms_url="")

        item = self.client.get(reverse("audio_list")).json()[0]

        self.assertEqual(
            item["license"],
            {
                "status": "needs_review",
                "reason": "出典または利用条件の根拠が不足しています。",
            },
        )

    def test_non_https_source_is_hidden_and_evidence_is_unverified(self):
        AudioItem.objects.filter(pk="B01").update(source_url="http://otologic.jp/")

        item = self.client.get(reverse("audio_list")).json()[0]

        self.assertIsNone(item["source_url"])
        self.assertEqual(item["license"]["status"], "needs_review")

    def test_inactive_items_are_hidden_and_an_empty_catalog_is_valid(self):
        AudioItem.objects.filter(pk="B01").update(is_active=False)
        items = self.client.get(reverse("audio_list")).json()
        self.assertNotIn("B01", [item["code"] for item in items])

        AudioItem.objects.update(is_active=False)
        response = self.client.get(reverse("audio_list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), [])

    def test_catalog_is_read_only(self):
        response = self.client.post(reverse("audio_list"), {})

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_database_enforces_item_identity_and_required_fields(self):
        item = AudioItem.objects.get(pk="B01")
        with self.assertRaises(IntegrityError), transaction.atomic():
            item.save(force_insert=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AudioItem.objects.filter(pk="B01").update(title="")
        with self.assertRaises(IntegrityError), transaction.atomic():
            AudioItem.objects.filter(pk="B01").update(kind="bad")
