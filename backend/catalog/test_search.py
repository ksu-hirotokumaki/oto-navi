from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import AudioItem


class AudioSearchTests(APITestCase):
    fixtures = ["demo_audio"]

    def get_search(self, **filters):
        return self.client.get(reverse("audio_search"), filters)

    def test_catalog_returns_all_active_items_and_category_choices(self):
        response = self.get_search()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result = response.json()
        self.assertEqual(
            [item["code"] for item in result["items"]],
            ["B01", "B02", "B03", "B04", "S01", "S02", "S03", "S04"],
        )
        self.assertEqual(
            [(choice["kind"], choice["code"]) for choice in result["categories"]],
            [("bgm", "wood_mallet"), ("bgm", "pop_piano"), ("sfx", "game_item"), ("sfx", "button")],
        )
        self.assertIsNone(result["match_reason"])
        self.assertIsNone(result["empty_reason"])

    def test_kind_filter_has_a_reason_and_hides_inactive_items(self):
        AudioItem.objects.filter(pk="B02").update(is_active=False)

        result = self.get_search(kind="bgm").json()

        self.assertEqual([item["code"] for item in result["items"]], ["B01", "B03", "B04"])
        self.assertEqual(
            result["match_reason"], {"code": "kind_match", "label": "音の種類「BGM」に一致"}
        )

    def test_matching_category_returns_repeatable_order_and_original_evidence(self):
        filters = {"kind": "sfx", "category": "button"}
        result = self.get_search(**filters).json()

        self.assertEqual([item["code"] for item in result["items"]], ["S03", "S04"])
        self.assertEqual(result["items"][0]["category_label"], "ボタン操作")
        self.assertEqual(result["items"][0]["license"]["status"], "verified")
        self.assertEqual(result["items"][0]["license"]["terms_url"], "https://otologic.jp/free/license")
        self.assertEqual(
            result["match_reason"],
            {"code": "category_match", "label": "カテゴリー「ボタン操作」に一致"},
        )
        self.assertEqual(self.get_search(**filters).json(), result)

    def test_category_can_be_used_without_kind(self):
        result = self.get_search(category="wood_mallet").json()

        self.assertEqual([item["code"] for item in result["items"]], ["B01", "B02"])

    def test_invalid_and_incompatible_filters_are_rejected(self):
        for filters, field in (
            ({"kind": "voice"}, "kind"),
            ({"category": "unknown"}, "category"),
            ({"kind": "bgm", "category": "button"}, "category"),
        ):
            with self.subTest(filters=filters):
                response = self.get_search(**filters)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.json())

    def test_empty_results_distinguish_no_matches_from_an_empty_catalog(self):
        AudioItem.objects.filter(category="button").update(is_active=False)
        result = self.get_search(kind="sfx", category="button").json()

        self.assertEqual(result["items"], [])
        self.assertIsNone(result["match_reason"])
        self.assertEqual(result["empty_reason"], "no_matches")
        self.assertIn("button", [choice["code"] for choice in result["categories"]])
        self.assertEqual(len(self.get_search().json()["items"]), 6)

        AudioItem.objects.all().update(is_active=False)
        self.assertEqual(self.get_search().json()["empty_reason"], "catalog_empty")

    def test_database_rejects_a_category_from_another_kind(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            AudioItem.objects.filter(pk="S03").update(category="wood_mallet")

    def test_search_is_read_only(self):
        response = self.client.post(reverse("audio_search"), {"kind": "bgm"})

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
