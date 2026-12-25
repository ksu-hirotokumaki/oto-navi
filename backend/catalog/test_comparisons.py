from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from .models import AudioItem, ComparisonFeedback, SearchSession


class ComparisonTests(APITestCase):
    fixtures = ["demo_audio", "demo_button_audio"]

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(DEMO_AUDIO_DIRECTORY=self.directory))
        for filename in ("B01.mp3", "B02.mp3", "S05.wav", "S06.wav"):
            (self.directory / filename).write_bytes(b"test audio")
        self.session = self.create_search()
        self.id = uuid4()
        self.url = reverse("search_session_comparisons", args=[self.session.pk])
        self.payload = {
            "id": self.id,
            "revision": 1,
            "left_id": "S05",
            "right_id": "S06",
            "winner": "b",
            "reason": "余韻があって通知に気づきやすい",
        }

    def create_search(self):
        return SearchSession.objects.create(id=uuid4(), kind="sfx", category="button")

    def send(self, **changes):
        return self.client.post(self.url, self.payload | changes, format="json")

    def get_latest(self, session):
        url = reverse("search_session_detail", args=[session.pk])
        return self.client.get(url).json()["latest_comparison"]

    def test_saves_pair_and_reason_and_restores_them_only_for_that_session(self):
        accepted = self.send()

        self.assertEqual(accepted.status_code, status.HTTP_201_CREATED)
        result = accepted.json()
        self.assertEqual(result["left"]["code"], "S05")
        self.assertEqual(result["right"]["code"], "S06")
        self.assertEqual(result["winner"], "b")
        self.assertEqual(result["reason"], self.payload["reason"])
        self.assertEqual(self.get_latest(self.session), result)
        self.assertIsNone(self.get_latest(self.create_search()))
        self.session.refresh_from_db()
        self.assertEqual((self.session.kind, self.session.category, self.session.revision), ("sfx", "button", 1))

    def test_same_request_is_idempotent_including_after_search_changes(self):
        first = self.send()
        SearchSession.objects.filter(pk=self.session.pk).update(kind="bgm", revision=2, category="")
        retry = self.send()

        self.assertEqual(retry.status_code, status.HTTP_200_OK)
        self.assertEqual(retry.json(), first.json())
        self.assertEqual(ComparisonFeedback.objects.count(), 1)
        self.assertEqual(self.send(reason="別の選択").status_code, status.HTTP_409_CONFLICT)

    def test_stale_request_cannot_add_a_new_comparison(self):
        SearchSession.objects.filter(pk=self.session.pk).update(revision=2, category="")

        self.assertEqual(self.send().status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(ComparisonFeedback.objects.exists())

    def test_rejects_duplicate_unavailable_inactive_or_unmatched_candidates(self):
        AudioItem.objects.filter(pk="S06").update(is_active=False)
        for changes in (
            {"right_id": "S05"},
            {"right_id": "S03"},
            {"right_id": "S06"},
            {"right_id": "S01"},
            {"right_id": "unknown"},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.send(**changes).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ComparisonFeedback.objects.exists())

    def test_rejects_mixing_effect_and_bgm_and_requires_reason_and_winner(self):
        SearchSession.objects.filter(pk=self.session.pk).update(kind="", category="")
        for changes in (
            {"right_id": "B01"},
            {"reason": "  "},
            {"reason": "あ" * 201},
            {"winner": "c"},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.send(**changes).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ComparisonFeedback.objects.exists())

    def test_latest_is_updated_and_both_records_remain(self):
        self.send()
        newer = self.send(id=uuid4(), winner="a", reason="短くて使いやすい")

        self.assertEqual(newer.status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.get_latest(self.session), newer.json())
        self.assertEqual(ComparisonFeedback.objects.count(), 2)

    def test_requires_same_origin_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        token = client.get(reverse("audio_search")).cookies["csrftoken"].value

        self.assertEqual(
            client.post(self.url, self.payload, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            client.post(self.url, self.payload, format="json", HTTP_X_CSRFTOKEN=token).status_code,
            status.HTTP_201_CREATED,
        )
