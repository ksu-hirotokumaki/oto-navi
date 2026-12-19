from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from .management.commands.import_catalog import Command
from .models import AudioItem, ComparisonFeedback, LicenseEvidence, SearchSession, Source


def catalog_document():
    return {
        "version": 1,
        "sources": [
            {"code": "source-one", "name": "配布元 One"},
            {"code": "source-two", "name": "配布元 Two"},
        ],
        "items": [
            {
                "code": "CAT-BGM-01",
                "source": "source-one",
                "external_id": "bgm/variation-01",
                "kind": "bgm",
                "category": "wood_mallet",
                "title": "検証用BGM",
                "creator": "作曲者A",
                "source_url": "https://audio.example.com/bgm/variation-01",
                "tags": ["穏やか", "木琴"],
                "description": "ナレーションを邪魔しにくい検証用メタデータ",
                "license": {
                    "name": "Test License 1.0",
                    "license_url": "https://audio.example.com/licenses/1.0",
                    "terms_url": "https://audio.example.com/terms",
                    "checked_at": "2026-11-30",
                },
            },
            {
                "code": "CAT-SFX-01",
                "source": "source-two",
                "external_id": "effects/item-01",
                "kind": "sfx",
                "category": "game_item",
                "title": "検証用効果音",
                "creator": "制作者B",
                "source_url": "https://sounds.example.org/effects/item-01",
                "tags": ["短い", "幻想的"],
                "description": "レアアイテム取得向けの検証用メタデータ",
                "license": None,
            },
        ],
    }


class ImportCommandMixin:
    def run_import(self, document, *, dry_run=False):
        return self.run_import_json(json.dumps(document, ensure_ascii=False), dry_run=dry_run)

    def run_import_json(self, text, *, dry_run=False):
        directory = Path(self.enterContext(TemporaryDirectory()))
        path = directory / "catalog.json"
        path.write_text(text, encoding="utf-8")
        output = StringIO()
        arguments = [path]
        if dry_run:
            arguments.append("--dry-run")
        call_command("import_catalog", *arguments, stdout=output)
        return output.getvalue()


class CatalogImportCommandTests(ImportCommandMixin, TestCase):
    def test_imports_two_sources_and_kinds_idempotently(self):
        output = self.run_import(catalog_document())

        self.assertIn("sources new=2 matched=0", output)
        self.assertIn("items new=2 matched=0", output)
        self.assertEqual(Source.objects.count(), 2)
        self.assertEqual(AudioItem.objects.count(), 2)
        bgm = AudioItem.objects.get(pk="CAT-BGM-01")
        self.assertEqual(bgm.external_id, "bgm/variation-01")
        self.assertEqual(bgm.tags, ["穏やか", "木琴"])
        self.assertEqual(bgm.description, "ナレーションを邪魔しにくい検証用メタデータ")
        self.assertEqual(bgm.license_evidence.checked_at.isoformat(), "2026-11-30")
        self.assertFalse(LicenseEvidence.objects.filter(item_id="CAT-SFX-01").exists())

        output = self.run_import(catalog_document())

        self.assertIn("sources new=0 matched=2", output)
        self.assertIn("items new=0 matched=2", output)
        self.assertEqual(Source.objects.count(), 2)
        self.assertEqual(AudioItem.objects.count(), 2)

    def test_dry_run_performs_validation_and_conflict_checks_without_writes(self):
        output = self.run_import(catalog_document(), dry_run=True)

        self.assertIn("dry-run", output)
        self.assertIn("sources new=2 matched=0", output)
        self.assertIn("items new=2 matched=0", output)
        self.assertEqual(Source.objects.count(), 0)
        self.assertEqual(AudioItem.objects.count(), 0)

    def test_imported_items_use_existing_search_and_license_contract(self):
        self.run_import(catalog_document())

        bgm = self.client.get(reverse("audio_search"), {"kind": "bgm"}).json()["items"]
        sfx = self.client.get(reverse("audio_search"), {"kind": "sfx"}).json()["items"]

        self.assertEqual([item["code"] for item in bgm], ["CAT-BGM-01"])
        self.assertEqual(bgm[0]["external_id"], "bgm/variation-01")
        self.assertEqual(bgm[0]["tags"], ["穏やか", "木琴"])
        self.assertEqual(bgm[0]["license"]["status"], "verified")
        self.assertIsNone(bgm[0]["preview_url"])
        self.assertEqual([item["code"] for item in sfx], ["CAT-SFX-01"])
        self.assertEqual(sfx[0]["license"]["status"], "needs_review")
        self.assertIsNone(sfx[0]["preview_url"])

    def test_imported_metadata_never_enables_a_demo_file_preview(self):
        document = catalog_document()
        document["sources"] = [{"code": "otologic", "name": "OtoLogic"}]
        document["items"] = [document["items"][0]]
        document["items"][0]["code"] = "B01"
        document["items"][0]["source"] = "otologic"
        audio_directory = Path(self.enterContext(TemporaryDirectory()))
        (audio_directory / "B01.mp3").write_bytes(b"must not be served")
        self.enterContext(override_settings(DEMO_AUDIO_DIRECTORY=audio_directory))

        self.run_import(document)

        item = self.client.get(reverse("audio_search"), {"kind": "bgm"}).json()["items"][0]
        self.assertEqual(item["code"], "B01")
        self.assertIsNone(item["preview_url"])

    def test_later_invalid_item_leaves_the_database_empty(self):
        document = catalog_document()
        document["items"][1]["kind"] = "voice"

        with self.assertRaisesMessage(CommandError, "items[1].kind"):
            self.run_import(document)

        self.assertEqual(Source.objects.count(), 0)
        self.assertEqual(AudioItem.objects.count(), 0)

    def test_rejects_input_duplicates_and_unknown_fields(self):
        cases = []
        duplicate_source = catalog_document()
        duplicate_source["sources"][1]["code"] = "source-one"
        cases.append((duplicate_source, "sources[1].code"))
        duplicate_item = catalog_document()
        duplicate_item["items"][1]["code"] = "CAT-BGM-01"
        cases.append((duplicate_item, "items[1].code"))
        duplicate_external_id = catalog_document()
        duplicate_external_id["items"][1]["source"] = "source-one"
        duplicate_external_id["items"][1]["external_id"] = "bgm/variation-01"
        cases.append((duplicate_external_id, "items[1].external_id"))
        unknown = catalog_document()
        unknown["items"][0]["preview_url"] = "https://audio.example.com/file.mp3"
        cases.append((unknown, "items[0].preview_url"))

        for document, position in cases:
            with self.subTest(position=position):
                with self.assertRaisesMessage(CommandError, position):
                    self.run_import(document)
                self.assertEqual(Source.objects.count(), 0)
                self.assertEqual(AudioItem.objects.count(), 0)

    def test_rejects_invalid_types_lengths_urls_dates_and_category_combinations(self):
        mutations = (
            (lambda value: value["items"][0].__setitem__("tags", "穏やか"), "items[0].tags"),
            (lambda value: value["items"][0].__setitem__("title", ""), "items[0].title"),
            (
                lambda value: value["items"][0].__setitem__("source_url", "http://example.com/a"),
                "items[0].source_url",
            ),
            (
                lambda value: value["items"][0]["license"].__setitem__("checked_at", "2026-02-30"),
                "items[0].license.checked_at",
            ),
            (
                lambda value: value["items"][0].__setitem__("category", "button"),
                "items[0].category",
            ),
            (lambda value: value.__setitem__("version", True), "$.version"),
        )
        for mutate, position in mutations:
            with self.subTest(position=position):
                document = deepcopy(catalog_document())
                mutate(document)
                with self.assertRaisesMessage(CommandError, position):
                    self.run_import(document)
                self.assertEqual(AudioItem.objects.count(), 0)

    def test_existing_license_evidence_is_preserved_when_reimport_declares_null(self):
        document = catalog_document()
        self.run_import(document)
        document["items"][0]["license"] = None

        output = self.run_import(document)

        self.assertIn("items new=0 matched=2", output)
        evidence = LicenseEvidence.objects.get(item_id="CAT-BGM-01")
        self.assertEqual(evidence.name, "Test License 1.0")

    def test_rejects_stored_content_mismatch_and_external_id_reuse_by_another_code(self):
        self.run_import(catalog_document())
        before = (Source.objects.count(), AudioItem.objects.count(), LicenseEvidence.objects.count())

        changed_title = catalog_document()
        changed_title["items"][0]["title"] = "別の題名"
        changed_code = catalog_document()
        changed_code["items"][0]["code"] = "CAT-BGM-OTHER"
        changed_source_name = catalog_document()
        changed_source_name["sources"][0]["name"] = "別の配布元名"
        for document, position in (
            (changed_title, "items[0].title"),
            (changed_code, "items[0].external_id"),
            (changed_source_name, "sources[0].name"),
        ):
            with self.subTest(position=position):
                with self.assertRaisesMessage(CommandError, position):
                    self.run_import(document)
                self.assertEqual(
                    (Source.objects.count(), AudioItem.objects.count(), LicenseEvidence.objects.count()),
                    before,
                )

    def test_save_failure_rolls_back_sources_items_and_evidence(self):
        with patch(
            "catalog.catalog_import.LicenseEvidence.objects.bulk_create",
            side_effect=IntegrityError("simulated failure"),
        ):
            with self.assertRaisesMessage(CommandError, "全件を取り消しました"):
                self.run_import(catalog_document())

        self.assertEqual(Source.objects.count(), 0)
        self.assertEqual(AudioItem.objects.count(), 0)
        self.assertEqual(LicenseEvidence.objects.count(), 0)

    def test_malformed_json_reports_line_and_column(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        path = directory / "broken.json"
        path.write_text('{\n  "version": 1,\n  "sources": [}\n', encoding="utf-8")

        with self.assertRaisesRegex(CommandError, r"broken\.json:3:\d+"):
            call_command("import_catalog", path)


class CatalogImportReviewTests(ImportCommandMixin, TestCase):
    def assert_cli_rejects_in_both_modes(self, raw_json, *diagnostics):
        directory = Path(self.enterContext(TemporaryDirectory()))
        path = directory / "rejected.json"
        path.write_text(raw_json, encoding="utf-8")
        messages = []
        for options in ([], ["--dry-run"]):
            with self.subTest(options=options):
                stdout, stderr = StringIO(), StringIO()
                command = Command(stdout=stdout, stderr=stderr, no_color=True)
                # Keep the test runner's database connection open after the CLI exits.
                with patch("django.core.management.base.connections.close_all"):
                    with self.assertNumQueries(0), self.assertRaises(SystemExit) as exit_error:
                        command.run_from_argv(["manage.py", "import_catalog", str(path), *options])
                self.assertNotEqual(exit_error.exception.code, 0)
                message = stderr.getvalue()
                self.assertIn(f"CommandError: {path}", message)
                for expected in diagnostics:
                    self.assertIn(expected, message)
                self.assertEqual(stdout.getvalue(), "")
                self.assertFalse(Source.objects.exists())
                self.assertFalse(AudioItem.objects.exists())
                self.assertFalse(LicenseEvidence.objects.exists())
                messages.append(message)
        if len(messages) == 2:
            self.assertEqual(messages[0], messages[1])

    def test_rejects_duplicate_keys_in_raw_json(self):
        self.assert_cli_rejects_in_both_modes(
            '{"version": 2, "version": 1, "sources": [], "items": []}',
            "$", '"version"', "重複",
        )
        self.assert_cli_rejects_in_both_modes(
            r"""{
              "version": 1,
              "sources": [{"code": "example", "name": "配布元"}],
              "items": [{
                "code": "B01", "co\u0064e": "CAT-BGM-01",
                "source": "example", "external_id": "bgm-01", "kind": "bgm",
                "title": "素材", "creator": "作者",
                "source_url": "https://example.com/audio/bgm-01", "license": null
              }]
            }""",
            "items[0]", '"code"', "重複",
        )

    def test_rejects_lone_surrogates_before_database_access(self):
        for value in ("\ud800", "\udfff"):
            with self.subTest(value=ascii(value)):
                document = catalog_document()
                document["items"][1]["title"] = value
                self.assert_cli_rejects_in_both_modes(
                    json.dumps(document), "items[1].title", "サロゲート",
                )

    def test_rejects_an_integer_with_5000_digits_as_a_command_error(self):
        self.assert_cli_rejects_in_both_modes(
            '{"version": ' + "9" * 5000 + ', "sources": [], "items": []}', "JSON",
        )

    def test_accepts_japanese_and_emoji_in_dry_run_and_import(self):
        document = catalog_document()
        document["items"][0]["title"] = "検証用の木琴🎵"
        document["items"][0]["tags"] = ["穏やか", "🎹"]
        # Exercise a JSON surrogate pair as well as literal Japanese and emoji.
        escaped = json.dumps(document, ensure_ascii=True)
        literal = json.dumps(document, ensure_ascii=False)
        dry_run = self.run_import_json(escaped, dry_run=True)
        self.assertFalse(AudioItem.objects.exists())
        self.assertEqual(dry_run.replace("dry-run:", "import:"), self.run_import_json(literal))
        self.assertIn("items new=0 matched=2", self.run_import_json(escaped))
        item = AudioItem.objects.get(pk="CAT-BGM-01")
        self.assertEqual((item.title, item.tags), ("検証用の木琴🎵", ["穏やか", "🎹"]))

    def imported_s05(self, *, with_evidence):
        self.assertFalse(AudioItem.objects.exists())
        document = catalog_document()
        document["sources"] = [{"code": "otonavi-demo", "name": "OtoNavi"}]
        item = document["items"][1]
        item.update(code="S05", source="otonavi-demo", category="button")
        if with_evidence:
            item["license"] = document["items"][0]["license"]
        document["items"] = [item]
        audio_directory = Path(self.enterContext(TemporaryDirectory()))
        (audio_directory / "S05.wav").write_bytes(b"test-only audio placeholder")
        self.enterContext(override_settings(DEMO_AUDIO_DIRECTORY=audio_directory))

        self.run_import(document)

        response = self.client.get(reverse("audio_search"), {"kind": "sfx", "category": "button"})
        self.assertEqual(response.status_code, 200)
        result, = response.json()["items"]
        self.assertEqual(result["code"], "S05")
        self.assertIsNone(result["preview_url"])
        self.assertEqual(self.client.get(reverse("audio_preview", args=["S05"])).status_code, 404)
        return result["license"]

    def test_imported_s05_without_evidence_needs_review(self):
        self.assertEqual(self.imported_s05(with_evidence=False), {
            "status": "needs_review", "reason": "利用条件の確認記録がありません。",
        })

    def test_imported_s05_with_evidence_is_verified(self):
        self.assertEqual(self.imported_s05(with_evidence=True), {
            "status": "verified",
            "name": "Test License 1.0",
            "license_url": "https://audio.example.com/licenses/1.0",
            "terms_url": "https://audio.example.com/terms",
            "checked_at": "2026-11-30",
            "credit": "「検証用効果音」／制作者B／Test License 1.0",
        })

    def test_rejects_audio_file_urls_in_both_modes(self):
        for path in (
            "clip.wav", "clip.MP3?download=1", "clip.ogg#play",
            "clip%2E%46lAc?x=1", "clip.m4a",
        ):
            with self.subTest(path=path):
                document = catalog_document()
                document["items"][1]["source_url"] = f"https://example.com/{path}"
                self.assert_cli_rejects_in_both_modes(
                    json.dumps(document), "items[1].source_url", "素材ページ",
                )

    def test_accepts_an_https_source_page_url_with_an_extension_in_the_query(self):
        document = catalog_document()
        url = "https://example.com/audio/clip.mp3.html?track=clip.wav"
        document["items"][1]["source_url"] = url
        self.assertIn("items new=2 matched=0", self.run_import(document, dry_run=True))
        self.assertFalse(AudioItem.objects.exists())
        self.assertIn("items new=2 matched=0", self.run_import(document))
        self.assertEqual(AudioItem.objects.get(pk="CAT-SFX-01").source_url, url)


class CatalogImportConflictTests(ImportCommandMixin, TestCase):
    fixtures = ["demo_audio"]

    def test_existing_code_collision_preserves_catalog_and_history(self):
        session = SearchSession.objects.create(id=uuid4(), kind="bgm", category="wood_mallet")
        comparison = ComparisonFeedback.objects.create(
            id=uuid4(),
            session=session,
            revision=1,
            left_item_id="B01",
            right_item_id="B02",
            winner="a",
            reason="既存履歴",
        )
        document = catalog_document()
        document["items"][0]["code"] = "B01"
        before = (Source.objects.count(), AudioItem.objects.count(), LicenseEvidence.objects.count())

        with self.assertRaisesMessage(CommandError, "items[0].code"):
            self.run_import(document)

        self.assertEqual(
            (Source.objects.count(), AudioItem.objects.count(), LicenseEvidence.objects.count()), before
        )
        comparison.refresh_from_db()
        self.assertEqual((comparison.left_item_id, comparison.right_item_id), ("B01", "B02"))

    def test_dry_run_rejects_existing_code_collision_without_writes(self):
        document = catalog_document()
        document["items"][0]["code"] = "B01"
        before = (Source.objects.count(), AudioItem.objects.count())

        with self.assertRaisesMessage(CommandError, "items[0].code"):
            self.run_import(document, dry_run=True)

        self.assertEqual((Source.objects.count(), AudioItem.objects.count()), before)

    def test_database_enforces_source_external_id_uniqueness(self):
        source = Source.objects.get(pk="otologic")
        AudioItem.objects.create(
            code="UNIQUE-01",
            source=source,
            external_id="shared-id",
            kind="bgm",
            title="一つ目",
            creator="作者",
            source_url="https://example.com/one",
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            AudioItem.objects.create(
                code="UNIQUE-02",
                source=source,
                external_id="shared-id",
                kind="bgm",
                title="二つ目",
                creator="作者",
                source_url="https://example.com/two",
            )


class CatalogMetadataMigrationTests(TransactionTestCase):
    migrate_from = ("catalog", "0005_listening_feedback")
    migrate_to = ("catalog", "0006_audioitem_catalog_metadata")

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        old_apps = executor.loader.project_state([self.migrate_from]).apps
        SourceModel = old_apps.get_model("catalog", "Source")
        AudioItemModel = old_apps.get_model("catalog", "AudioItem")
        SessionModel = old_apps.get_model("catalog", "SearchSession")
        ComparisonModel = old_apps.get_model("catalog", "ComparisonFeedback")

        source = SourceModel.objects.create(code="legacy", name="既存配布元")
        left = AudioItemModel.objects.create(
            code="OLD-01",
            source=source,
            kind="bgm",
            category="wood_mallet",
            title="既存素材1",
            creator="既存作者",
            source_url="https://example.com/old-01",
        )
        right = AudioItemModel.objects.create(
            code="OLD-02",
            source=source,
            kind="bgm",
            category="wood_mallet",
            title="既存素材2",
            creator="既存作者",
            source_url="https://example.com/old-02",
        )
        self.session_id = uuid4()
        session = SessionModel.objects.create(
            id=self.session_id, kind="bgm", category="wood_mallet", revision=1
        )
        self.comparison_id = uuid4()
        ComparisonModel.objects.create(
            id=self.comparison_id,
            session=session,
            revision=1,
            left_item=left,
            right_item=right,
            winner="a",
            reason="移行前の比較",
        )

        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_to])
        self.apps = executor.loader.project_state([self.migrate_to]).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_existing_items_and_relations_survive_with_safe_defaults(self):
        AudioItemModel = self.apps.get_model("catalog", "AudioItem")
        ComparisonModel = self.apps.get_model("catalog", "ComparisonFeedback")
        SessionModel = self.apps.get_model("catalog", "SearchSession")

        item = AudioItemModel.objects.get(pk="OLD-01")
        comparison = ComparisonModel.objects.get(pk=self.comparison_id)

        self.assertIsNone(item.external_id)
        self.assertEqual(item.tags, [])
        self.assertEqual(item.description, "")
        self.assertEqual((comparison.left_item_id, comparison.right_item_id), ("OLD-01", "OLD-02"))
        self.assertTrue(SessionModel.objects.filter(pk=self.session_id).exists())
