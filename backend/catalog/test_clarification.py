from uuid import uuid4

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from .models import SearchSession


class SearchClarificationTests(APITestCase):
    fixtures = ["demo_audio"]

    def setUp(self):
        self.url = reverse("search_clarification")

    def clarify(self, **data):
        return self.client.post(self.url, data, format="json")

    def candidate_codes(self, filters):
        result = self.client.get(reverse("audio_search"), filters).json()
        return [item["code"] for item in result["items"]]

    def test_broad_bgm_asks_one_question_and_each_answer_has_candidates(self):
        session = SearchSession.objects.create(
            id=uuid4(), kind="sfx", category="button", revision=2
        )

        response = self.clarify(kind="bgm", preference="明るい感じ")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result = response.json()
        self.assertEqual(result["action"], "ask")
        self.assertEqual(result["code"], "category_needed")
        self.assertEqual(result["prompt"], "木琴とポップス・ピアノなら、どちらがイメージに近いですか？")
        expected = {
            "木琴": ["B01", "B02"],
            "ポップス・ピアノ": ["B03", "B04"],
            "どちらでもよい": ["B01", "B02", "B03", "B04"],
        }
        self.assertEqual([option["label"] for option in result["options"]], list(expected))
        for choice in result["options"]:
            self.assertEqual(choice["filters"]["kind"], "bgm")
            self.assertEqual(self.candidate_codes(choice["filters"]), expected[choice["label"]])
        session.refresh_from_db()
        self.assertEqual((session.kind, session.category, session.revision), ("sfx", "button", 2))
        self.assertEqual(SearchSession.objects.count(), 1)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotContains(response, "明るい感じ")

    def test_unknown_preference_with_no_kind_asks_for_the_kind(self):
        result = self.clarify(preference="やさしい音").json()

        self.assertEqual(result["code"], "kind_needed")
        self.assertEqual(
            [option["filters"] for option in result["options"]],
            [{"kind": "bgm", "category": ""}, {"kind": "sfx", "category": ""}],
        )

    def test_exact_category_goes_straight_to_search(self):
        result = self.clarify(kind="sfx", preference=" ボタン操作 ").json()

        self.assertEqual(result, {
            "action": "search", "filters": {"kind": "sfx", "category": "button"}, "notice": "",
        })
        self.assertEqual(self.candidate_codes(result["filters"]), ["S03", "S04"])

    def test_blank_preference_keeps_the_existing_filters(self):
        result = self.clarify(kind="bgm", category="wood_mallet", preference=" ").json()

        self.assertEqual(result, {
            "action": "search",
            "filters": {"kind": "bgm", "category": "wood_mallet"},
            "notice": "",
        })

    def test_unsupported_preference_is_visible_when_the_category_is_set(self):
        result = self.clarify(
            kind="bgm", category="wood_mallet", preference="より明るいもの"
        ).json()

        self.assertEqual(result["action"], "search")
        self.assertEqual(result["filters"], {"kind": "bgm", "category": "wood_mallet"})
        self.assertIn("反映されていません", result["notice"])
        self.assertEqual(self.candidate_codes(result["filters"]), ["B01", "B02"])

    def test_kind_conflict_leaves_both_choices_for_the_user(self):
        result = self.clarify(kind="bgm", preference="ボタン操作").json()

        self.assertEqual(result["code"], "kind_conflict")
        self.assertEqual(
            [option["filters"] for option in result["options"]],
            [{"kind": "bgm", "category": ""}, {"kind": "sfx", "category": "button"}],
        )

    def test_conflicting_categories_are_offered_as_choices(self):
        result = self.clarify(
            kind="sfx", category="game_item", preference="ボタン操作"
        ).json()

        self.assertEqual(result["code"], "category_conflict")
        self.assertEqual(
            [option["filters"] for option in result["options"]],
            [{"kind": "sfx", "category": "game_item"}, {"kind": "sfx", "category": "button"}],
        )

    def test_invalid_input_is_rejected_without_saving(self):
        for payload in (
            {"preference": "あ" * 201},
            {"preference": ["ボタン操作"]},
            {"kind": "bgm", "category": "button"},
            {"category": "unknown"},
            {"effect": "button"},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.clarify(**payload).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(SearchSession.objects.exists())

    def test_free_text_is_sent_in_a_csrf_protected_post(self):
        client = APIClient(enforce_csrf_checks=True)
        token = client.get(reverse("audio_search")).cookies["csrftoken"].value
        payload = {"preference": "明るい感じ"}

        self.assertEqual(client.get(self.url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(
            client.post(self.url, payload, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            client.post(self.url, payload, format="json", HTTP_X_CSRFTOKEN=token).status_code,
            status.HTTP_200_OK,
        )
