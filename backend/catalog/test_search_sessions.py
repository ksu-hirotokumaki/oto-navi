from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from .models import SearchSession
from .search import search_audio_items
from .session_use_cases import refine_search


class SearchSessionTests(APITestCase):
    fixtures = ["demo_audio"]

    def setUp(self):
        self.create_url = reverse("search_session_create")
        self.session_id = uuid4()
        self.detail_url = reverse("search_session_detail", args=[self.session_id])

    def start_search(self, **changes):
        filters = {"kind": "bgm", "category": "wood_mallet"} | changes
        return self.client.post(
            self.create_url, {"id": self.session_id, **filters}, format="json"
        )

    def update_search(self, revision=1, **changes):
        return self.client.patch(
            self.detail_url, {"revision": revision, **changes}, format="json"
        )

    def test_create_refine_and_reload_without_losing_the_selected_kind(self):
        created = self.start_search()
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual([item["code"] for item in created.json()["items"]], ["B01", "B02"])

        refined = self.update_search(category="pop_piano")
        self.assertEqual(refined.status_code, status.HTTP_200_OK)
        payload = refined.json()
        self.assertEqual(payload["session"], {
            "id": str(self.session_id), "kind": "bgm", "category": "pop_piano", "revision": 2,
        })
        self.assertEqual([item["code"] for item in payload["items"]], ["B03", "B04"])
        self.assertEqual(payload["items"][0]["license"]["status"], "verified")
        reloaded = self.client.get(self.detail_url)
        self.assertEqual(reloaded.json(), payload)
        self.assertIn("no-store", reloaded["Cache-Control"])

    def test_only_explicit_blank_clears_a_filter(self):
        self.start_search()

        result = self.update_search(category="").json()

        self.assertEqual(result["session"]["kind"], "bgm")
        self.assertEqual(result["session"]["category"], "")
        self.assertEqual([item["code"] for item in result["items"]], ["B01", "B02", "B03", "B04"])

    def test_sessions_are_independent_and_unknown_ids_return_404(self):
        self.start_search()
        other_id = uuid4()
        other = self.client.post(
            self.create_url, {"id": other_id, "kind": "sfx", "category": "button"}, format="json"
        )
        self.assertEqual(other.status_code, status.HTTP_201_CREATED)
        self.update_search(category="pop_piano")

        self.assertEqual(SearchSession.objects.get(pk=other_id).category, "button")
        unknown = reverse("search_session_detail", args=[uuid4()])
        self.assertEqual(self.client.get(unknown).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.patch(unknown, {"revision": 1, "category": ""}, format="json").status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_invalid_partial_changes_leave_saved_filters_and_revision_alone(self):
        self.start_search()
        for changes in ({"kind": "sfx"}, {"category": "button"}, {"kind": "unknown"},
                        {"category_typo": ""}, {}):
            with self.subTest(changes=changes):
                self.assertEqual(self.update_search(**changes).status_code, status.HTTP_400_BAD_REQUEST)

        session = SearchSession.objects.get(pk=self.session_id)
        self.assertEqual((session.kind, session.category, session.revision), ("bgm", "wood_mallet", 1))

    def test_retried_creation_with_the_same_id_does_not_duplicate_a_session(self):
        first = self.start_search()
        retry = self.start_search()
        collision = self.start_search(category="pop_piano")

        self.assertEqual(retry.status_code, status.HTTP_200_OK)
        self.assertEqual(retry.json(), first.json())
        self.assertEqual(collision.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(SearchSession.objects.count(), 1)

    def test_stale_revision_cannot_overwrite_a_newer_search(self):
        self.start_search()
        self.update_search(category="pop_piano")

        stale = self.update_search(category="")

        self.assertEqual(stale.status_code, status.HTTP_409_CONFLICT)
        session = SearchSession.objects.get(pk=self.session_id)
        self.assertEqual((session.category, session.revision), ("pop_piano", 2))

    def test_conditional_write_rejects_an_update_that_raced_with_the_search(self):
        self.start_search()

        def another_update(**filters):
            SearchSession.objects.filter(pk=self.session_id).update(category="", revision=2)
            return search_audio_items(**filters)

        with patch("catalog.session_use_cases.search_audio_items", side_effect=another_update):
            response = self.update_search(category="pop_piano")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        session = SearchSession.objects.get(pk=self.session_id)
        self.assertEqual((session.category, session.revision), ("", 2))

    def test_search_failure_leaves_the_previous_conditions_saved(self):
        self.start_search()
        session = SearchSession.objects.get(pk=self.session_id)

        with patch("catalog.session_use_cases.search_audio_items", side_effect=DatabaseError):
            with self.assertRaises(DatabaseError):
                refine_search(session, 1, {"category": "pop_piano"})

        session.refresh_from_db()
        self.assertEqual((session.category, session.revision), ("wood_mallet", 1))

    def test_writes_require_a_same_origin_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        payload = {"id": self.session_id, "kind": "bgm"}
        bootstrap = client.get(reverse("audio_search"))
        token = bootstrap.cookies["csrftoken"].value

        missing_token = client.post(self.create_url, payload, format="json")
        wrong_origin = client.post(
            self.create_url, payload, format="json",
            HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN="https://example.com",
        )
        origin = {"HTTP_ORIGIN": "http://testserver"}
        created = client.post(
            self.create_url, payload, format="json", HTTP_X_CSRFTOKEN=token, **origin
        )
        missing_update_token = client.patch(
            self.detail_url, {"revision": 1, "category": "wood_mallet"}, format="json", **origin
        )
        updated = client.patch(
            self.detail_url, {"revision": 1, "category": "wood_mallet"},
            format="json", HTTP_X_CSRFTOKEN=token, **origin,
        )

        self.assertEqual(missing_token.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(wrong_origin.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(missing_update_token.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
