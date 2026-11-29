from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase


class DemoScenarioTests(APITestCase):
    fixtures = ["demo_audio"]

    def test_local_demo_api_sequence_with_csrf_and_no_network_connection(self):
        # The browser test verifies decoding of the actual MP3s separately.
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(DEMO_AUDIO_DIRECTORY=directory))
        for code in ("B01", "B02"):
            (directory / f"{code}.mp3").write_bytes(code.encode())

        # Fail if the Django scenario begins to require DNS or a socket connection.
        unavailable = AssertionError("The local demo tried to open a network connection")
        self.enterContext(patch("socket.getaddrinfo", side_effect=unavailable))
        self.enterContext(patch("socket.socket.connect", side_effect=unavailable))
        self.enterContext(patch("socket.socket.connect_ex", side_effect=unavailable))

        client = APIClient(enforce_csrf_checks=True)
        bootstrap = client.get(reverse("audio_search"))
        self.assertEqual(bootstrap.status_code, 200)
        origin = {
            "HTTP_ORIGIN": "http://testserver",
            "HTTP_X_CSRFTOKEN": bootstrap.cookies["csrftoken"].value,
        }

        clarification = client.post(
            reverse("search_clarification"), {"kind": "bgm", "preference": "明るい感じ"},
            format="json", **origin,
        )
        self.assertEqual(clarification.status_code, 200)
        answer = clarification.json()
        self.assertEqual((answer["action"], answer["code"]), ("ask", "category_needed"))
        filters = next(option["filters"] for option in answer["options"] if option["label"] == "木琴")
        session_id = uuid4()
        search = client.post(
            reverse("search_session_create"), {"id": session_id, **filters}, format="json", **origin,
        )
        self.assertEqual(search.status_code, 201)
        initial = search.json()
        conditions = initial["session"]
        self.assertEqual((conditions["kind"], conditions["category"]), ("bgm", "wood_mallet"))
        self.assertEqual([item["code"] for item in initial["items"]], ["B01", "B02"])
        for item in initial["items"]:
            preview = client.get(item["preview_url"])
            self.assertEqual(preview.status_code, 200)
            self.assertEqual(preview["Content-Type"], "audio/mpeg")
            self.assertEqual(b"".join(preview.streaming_content), item["code"].encode())

        feedback = client.post(
            reverse("search_session_listening_feedback", args=[session_id]),
            {"id": uuid4(), "revision": conditions["revision"], "text": "もう少しゆっくり"},
            format="json", **origin,
        )
        self.assertEqual(feedback.status_code, 201)
        conversation = feedback.json()
        self.assertEqual(conversation["session"], conditions)
        self.assertEqual(conversation["items"], list(reversed(initial["items"])))
        self.assertEqual(conversation["listening_ranking"]["reasons"]["B02"], "公式テンポは 84 BPM")

        pair = client.post(
            reverse("search_session_comparisons", args=[session_id]),
            {"id": uuid4(), "revision": conditions["revision"], "left_id": "B02", "right_id": "B01",
             "winner": "b", "reason": "テンポが映像に合うから"},
            format="json", **origin,
        )
        self.assertEqual(pair.status_code, 201)
        restored = client.get(reverse("search_session_detail", args=[session_id]))
        self.assertEqual(restored.status_code, 200)
        reopened = restored.json()
        self.assertEqual(reopened["session"], conditions)
        self.assertEqual(reopened["items"], initial["items"])
        self.assertEqual(reopened["latest_comparison"], pair.json())
        self.assertEqual(reopened["listening_history"], [conversation["submitted_feedback"]])
        self.assertEqual(reopened["feedback_ranking"]["axis"], "tempo")
        for item in reopened["items"]:
            self.assertEqual(item["license"]["name"], "CC BY 4.0")
            self.assertEqual(item["license"]["terms_url"], "https://otologic.jp/free/license")
