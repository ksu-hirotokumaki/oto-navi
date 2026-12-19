from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import AudioItem, ComparisonFeedback, LicenseEvidence


class CatalogPreviewTests(APITestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.catalog_dir = self.root / "catalog"
        self.catalog_dir.mkdir()
        self.manifest = self.root / "previews.json"
        self.enterContext(override_settings(
            DEMO_AUDIO_DIRECTORY=self.root, CATALOG_PREVIEW_MANIFEST=self.manifest,
        ))
        self.code = "TEST-CLICK-A"
        self.other = "TEST-CLICK-B"
        self.source_url = "https://example.org/sounds/pack"
        self.license_name = "Test License"
        self.license_url = "https://example.org/license"
        self.terms_url = "https://example.org/terms"
        self.checked_at = "2026-11-30"
        self.data = b"test-only preview bytes"
        self.records = {}
        items = []
        for code in (self.code, self.other):
            external_id = f"example-pack/{code}"
            self.records[code] = {
                "source": "test-source", "external_id": external_id,
                "source_url": self.source_url, "license_name": self.license_name,
                "license_url": self.license_url, "permission_url": self.terms_url,
                "checked_at": self.checked_at, "format": "ogg",
                "sha256": sha256(self.data).hexdigest(),
            }
            items.append({
                "code": code, "source": "test-source", "external_id": external_id,
                "source_url": self.source_url, "kind": "sfx", "category": "button",
                "title": code, "creator": "Test Creator",
                "license": {
                    "name": self.license_name, "license_url": self.license_url,
                    "terms_url": self.terms_url, "checked_at": self.checked_at,
                },
            })
            (self.catalog_dir / f"{code}.ogg").write_bytes(self.data)

        catalog = self.root / "catalog.json"
        catalog.write_text(json.dumps({
            "version": 1, "sources": [{"code": "test-source", "name": "Test Source"}],
            "items": items,
        }), encoding="utf-8")
        call_command("import_catalog", catalog, stdout=StringIO())
        self.write_records(self.records)
        self.audio = self.catalog_dir / f"{self.code}.ogg"
        self.preview_url = reverse("audio_preview", args=[self.code])

    def write_records(self, records):
        self.manifest.write_text(json.dumps(records), encoding="utf-8")

    def search_result(self, code):
        response = self.client.get(reverse("audio_search"), {"kind": "sfx", "category": "button"})
        self.assertEqual(response.status_code, 200)
        return next((item for item in response.json()["items"] if item["code"] == code), None)

    def assert_preview_unavailable(self):
        item = self.search_result(self.code)
        if item is not None:
            self.assertIsNone(item["preview_url"])
        self.assertEqual(self.client.get(self.preview_url).status_code, 404)

    def save_comparison(self):
        session_id = uuid4()
        session_response = self.client.post(
            reverse("search_session_create"),
            {"id": str(session_id), "kind": "sfx", "category": "button"}, format="json",
        )
        self.assertEqual(session_response.status_code, 201)
        fields = {
            "id": str(uuid4()), "revision": session_response.json()["session"]["revision"],
            "left_id": self.code, "right_id": self.other, "winner": "a", "reason": "テスト用",
        }
        return self.client.post(
            reverse("search_session_comparisons", args=[session_id]), fields, format="json",
        )

    def test_matching_file_is_advertised_served_and_available_for_comparison(self):
        self.assertEqual(self.search_result(self.code)["preview_url"], self.preview_url)
        preview = self.client.get(self.preview_url)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview["Content-Type"], "audio/ogg")
        self.assertIn("no-store", preview["Cache-Control"])
        self.assertEqual(b"".join(preview.streaming_content), self.data)

        comparison = self.save_comparison()
        self.assertEqual(comparison.status_code, 201)
        self.assertEqual(ComparisonFeedback.objects.get().left_item_id, self.code)

    def test_inactive_item_is_not_listed_or_served(self):
        AudioItem.objects.filter(pk=self.code).update(is_active=False)
        self.assertIsNone(self.search_result(self.code))
        self.assert_preview_unavailable()

    def test_missing_preview_record_or_file_preserves_metadata_and_license(self):
        self.write_records({self.other: self.records[self.other]})
        self.assert_preview_unavailable()
        self.write_records(self.records)
        self.audio.unlink()
        self.assert_preview_unavailable()
        result = self.search_result(self.code)
        self.assertEqual(result["license"]["status"], "verified")
        self.assertEqual(result["source_url"], self.source_url)
        self.assertEqual(result["creator"], "Test Creator")
        self.assertEqual(self.save_comparison().status_code, 400)

    def test_invalid_records_fail_closed(self):
        for field, value in (
            ("source", "different-source"),
            ("external_id", "different-id"),
            ("source_url", "https://example.org/other"),
            ("license_name", ""),
            ("license_url", ""),
            ("permission_url", "https://example.org/other-terms"),
            ("permission_url", "http://example.org/terms"),
            ("checked_at", "2026-11-31"),
            ("format", "flac"),
            ("format", "../ogg"),
            ("sha256", "incorrect"),
            ("path", "../file.ogg"),
        ):
            with self.subTest(field=field, value=value):
                self.write_records({self.code: {**self.records[self.code], field: value}})
                self.assert_preview_unavailable()
        self.manifest.write_text('{"duplicate": {}, "duplicate": {}}', encoding="utf-8")
        self.assert_preview_unavailable()
        self.manifest.write_text('{"unfinished":', encoding="utf-8")
        self.assert_preview_unavailable()

    def test_unverified_license_cannot_be_previewed(self):
        LicenseEvidence.objects.filter(item_id=self.code).update(terms_url="http://example.org")
        self.assertEqual(self.search_result(self.code)["license"]["status"], "needs_review")
        self.assert_preview_unavailable()
        LicenseEvidence.objects.filter(item_id=self.code).delete()
        self.assert_preview_unavailable()

    def test_rejects_file_and_catalog_directory_symlinks(self):
        outside_file = self.root / "outside.ogg"
        outside_file.write_bytes(self.data)
        self.audio.unlink()
        self.audio.symlink_to(outside_file)
        self.assert_preview_unavailable()
        self.audio.unlink()
        self.audio.write_bytes(self.data)

        outside_dir = self.catalog_dir.rename(self.root / "outside-catalog")
        self.catalog_dir.symlink_to(outside_dir, target_is_directory=True)
        self.assert_preview_unavailable()

    def test_replaced_file_is_not_served_or_accepted_for_new_comparison(self):
        self.audio.write_bytes(b"other unreviewed audio")
        # Search checks availability. Serving and new comparisons also check content.
        self.assertEqual(self.search_result(self.code)["preview_url"], self.preview_url)
        self.assertEqual(self.client.get(self.preview_url).status_code, 404)
        self.assertEqual(self.save_comparison().status_code, 400)
        self.assertFalse(ComparisonFeedback.objects.exists())
