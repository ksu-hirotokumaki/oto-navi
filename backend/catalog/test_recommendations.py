from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import ComparisonFeedback, SearchSession


class FeedbackRankingTests(APITestCase):
    fixtures = ["demo_audio", "demo_button_audio"]

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(DEMO_AUDIO_DIRECTORY=self.directory))
        for filename in ("B01.mp3", "B02.mp3", "S05.wav", "S06.wav"):
            (self.directory / filename).write_bytes(b"test audio")

    def new_session(self, kind, category):
        return SearchSession.objects.create(id=uuid4(), kind=kind, category=category)

    def results(self, session):
        return self.client.get(reverse("search_session_detail", args=[session.pk])).json()

    def save(self, session, left, right, reason, winner="b"):
        response = self.client.post(
            reverse("search_session_comparisons", args=[session.pk]),
            {
                "id": uuid4(),
                "revision": session.revision,
                "left_id": left,
                "right_id": right,
                "winner": winner,
                "reason": reason,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def codes(self, payload):
        return [item["code"] for item in payload["items"]]

    def test_tempo_feedback_puts_selected_bgm_first_and_preserves_conditions_and_license(self):
        session = self.new_session("bgm", "wood_mallet")
        before = self.results(session)
        self.save(session, "B01", "B02", "話の邪魔にならない速さだから")

        after = self.results(session)

        self.assertEqual(self.codes(before), ["B01", "B02"])
        self.assertIsNone(before["feedback_ranking"])
        self.assertEqual(self.codes(after), ["B02", "B01"])
        self.assertEqual(after["session"], before["session"])
        self.assertEqual(after["match_reason"], before["match_reason"])
        self.assertEqual(after["items"][0], before["items"][1])
        self.assertEqual(after["items"][0]["license"]["status"], "verified")
        self.assertEqual(after["feedback_ranking"]["axis"], "tempo")
        self.assertIn("比較で選んだ音源", after["feedback_ranking"]["reasons"]["B02"])
        self.assertEqual(self.results(session), after)

    def test_tail_feedback_prioritizes_measured_candidates_and_keeps_unmeasured_candidates(self):
        session = self.new_session("sfx", "button")
        before = self.results(session)
        self.save(session, "S05", "S06", "押した後に響きが残るから")

        after = self.results(session)

        self.assertEqual(self.codes(before), ["S03", "S04", "S05", "S06"])
        self.assertEqual(self.codes(after), ["S06", "S05", "S03", "S04"])
        self.assertEqual(set(self.codes(after)), set(self.codes(before)))
        self.assertEqual(after["feedback_ranking"]["axis"], "tail")
        self.assertEqual(set(after["feedback_ranking"]["reasons"]), {"S05", "S06"})
        self.assertEqual(after["items"][0]["license"]["status"], "demo_only")

    def test_winner_a_sets_the_reference_even_when_it_is_second_in_default_order(self):
        session = self.new_session("bgm", "wood_mallet")
        self.save(session, "B02", "B01", "ゆっくりで使いやすい", winner="a")

        after = self.results(session)

        self.assertEqual(self.codes(after), ["B02", "B01"])
        self.assertEqual(after["latest_comparison"]["winner"], "a")

    def test_short_tail_still_uses_the_tail_axis(self):
        session = self.new_session("sfx", "button")
        for reason in ("余韻を短く抑えられるから", "余韻を、短く抑えられるから", "余韻が短いので好み",
                       "Aの余韻が短いので好み", "余韻が少し短いから", "短い余韻が好き"):
            with self.subTest(reason=reason):
                self.save(session, "S05", "S06", reason, winner="a")
                result = self.results(session)
                self.assertEqual(result["feedback_ranking"]["axis"], "tail")
                self.assertEqual(self.codes(result), ["S05", "S06", "S03", "S04"])

    def test_short_tail_comparison_keeps_legacy_behavior_after_refining_search(self):
        session = self.new_session("sfx", "button")
        reason = "余韻を短く抑えられるから"
        self.save(session, "S05", "S06", reason, winner="a")
        result = self.results(session)
        comparison = result["latest_comparison"]
        self.assertEqual(comparison["reason"], reason)
        self.assertEqual(self.results(session), result)

        response = self.client.patch(
            reverse("search_session_detail", args=[session.pk]),
            {"revision": session.revision, "category": ""}, format="json",
        )
        self.assertEqual(response.status_code, 200)
        refined = response.json()
        self.assertEqual(refined["session"]["revision"], 2)
        self.assertEqual(refined["latest_comparison"], comparison)
        self.assertEqual(refined["feedback_ranking"]["axis"], "tail")
        self.assertEqual(self.codes(refined)[:2], ["S05", "S06"])

    def test_unrecognized_or_multiple_axes_keep_default_order_and_record(self):
        session = self.new_session("bgm", "wood_mallet")
        for reason in ("雰囲気が合うから", "テンポと余韻が合うから"):
            with self.subTest(reason=reason):
                self.save(session, "B01", "B02", reason)

                result = self.results(session)
                self.assertEqual(self.codes(result), ["B01", "B02"])
                self.assertEqual(result["feedback_ranking"]["code"], "reason_not_supported")
                self.assertEqual(result["latest_comparison"]["reason"], reason)
        self.assertEqual(ComparisonFeedback.objects.count(), 2)

    def test_comparison_from_another_search_or_outside_current_results_does_not_affect_order(self):
        session = self.new_session("bgm", "wood_mallet")
        self.save(session, "B01", "B02", "テンポが合うから")

        other = self.results(self.new_session("bgm", "wood_mallet"))
        self.assertEqual(self.codes(other), ["B01", "B02"])
        self.assertIsNone(other["feedback_ranking"])

        url = reverse("search_session_detail", args=[session.pk])
        changed = self.client.patch(
            url, {"revision": session.revision, "category": "pop_piano"}, format="json"
        ).json()
        self.assertEqual(self.codes(changed), ["B03", "B04"])
        self.assertEqual(changed["feedback_ranking"]["code"], "pair_outside_results")

    def test_missing_axis_values_or_missing_audio_keep_default_order(self):
        session = self.new_session("bgm", "wood_mallet")
        self.save(session, "B01", "B02", "余韻が使いやすいから")
        no_measurement = self.results(session)
        self.assertEqual(self.codes(no_measurement), ["B01", "B02"])
        self.assertEqual(no_measurement["feedback_ranking"]["code"], "comparison_unavailable")

        self.save(session, "B01", "B02", "テンポが使いやすいから")
        (self.directory / "B02.mp3").unlink()
        no_audio = self.results(session)
        self.assertEqual(self.codes(no_audio), ["B01", "B02"])
        self.assertEqual(no_audio["feedback_ranking"]["code"], "comparison_unavailable")
