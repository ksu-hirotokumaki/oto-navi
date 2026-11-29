from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import AudioItem, LicenseEvidence


class AudioPreviewTests(APITestCase):
    fixtures = ["demo_audio"]

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(DEMO_AUDIO_DIRECTORY=self.directory))
        self.file = self.directory / "B01.mp3"
        self.file.write_bytes(b"audio fixture")

    def preview_url(self, code):
        return reverse("audio_preview", kwargs={"code": code})

    def catalog_items(self):
        data = self.client.get(reverse("audio_search")).json()["items"]
        return {item["code"]: item for item in data}

    def test_only_a_placed_and_approved_file_is_advertised_and_served(self):
        (self.directory / "S03.mp3").write_bytes(b"unapproved audio")

        items = self.catalog_items()
        self.assertEqual(items["B01"]["preview_url"], self.preview_url("B01"))
        self.assertIsNone(items["B02"]["preview_url"])
        self.assertIsNone(items["S03"]["preview_url"])

        response = self.client.get(self.preview_url("B01"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "audio/mpeg")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(b"".join(response.streaming_content), b"audio fixture")
        for code in ("B02", "S03", "unknown"):
            with self.subTest(code=code):
                response = self.client.get(self.preview_url(code))
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_item_without_confirmed_license_cannot_be_played(self):
        LicenseEvidence.objects.filter(item_id="B01").delete()

        self.assertIsNone(self.catalog_items()["B01"]["preview_url"])
        self.assertEqual(
            self.client.get(self.preview_url("B01")).status_code, status.HTTP_404_NOT_FOUND
        )

    def test_inactive_audio_cannot_be_played_by_direct_link(self):
        AudioItem.objects.filter(pk="B01").update(is_active=False)

        self.assertNotIn("B01", self.catalog_items())
        self.assertEqual(
            self.client.get(self.preview_url("B01")).status_code, status.HTTP_404_NOT_FOUND
        )

    def test_preview_does_not_read_symbolic_links(self):
        self.file.unlink()
        target = self.directory / "other.txt"
        target.write_bytes(b"unrelated local file")
        self.file.symlink_to(target)

        self.assertIsNone(self.catalog_items()["B01"]["preview_url"])
        self.assertEqual(
            self.client.get(self.preview_url("B01")).status_code, status.HTTP_404_NOT_FOUND
        )

    def test_preview_is_read_only(self):
        self.assertEqual(
            self.client.post(self.preview_url("B01")).status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
