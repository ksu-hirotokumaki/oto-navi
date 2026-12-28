from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from .agent_responses import (
    MAX_ARGUMENT_BYTES, TIMEOUT_SECONDS, ResponsesClient, ResponsesRateLimited, ResponsesUnavailable,
)
from .models import AudioItem, ComparisonFeedback, ListeningFeedback, SearchSession


DATA_DIR = Path(__file__).with_name("data")
PREVIEW_BYTES = b"temporary preview fixture"


def function_call(name, arguments):
    return {
        "type": "function_call",
        "status": "completed",
        "call_id": "call_fixture",
        "name": name,
        "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments),
    }


def completed(*output):
    return {"status": "completed", "output": list(output)}


def search_response(*, kind=None, category=None):
    return completed(function_call("search_audio", {"kind": kind, "category": category}))


class ExplorationAgentTests(APITestCase):
    fixtures = ["demo_audio", "demo_button_audio"]

    @classmethod
    def setUpTestData(cls):
        call_command("import_catalog", DATA_DIR / "catalog-02a.json", stdout=StringIO())

    def setUp(self):
        self.url = reverse("search_agent")
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.manifest = self.root / "catalog-previews.json"
        self.enterContext(override_settings(
            DEMO_AUDIO_DIRECTORY=self.root, CATALOG_PREVIEW_MANIFEST=self.manifest,
        ))
        blocked = AssertionError("AI-01A test attempted a network connection")
        self.enterContext(patch("socket.getaddrinfo", side_effect=blocked))
        self.enterContext(patch("socket.socket.connect", side_effect=blocked))
        self.enterContext(patch("socket.socket.connect_ex", side_effect=blocked))

    def mocked_post(self, reply=None, *, error=None, **data):
        mock = Mock(spec=ResponsesClient)
        mock.create_response.return_value = reply
        mock.create_response.side_effect = error
        with patch("catalog.exploration_agent_views.get_responses_client", return_value=mock):
            response = self.client.post(self.url, {"preference": "音を探したい"} | data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        mock.create_response.assert_called_once()
        return response.json(), mock.create_response.call_args.kwargs

    def install_test_previews(self, *codes):
        directory = self.root / "catalog"
        directory.mkdir()
        original = json.loads((DATA_DIR / "catalog-02a-previews.json").read_text(encoding="utf-8"))
        approvals = {}
        for code in codes:
            approvals[code] = original[code] | {"sha256": sha256(PREVIEW_BYTES).hexdigest()}
            (directory / f'{code}.{approvals[code]["format"]}').write_bytes(PREVIEW_BYTES)
        self.manifest.write_text(json.dumps(approvals), encoding="utf-8")

    def assert_no_saved_search(self):
        for model in (SearchSession, ComparisonFeedback, ListeningFeedback):
            self.assertFalse(model.objects.exists())

    def test_bgm_and_effect_search_reuse_existing_results_and_preview_contract(self):
        self.install_test_previews("CAT2-B01", "CAT2-S03")
        for reply, data, filters, ready, missing in (
            (search_response(kind="bgm"), {"preference": "BGMを探す"},
             {"kind": "bgm", "category": ""}, "CAT2-B01", "CAT2-B02"),
            (search_response(category="button"), {"preference": "ボタン操作の音"},
             {"kind": "sfx", "category": "button"}, "CAT2-S03", "CAT2-S04"),
        ):
            with self.subTest(kind=filters["kind"]):
                result, _ = self.mocked_post(reply, **data)
                self.assertEqual(result["action"], "search")
                self.assertEqual(result["filters"], filters)
                manual = self.client.get(reverse("audio_search"), filters)
                self.assertEqual(result["results"], manual.json())
                items = {item["code"]: item for item in result["results"]["items"]}
                reference = AudioItem.objects.get(pk=ready)
                self.assertEqual(items[ready]["creator"], reference.creator)
                self.assertEqual(items[ready]["source_url"], reference.source_url)
                evidence = reference.license_evidence
                self.assertEqual(items[ready]["license"]["terms_url"], evidence.terms_url)
                self.assertEqual(items[ready]["license"]["checked_at"], evidence.checked_at.isoformat())
                self.assertEqual(items[ready]["preview_url"], reverse("audio_preview", args=[ready]))
                self.assertIsNone(items[missing]["preview_url"])
                preview = self.client.get(items[ready]["preview_url"])
                self.assertEqual(preview.status_code, 200)
                self.assertEqual(b"".join(preview.streaming_content), PREVIEW_BYTES)

        (self.root / "catalog" / "CAT2-S03.ogg").unlink()
        result, _ = self.mocked_post(search_response(category="button"))
        item = next(item for item in result["results"]["items"] if item["code"] == "CAT2-S03")
        self.assertIsNone(item["preview_url"])
        self.assertEqual(item["license"]["status"], "verified")
        self.assert_no_saved_search()

    def test_request_allows_two_strict_functions_in_one_bounded_round(self):
        reply = completed(
            {"type": "reasoning", "summary": []},
            function_call("search_audio", {"kind": None, "category": None}),
        )
        result, sent = self.mocked_post(
            reply, kind="bgm", category="wood_mallet", preference="　映像に合う木琴　",
        )
        self.assertEqual(result["filters"], {"kind": "bgm", "category": "wood_mallet"})
        self.assertEqual(result["action"], "search")
        self.assertEqual(sent["timeout"], TIMEOUT_SECONDS)
        request = sent["request"]
        self.assertLessEqual(request["max_output_tokens"], 512)
        self.assertFalse(request["store"])
        self.assertFalse(request["parallel_tool_calls"])
        self.assertEqual(request["tool_choice"], "required")
        self.assertEqual(len(request["input"]), 1)
        self.assertEqual(request["input"][0]["role"], "user")
        self.assertEqual(json.loads(request["input"][0]["content"]), {
            "preference": "映像に合う木琴", "filters": {"kind": "bgm", "category": "wood_mallet"},
        })
        self.assertNotIn("映像に合う木琴", request["instructions"])
        tools = {tool["name"]: tool for tool in request["tools"]}
        self.assertEqual(set(tools), {"search_audio", "ask_clarification"})
        for tool in tools.values():
            self.assertEqual(tool["type"], "function")
            self.assertTrue(tool["strict"])
            self.assertFalse(tool["parameters"]["additionalProperties"])
            self.assertCountEqual(tool["parameters"]["required"], tool["parameters"]["properties"])
        self.assertIn(None, tools["search_audio"]["parameters"]["properties"]["kind"]["enum"])

    def test_empty_result_is_a_search_with_existing_empty_reason(self):
        AudioItem.objects.filter(category="pop_piano").update(is_active=False)
        result, _ = self.mocked_post(search_response(category="pop_piano"))
        self.assertEqual(result["action"], "search")
        self.assertEqual(result["filters"], {"kind": "bgm", "category": "pop_piano"})
        self.assertEqual(result["results"]["items"], [])
        self.assertEqual(result["results"]["empty_reason"], "no_matches")

    def test_follow_up_preserves_original_preference_question_answer_and_filters(self):
        for preference, filters, reply, answer in (
            ("ボタン操作の音", {"kind": "sfx", "category": "button"},
             search_response(kind="bgm"), "はい"),
            ("ピアノの音は避けたい。".ljust(200, "音"), {"kind": "bgm", "category": "wood_mallet"},
             completed(function_call("ask_clarification", {"dimension": "usage"})), "会場で使います"),
        ):
            with self.subTest(kind=filters["kind"], preference_length=len(preference)):
                question, _ = self.mocked_post(reply, preference=preference, **filters)
                self.assertEqual(question["action"], "ask")
                follow_up = {"question": question["question"], "answer": answer}
                result, sent = self.mocked_post(
                    search_response(), preference=preference, follow_up=follow_up, **filters,
                )
                self.assertEqual(result["action"], "search")
                self.assertEqual(result["filters"], filters)
                self.assertEqual(json.loads(sent["request"]["input"][0]["content"]), {
                    "preference": preference, "filters": filters, "follow_up": follow_up,
                })
                self.assertNotIn(answer, sent["request"]["instructions"])
                self.assertTrue(result["results"]["items"])
        self.assert_no_saved_search()

    def test_follow_up_text_lengths_are_validated_separately(self):
        text = "音" * 200
        follow_up = {"question": text, "answer": text}
        result, sent = self.mocked_post(
            search_response(kind="bgm"), preference=text, follow_up=follow_up,
        )
        self.assertEqual(result["action"], "search")
        self.assertEqual(json.loads(sent["request"]["input"][0]["content"])["follow_up"], follow_up)

    def test_ambiguous_or_conflicting_reply_asks_once_without_any_database_queries(self):
        for reply, data, question in (
            (completed(function_call("ask_clarification", {"dimension": "kind"})), {},
             "BGMと効果音のどちらを探していますか？"),
            (completed(function_call("ask_clarification", {"dimension": "kind"})),
             {"category": "button"}, "どんな場面で使う音を探していますか？"),
            (completed(function_call("ask_clarification", {"dimension": "category"})),
             {"kind": "bgm", "category": "wood_mallet"}, "どんな場面で使う音を探していますか？"),
            (search_response(), {}, "BGMと効果音のどちらを探していますか？"),
            (search_response(kind="sfx", category="button"), {"kind": "bgm", "category": "wood_mallet"},
             "選択済みの検索条件を変更しますか？"),
            (search_response(category="pop_piano"), {"category": "wood_mallet"},
             "選択済みの検索条件を変更しますか？"),
            (search_response(category="button"), {"kind": "bgm"}, "選択済みの検索条件を変更しますか？"),
            (search_response(kind="bgm"), {"category": "button"}, "選択済みの検索条件を変更しますか？"),
        ):
            with self.subTest(data=data, reply=reply):
                with self.assertNumQueries(0):
                    result, _ = self.mocked_post(reply, **data)
                self.assertEqual(result, {
                    "action": "ask", "filters": {"kind": "", "category": ""} | data, "question": question,
                })
                self.assertEqual(result["question"].count("？"), 1)
        self.assert_no_saved_search()

    def test_invalid_model_output_falls_back_without_queries_or_echoing_it(self):
        good = function_call("search_audio", {"kind": "bgm", "category": "wood_mallet"})
        refused = {"type": "message", "content": [{"type": "refusal", "refusal": "raw provider text"}]}
        cases = {
            "no response": None,
            "empty output": completed(),
            "wrong output type": {"status": "completed", "output": {}},
            "reasoning only": completed({"type": "reasoning", "summary": []}),
            "refusal": completed(refused),
            "refusal with tool": completed(good, refused),
            "model message": completed({"type": "message", "content": []}),
            "too many items": completed(good, *([{"type": "reasoning"}] * 8)),
            "incomplete response": {"status": "incomplete", "output": [good]},
            "incomplete call": completed(good | {"status": "incomplete"}),
            "missing call ID": completed(good | {"call_id": ""}),
            "two calls": completed(good, good),
            "unknown tool": completed(function_call("fetch_url", {"url": "https://example.org/raw"})),
            "extra item ID": completed(function_call(
                "search_audio", {"kind": "bgm", "category": None, "item_id": "CAT2-B02"},
            )),
            "extra URL": completed(function_call(
                "search_audio", {"kind": "bgm", "category": None, "url": "https://example.org/raw"},
            )),
            "extra URL outside arguments": completed(good | {"url": "https://example.org/raw"}),
            "non-JSON": completed(function_call("search_audio", "raw provider text")),
            "array": completed(function_call("search_audio", "[]")),
            "duplicate key": completed(function_call(
                "search_audio", '{"kind":"bgm","kind":"sfx","category":null}',
            )),
            "missing key": completed(function_call("search_audio", {"kind": "bgm"})),
            "bad kind type": search_response(kind=["bgm"]),
            "unknown category": search_response(kind="bgm", category="invented"),
            "incompatible model pair": search_response(kind="bgm", category="button"),
            "unknown question": completed(function_call("ask_clarification", {"dimension": "artist"})),
            "oversized arguments": completed(
                good | {"arguments": " " * MAX_ARGUMENT_BYTES + good["arguments"]},
            ),
        }
        for name, reply in cases.items():
            with self.subTest(name=name):
                with self.assertNumQueries(0):
                    result, _ = self.mocked_post(reply, kind="bgm")
                self.assertEqual(result["action"], "fallback")
                self.assertEqual(result["reason"], "invalid_response")
                self.assertEqual(result["filters"], {"kind": "bgm", "category": ""})
                self.assertEqual(set(result), {"action", "filters", "reason", "message"})
        self.assert_no_saved_search()

    def test_argument_size_accepts_exactly_4_kib(self):
        call = function_call("search_audio", {"kind": "sfx", "category": None})
        call["arguments"] = call["arguments"].rjust(MAX_ARGUMENT_BYTES)
        result, _ = self.mocked_post(completed(call))
        self.assertEqual(result["action"], "search")

    def test_bad_input_and_non_json_never_enter_the_model_boundary(self):
        valid = {"preference": "木琴"}
        with patch("catalog.exploration_agent_views.get_responses_client") as client_factory:
            for data in (
                {}, [], valid | {"preference": " 　"}, valid | {"preference": None},
                valid | {"preference": True}, valid | {"preference": 12},
                valid | {"preference": {"text": "木琴"}}, valid | {"preference": "音" * 201},
                valid | {"category": "unknown"}, valid | {"kind": None},
                valid | {"kind": "sfx", "category": "wood_mallet"},
                valid | {"use_model": True}, valid | {"session_id": "not allowed"},
            ):
                with self.subTest(data=data):
                    self.assertEqual(self.client.post(self.url, data, format="json").status_code, 400)
            self.assertEqual(self.client.post(self.url, valid, format="multipart").status_code, 415)
            malformed = self.client.post(self.url, '{"preference":', content_type="application/json")
            self.assertEqual(malformed.status_code, 400)
            self.assertEqual(self.client.get(self.url).status_code, 405)
            client_factory.assert_not_called()

    def test_invalid_follow_up_never_enters_the_model_boundary(self):
        follow_up = {"question": "どこで使いますか？", "answer": "会場です"}
        invalid = [None, [], "会場です", 5, {}, {"question": "どこですか？"}, follow_up | {"extra": "ignored"}]
        for field in follow_up:
            invalid.extend(follow_up | {field: value} for value in ("　 ", "音" * 201, None, 5, True, []))
        with patch("catalog.exploration_agent_views.get_responses_client") as client_factory:
            for value in invalid:
                with self.subTest(follow_up=value):
                    response = self.client.post(
                        self.url, {"preference": "音を探したい", "follow_up": value}, format="json",
                    )
                    self.assertEqual(response.status_code, 400)
            client_factory.assert_not_called()

    def test_post_requires_csrf_and_is_never_cached(self):
        client = APIClient(enforce_csrf_checks=True)
        payload = {"preference": "木琴"}
        with patch("catalog.exploration_agent_views.get_responses_client", return_value=None) as factory:
            self.assertEqual(client.post(self.url, payload, format="json").status_code, 403)
            factory.assert_not_called()
        token = client.get(reverse("audio_search")).cookies["csrftoken"].value
        response = client.post(
            self.url, payload, format="json",
            HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN="http://testserver",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response.json()["reason"], "unavailable")

    def test_default_timeout_and_rate_limit_leave_manual_search_preview_and_history(self):
        for code in ("B01", "B02"):
            (self.root / f"{code}.mp3").write_bytes(PREVIEW_BYTES)
        filters = {"kind": "bgm", "category": "wood_mallet"}
        session_id = uuid4()
        session_api = reverse("search_session_detail", args=[session_id])
        created = self.client.post(
            reverse("search_session_create"), {"id": session_id} | filters, format="json",
        )
        self.assertEqual(created.status_code, 201)
        previous = self.client.post(reverse("search_session_comparisons", args=[session_id]), {
            "id": uuid4(), "revision": 1, "left_id": "B01", "right_id": "B02",
            "winner": "a", "reason": "既存の比較",
        }, format="json")
        self.assertEqual(previous.status_code, 201)
        session_before = self.client.get(session_api).json()

        with self.assertNumQueries(0):
            regular = self.client.post(self.url, {"preference": "木琴"} | filters, format="json")
        self.assertEqual(regular.status_code, 200)
        self.assertEqual(regular.json()["reason"], "unavailable")
        self.assertEqual(regular.json()["filters"], filters)
        for reason, error in (
            ("rate_limited", ResponsesRateLimited("raw upstream error")),
            ("timeout", TimeoutError("raw upstream error")),
            ("unavailable", ConnectionError("raw upstream error")),
            ("unavailable", ResponsesUnavailable("raw upstream error")),
        ):
            with self.subTest(reason=reason):
                with self.assertNumQueries(0):
                    result, _ = self.mocked_post(error=error, **filters)
                self.assertEqual(result["action"], "fallback")
                self.assertEqual(result["reason"], reason)
                self.assertEqual(result["filters"], filters)
                self.assertIn("手動検索", result["message"])
                self.assertNotIn("raw upstream error", json.dumps(result))

        self.assertEqual(self.client.get(session_api).json(), session_before)
        self.assertEqual((SearchSession.objects.count(), ComparisonFeedback.objects.count()), (1, 1))
        manual = self.client.get(reverse("audio_search"), filters).json()
        self.assertEqual([item["code"] for item in manual["items"]], ["B01", "B02"])
        preview = self.client.get(manual["items"][0]["preview_url"])
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(b"".join(preview.streaming_content), PREVIEW_BYTES)
        original = self.client.post(reverse("search_clarification"), filters, format="json")
        self.assertEqual(original.status_code, 200)
        self.assertEqual(original.json()["action"], "search")
