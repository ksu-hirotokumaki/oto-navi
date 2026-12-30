"""Build and exercise the app against an isolated, loopback-only QA server."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import mimetypes
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from wsgiref.simple_server import make_server


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LONG = "ピアノの音は避けたい。".ljust(200, "音")
SHORT = "ボタン操作の音"
DIRECT = {"会場で流す木琴のBGM", "確認ボタンを押したときの効果音"}
FALLBACK = "手動検索の案内を確認"


def make_test_audio(directory, manifest, data):
    catalog = directory / "catalog"
    catalog.mkdir(parents=True)
    samples = {}
    for extension in ("mp3", "ogg"):
        sample = directory / f"sample.{extension}"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
             "sine=frequency=440:duration=10", str(sample)],
            check=True,
        )
        samples[extension] = sample.read_bytes()
    for code in ("B01", "B02"):
        (directory / f"{code}.mp3").write_bytes(samples["mp3"])

    original = json.loads((data / "catalog-02a-previews.json").read_text(encoding="utf-8"))
    approvals = {}
    for code in ("CAT2-S03", "CAT2-S04"):
        record = original[code]
        audio = samples[record["format"]]
        (catalog / f"{code}.{record['format']}").write_bytes(audio)
        approvals[code] = record | {"sha256": sha256(audio).hexdigest()}
    manifest.write_text(json.dumps(approvals), encoding="utf-8")


def make_duration_fixtures(root, data, previews):
    # Keep synthetic hashes and measurements in this run's temporary directory only.
    from catalog.duration_evidence import DURATION_MANIFEST

    approvals = json.loads((data / "catalog-02a-previews.json").read_text(encoding="utf-8"))
    records = json.loads(DURATION_MANIFEST.read_text(encoding="utf-8"))
    for code, record in records.items():
        path = root / "audio" / "catalog" / f"{code}.ogg"
        seconds = record["duration_ms"] / 1000
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
             f"sine=frequency=440:sample_rate=64000:duration={seconds}",
             "-ac", "2", "-strict", "experimental", "-c:a", "vorbis", str(path)],
            check=True,
        )
        duration = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=duration", "-of", "csv=p=0", str(path)], text=True,
        )
        measured = round(float(duration) * 1000)
        if measured != record["duration_ms"]:
            raise AssertionError(f"{code}: unexpected synthetic duration {duration}")
        record["sha256"] = sha256(path.read_bytes()).hexdigest()
        approvals[code]["sha256"] = record["sha256"]
        print(f"Synthetic {code}: {measured} ms, SHA-256 {record['sha256']}", flush=True)
    previews.write_text(json.dumps({code: approvals[code] for code in records}), encoding="utf-8")
    manifest = root / "durations.json"
    manifest.write_text(json.dumps(records), encoding="utf-8")
    return manifest


def catalog_records():
    from catalog.models import AudioItem

    records = []
    for item in AudioItem.objects.filter(is_active=True).select_related("source", "license_evidence"):
        evidence = getattr(item, "license_evidence", None)
        records.append({
            "code": item.pk, "title": item.title, "kind": item.kind,
            "kind_label": item.get_kind_display(), "category": item.category,
            "category_label": item.get_category_display(), "source": item.source.name,
            "source_url": item.source_url, "creator": item.creator,
            "license": ({
                "name": evidence.name, "license_url": evidence.license_url,
                "terms_url": evidence.terms_url, "checked_at": evidence.checked_at.isoformat(),
            } if evidence else None),
        })
    return records


class MockResponses:
    def __init__(self):
        self.calls = []

    def create_response(self, *, request, timeout):
        from catalog.agent_responses import ResponsesRateLimited, ResponsesUnavailable
        from catalog.test_exploration_agent import completed, function_call, search_response

        payload = json.loads(request["input"][0]["content"])
        self.calls.append(payload)
        preference = payload["preference"]
        if preference == FALLBACK:
            raise ResponsesUnavailable
        if preference == "AC-07の429を確認":
            raise ResponsesRateLimited
        if preference == "AC-07のタイムアウトを確認":
            raise TimeoutError
        if preference == "AC-07の不正応答を確認":
            return {"status": "completed", "output": {}}
        if preference in DIRECT or payload.get("follow_up"):
            return search_response()
        if preference == LONG:
            return completed(function_call("ask_clarification", {"dimension": "usage"}))
        if preference == SHORT:
            return search_response(kind="bgm")
        raise AssertionError("Unexpected preference in the fixed browser scenario")


def review_app(root, *, search_ac12, offline_ac09, preview_ac03, license_ac06):
    sys.path.insert(0, str(REPO / "backend"))
    os.environ["DJANGO_SETTINGS_MODULE"] = "otonavi.settings"
    from django.conf import settings
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.http import JsonResponse

    settings.DATABASES["default"]["NAME"] = root / "catalog.sqlite3"
    data = settings.BASE_DIR / "catalog" / "data"
    settings.DEMO_AUDIO_DIRECTORY = root / "audio"
    settings.CATALOG_PREVIEW_MANIFEST = root / "previews.json"
    settings.CATALOG_PREVIEW_ADDITIONAL_MANIFEST = None
    make_test_audio(settings.DEMO_AUDIO_DIRECTORY, settings.CATALOG_PREVIEW_MANIFEST, data)
    if preview_ac03:
        (settings.DEMO_AUDIO_DIRECTORY / "B01.mp3").write_bytes(b"AC-03 invalid MP3 fixture\n")

    django_app = get_wsgi_application()
    call_command("migrate", verbosity=0, interactive=False)
    call_command("loaddata", "demo_audio", "demo_button_audio", verbosity=0)
    call_command("import_catalog", data / "catalog-02a.json", verbosity=0)
    if license_ac06:
        from catalog.models import AudioCategory, AudioItem, Source

        source = Source.objects.create(code="qa-ac06-source", name="AC-06試験配布元")
        AudioItem.objects.create(
            code="QA-AC06", source=source, external_id="qa-ac06-wood-mallet",
            kind=AudioItem.Kind.BGM, category=AudioCategory.WOOD_MALLET,
            title="AC-06試験用木琴", creator="AC-06試験制作者",
            source_url="https://catalog-qa.invalid/ac06/wood-mallet",
        )
    if search_ac12:
        from catalog.models import AudioItem

        # Leave a valid category without active items in the AC-12 database.
        AudioItem.objects.filter(pk__in=("S01", "S02"), category="game_item").update(is_active=False)
    catalog = catalog_records()
    mock = MockResponses()
    ui = root / "ui"

    def serve(environ, start_response):
        path = environ["PATH_INFO"]
        if (
            path == "/api/search-agent/"
            and not offline_ac09
            and environ.get("HTTP_X_OTONAVI_QA_UNCONFIGURED_AGENT") != "1"
        ):
            with patch("catalog.exploration_agent_views.get_responses_client", return_value=mock):
                return django_app(environ, start_response)
        if path.startswith("/api/"):
            return django_app(environ, start_response)
        if environ["REQUEST_METHOD"] == "GET" and path in {"/_qa/catalog", "/_qa/agent-calls"}:
            payload = catalog if path == "/_qa/catalog" else mock.calls
            response = JsonResponse(payload, safe=False)
            start_response("200 OK", list(response.items()))
            return response
        file = (ui / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
        if not file.is_relative_to(ui) or not file.is_file():
            start_response("404 Not Found", [])
            return [b""]
        content_type = mimetypes.guess_type(file)[0] or "application/octet-stream"
        start_response("200 OK", [("Content-Type", content_type)])
        return [file.read_bytes()]

    return serve


def verify_network_guard(blocked):
    # Exercise the actual patched calls using only numeric loopback targets.
    address = ("127.0.0.1", 0)
    with socket.socket() as probe:
        for attempt in (
            lambda: socket.getaddrinfo(*address, flags=socket.AI_NUMERICHOST),
            lambda: probe.connect(address),
            lambda: probe.connect_ex(address),
        ):
            try:
                attempt()
            except AssertionError as error:
                if error is not blocked:
                    raise
            else:
                raise AssertionError("AC-09 loopback probe was not blocked")
    print("AC-09 Django guard: getaddrinfo, connect and connect_ex blocked (3/3)", flush=True)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--serve-only", action="store_true", help="keep the isolated server open for manual QA")
    mode.add_argument("--headed", action="store_true", help="show Chrome during the automated regression")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--search-ac12", action="store_true", help="check search states and retry at both viewport widths")
    source.add_argument("--offline-ac09", action="store_true", help="check offline manual exploration with the unconfigured Agent")
    source.add_argument("--keyboard-ac08", action="store_true", help="check keyboard-only exploration at both viewport widths")
    source.add_argument("--dlg-01-ab", action="store_true", help="check A/B duration with synthetic OGG fixtures")
    source.add_argument("--preview-ac03", action="store_true", help="check preview recovery with an invalid temporary MP3")
    source.add_argument("--license-ac06", action="store_true", help="check an item without license evidence")
    source.add_argument("--clarification-ac02", action="store_true", help="check manual clarification and direct search")
    source.add_argument("--manual-search-ac01", action="store_true", help="check manual sound-effect search with free text")
    args = parser.parse_args()
    playwright = HERE / "node_modules" / "@playwright" / "test" / "cli.js"
    if not args.serve_only and not playwright.is_file():
        parser.error("install the test dependencies with npm ci --prefix tests/browser")

    with TemporaryDirectory(prefix="otonavi-qa-agent-") as directory, ExitStack() as stack:
        root = Path(directory).resolve()
        if args.offline_ac09:
            home = root / "home"
            home.mkdir()
            stack.enter_context(patch.dict(os.environ, {
                "PATH": os.environ.get("PATH", os.defpath), "HOME": str(home), "TMPDIR": str(root),
            }, clear=True))
            subprocess.run(
                ["node", "--input-type=module", "-e",
                 "import { build } from 'vite'; await build({ envDir: false, build: { outDir: process.argv[1] } });",
                 str(root / "ui")],
                cwd=REPO / "frontend", check=True,
            )
        else:
            subprocess.run(
                ["npm", "--prefix", "frontend", "run", "build", "--", "--outDir", str(root / "ui")],
                cwd=REPO, check=True,
            )
        with make_server("127.0.0.1", 0, None) as server:
            url = f"http://127.0.0.1:{server.server_port}"
            blocked = AssertionError("QA attempted an outbound Django network connection")
            with (
                patch("socket.getaddrinfo", side_effect=blocked) as resolve,
                patch("socket.socket.connect", side_effect=blocked) as connect,
                patch("socket.socket.connect_ex", side_effect=blocked) as connect_ex,
            ):
                if args.offline_ac09:
                    verify_network_guard(blocked)
                server.set_app(review_app(
                    root,
                    search_ac12=args.search_ac12, offline_ac09=args.offline_ac09, preview_ac03=args.preview_ac03,
                    license_ac06=args.license_ac06,
                ))
                if args.dlg_01_ab:
                    data = REPO / "backend" / "catalog" / "data"
                    manifest = make_duration_fixtures(root, data, root / "previews.json")
                    stack.enter_context(patch("catalog.duration_evidence.DURATION_MANIFEST", manifest))
                print(f"QA URL: {url}", flush=True)
                if args.serve_only:
                    server.serve_forever()
                    return
                worker = Thread(target=server.serve_forever)
                worker.start()
                try:
                    suite = "agent-mock.spec.mjs"
                    if args.dlg_01_ab:
                        suite = "dlg-01-ab-duration.spec.mjs"
                    elif args.search_ac12:
                        suite = "search-ac12.spec.mjs"
                    elif args.offline_ac09:
                        suite = "offline-ac09.spec.mjs"
                    elif args.keyboard_ac08:
                        suite = "keyboard-ac08.spec.mjs"
                    elif args.preview_ac03:
                        suite = "preview-ac03.spec.mjs"
                    elif args.license_ac06:
                        suite = "license-ac06.spec.mjs"
                    elif args.clarification_ac02:
                        suite = "clarification-ac02.spec.mjs"
                    elif args.manual_search_ac01:
                        suite = "manual-search-ac01.spec.mjs"
                    command = ["node", str(playwright), "test", suite]
                    if args.headed:
                        command.append("--headed")
                    env = os.environ | {"OTONAVI_QA_URL": url, "OTONAVI_QA_OUTPUT": str(root / "results")}
                    subprocess.run(command, cwd=HERE, env=env, check=True)
                finally:
                    server.shutdown()
                    worker.join()
                if args.offline_ac09:
                    if (resolve.call_count, connect.call_count, connect_ex.call_count) != (1, 1, 1):
                        raise AssertionError("AC-09 made another outbound socket attempt after the probes")
                    print("AC-09 Django guard: no outbound attempts apart from the 3 probes", flush=True)


def stop(_signal, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    try:
        run()
    except KeyboardInterrupt:
        sys.exit(130)
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
