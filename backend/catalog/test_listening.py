from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from .models import ListeningFeedback, SearchSession


class ListeningConversationTests(APITestCase):
    fixtures = ["demo_audio"]

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(DEMO_AUDIO_DIRECTORY=self.directory))
        for filename in ("B01.mp3", "B02.mp3"):
            (self.directory / filename).write_bytes(b"test audio")
        self.session = SearchSession.objects.create(id=uuid4(), kind="bgm", category="wood_mallet")
        self.detail = reverse("search_session_detail", args=[self.session.pk])
        self.endpoint = reverse("search_session_listening_feedback", args=[self.session.pk])

    def send(self, text, **changes):
        response = self.client.post(
            self.endpoint, {"id": uuid4(), "revision": 1, "text": text} | changes, format="json"
        )
        self.assertEqual(response.status_code, 201)
        return response.json()

    def codes(self, payload):
        return [item["code"] for item in payload["items"]]

    def save_comparison(self):
        response = self.client.post(
            reverse("search_session_comparisons", args=[self.session.pk]),
            {"id": uuid4(), "revision": 1, "left_id": "B01", "right_id": "B02",
             "winner": "a", "reason": "テンポが良いから"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_slower_feedback_preserves_filters_catalog_and_history_on_reload(self):
        before = self.client.get(self.detail).json()
        after = self.send("もう少しゆっくり")

        self.assertEqual(self.codes(before), ["B01", "B02"])
        self.assertEqual(self.codes(after), ["B02", "B01"])
        self.assertEqual(after["session"], before["session"])
        self.assertEqual(after["match_reason"], before["match_reason"])
        self.assertEqual(after["items"], list(reversed(before["items"])))
        self.assertEqual(after["listening_ranking"]["reasons"]["B02"], "公式テンポは 84 BPM")
        self.assertIn("ゆっくり", after["listening_ranking"]["message"])
        sent = after.pop("submitted_feedback")
        self.assertEqual(sent["text"], "もう少しゆっくり")
        self.assertIn("公式BPMが小さい順", sent["reply"])
        self.assertEqual(after["listening_history"], [sent])
        self.assertEqual(self.client.get(self.detail).json(), after)

    def test_ambiguous_and_negated_feedback_keep_the_previous_applied_preference(self):
        slow = self.send("ゆっくり")
        for text in ("もう少し明るく", "ゆっくりにしないで", "ゆっくり、もっと明るく", "音量を落として"):
            with self.subTest(text=text):
                after = self.send(text)
                self.assertEqual(after["listening_ranking"], slow["listening_ranking"])
                self.assertEqual(after["items"], slow["items"])
                self.assertIn("条件を変えませんでした", after["submitted_feedback"]["reply"])
        fast = self.send("もう少し速く！")
        self.assertEqual(self.codes(fast), ["B01", "B02"])
        self.assertIn("BPMが大きい順", fast["submitted_feedback"]["reply"])
        self.assertEqual(len(fast["listening_history"]), 6)

    def test_later_applicable_input_supersedes_prior_ranking_from_either_path(self):
        self.save_comparison()
        self.assertIsNotNone(self.client.get(self.detail).json()["feedback_ranking"])

        after_message = self.send("もう少しゆっくり")
        self.assertIsNone(after_message["feedback_ranking"])
        self.assertEqual(self.codes(after_message), ["B02", "B01"])
        self.assertEqual(after_message["latest_comparison"]["winner"], "a")

        self.save_comparison()
        after_comparison = self.client.get(self.detail).json()
        self.assertEqual(self.codes(after_comparison), ["B01", "B02"])
        self.assertIsNone(after_comparison["listening_ranking"])
        self.assertEqual(after_comparison["feedback_ranking"]["axis"], "tempo")
        self.assertEqual(after_comparison["listening_history"], after_message["listening_history"])

    def test_manual_filters_reset_applied_tempo_but_history_remains_in_that_search_only(self):
        applied = self.send("もう少しゆっくり")
        changed = self.client.patch(
            self.detail, {"revision": 1, "category": "pop_piano"}, format="json"
        ).json()
        self.assertEqual(self.codes(changed), ["B03", "B04"])
        self.assertIsNone(changed["listening_ranking"])
        missing = self.send("もう少しゆっくり", revision=2)
        self.assertIsNone(missing["listening_ranking"])
        self.assertIn("2件揃っていない", missing["submitted_feedback"]["reply"])
        self.assertEqual(missing["listening_history"][0], applied["submitted_feedback"])

        other = SearchSession.objects.create(id=uuid4(), kind="bgm", category="wood_mallet")
        fresh = self.client.get(reverse("search_session_detail", args=[other.pk])).json()
        self.assertEqual(fresh["listening_history"], [])
        self.assertEqual(self.codes(fresh), ["B01", "B02"])

    def test_missing_preview_does_not_assume_a_comparable_tempo_or_reapply_later(self):
        (self.directory / "B02.mp3").unlink()
        result = self.send("もう少しゆっくり")
        self.assertIsNone(result["listening_ranking"])
        self.assertEqual(self.codes(result), ["B01", "B02"])
        self.assertIn("2件揃っていない", result["submitted_feedback"]["reply"])
        (self.directory / "B02.mp3").write_bytes(b"test audio")
        self.assertIsNone(self.client.get(self.detail).json()["listening_ranking"])

    def test_retry_is_idempotent_and_old_or_conflicting_writes_are_rejected(self):
        feedback_id = uuid4()
        expected = self.send("もう少しゆっくり", id=feedback_id)
        self.client.patch(self.detail, {"revision": 1, "category": "pop_piano"}, format="json")
        original = {"id": feedback_id, "revision": 1, "text": "もう少しゆっくり"}
        replay = self.client.post(self.endpoint, original, format="json")
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()["submitted_feedback"], expected["submitted_feedback"])
        self.assertEqual(replay.json()["session"]["category"], "pop_piano")
        for changed in ({"id": uuid4()}, {"text": "もう少し速く"}):
            with self.subTest(changed=changed):
                response = self.client.post(self.endpoint, original | changed, format="json")
                self.assertEqual(response.status_code, 409)
        self.assertEqual(ListeningFeedback.objects.count(), 1)

    def test_validation_and_csrf_protect_history(self):
        base = {"id": uuid4(), "revision": 1, "text": "もう少しゆっくり"}
        for changed in ({"text": " "}, {"text": "あ" * 201}, {"text": 84}, {"category": "button"}):
            with self.subTest(changed=changed):
                response = self.client.post(self.endpoint, base | changed, format="json")
                self.assertEqual(response.status_code, 400)
        strict = APIClient(enforce_csrf_checks=True)
        strict.get(self.detail)
        self.assertEqual(strict.post(self.endpoint, base, format="json").status_code, 403)
        self.assertFalse(ListeningFeedback.objects.exists())
        response = strict.post(self.endpoint, base, format="json", HTTP_X_CSRFTOKEN=strict.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 201)
