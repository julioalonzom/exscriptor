"""Tests for exscriptor.validate, preflight server-validate gate, and submit --dry-run."""
from __future__ import annotations

import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from typer.testing import CliRunner

from exscriptor import preflight, release, submit, validate


@pytest.fixture
def validate_server(monkeypatch):
    """A local mock platform serving POST /api/corpus-imports/validate."""
    seen: list[tuple[str, str, dict]] = []
    state = {
        "code": 200,
        "body": {
            "valid": True,
            "errors": [],
            "warnings": [],
            "screen_findings": [],
            "validation_report": {"errors": [], "warnings": []},
        },
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or "0")
            payload = json.loads(self.rfile.read(n).decode("utf-8"))
            seen.append((self.path, self.headers.get("Authorization", ""), payload))
            raw = json.dumps(state["body"]).encode("utf-8")
            self.send_response(state["code"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(raw)

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setenv("SCHOLA_API_URL", url)
    monkeypatch.setenv("SCHOLA_IMPORT_TOKEN", "stci_validate_test")
    monkeypatch.setattr(submit, "existing_authors", lambda authors, api: [])
    monkeypatch.setattr(release, "problems", lambda: [])
    yield url, seen, state
    srv.shutdown()


def _minimal_manifest() -> dict:
    return {
        "schema_version": 1,
        "batch_slug": "demo-v1",
        "title": "Demo",
        "sources": [
            {
                "source_key": "demo-src",
                "title": "Demo Print 1890",
                "source_url": "https://example.test/demo",
                "rights_basis": "own_contribution",
                "license_code": "CC-BY-4.0",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "attribution_text": "Vetera Novis (veteranovis.org)",
            }
        ],
        "works": [
            {
                "import_mode": "append_texts",
                "slug": "demo-work",
                "sections": [
                    {
                        "section_key": "s1",
                        "slug": "cap-1",
                        "title": "Caput 1",
                        "section_type": "caput",
                        "sequence": 1,
                        "texts": [
                            {
                                "language": "la",
                                "role": "transcription",
                                "source_key": "demo-src",
                                "content": "Gratia operans et cooperans.",
                            }
                        ],
                    }
                ],
            }
        ],
    }


def test_validate_manifest_handles_valid_invalid_422_and_offline(validate_server, monkeypatch):
    url, seen, state = validate_server
    m = _minimal_manifest()

    ok = validate.validate_manifest(m, supersedes_batch_id=12)
    assert ok["status"] == "ok" and ok["valid"] is True
    assert seen[-1][0] == "/api/corpus-imports/validate"
    assert seen[-1][1] == "Bearer stci_validate_test"
    assert seen[-1][2]["supersedes_batch_id"] == 12

    # Engine errors + screen warnings
    state["body"] = {
        "valid": False,
        "errors": ["facsimile section path does not exist: disp-1-1"],
        "warnings": ["Text screen (split_word) in Disputatio 1: 1 × split word"],
        "screen_findings": [{"code": "split_word", "count": 1}],
        "validation_report": {},
    }
    bad = validate.validate_manifest(m)
    assert bad["status"] == "invalid" and bad["valid"] is False
    assert "disp-1-1" in bad["errors"][0]
    assert bad["screen_findings"][0]["code"] == "split_word"

    # HTTP 422 schema detail parsing
    state["code"] = 422
    state["body"] = {
        "detail": [
            {"loc": ["body", "manifest", "works", 0, "sections", 0, "content"], "msg": "unclosed note"}
        ]
    }
    schema_err = validate.validate_manifest(m)
    assert schema_err["status"] == "invalid"
    assert any("unclosed note" in e for e in schema_err["errors"])

    # HTTP 404 (older server) degrades gracefully to offline
    state["code"] = 404
    state["body"] = {"detail": "Not Found"}
    not_found = validate.validate_manifest(m)
    assert not_found["status"] == "offline"
    assert "404" in not_found["reason"]

    # Missing token degrades gracefully to offline
    for env_name in validate.TOKEN_ENV_NAMES:
        monkeypatch.delenv(env_name, raising=False)
    monkeypatch.delenv("DIGITIZATION_ENV", raising=False)
    monkeypatch.delenv("SCHOLA_ENV", raising=False)
    no_tok = validate.validate_manifest(m)
    assert no_tok["status"] == "offline"

    # Unreachable host degrades gracefully to offline
    unreachable = validate.validate_manifest(m, api="http://127.0.0.1:1", token="stci_abc", timeout=1.0)
    assert unreachable["status"] == "offline"


def test_preflight_server_validate_gate_and_offline_resilience(validate_server, tmp_path, monkeypatch):
    _, seen, state = validate_server
    work = tmp_path / "demo"
    (work / "manifests").mkdir(parents=True)
    mpath = work / "manifests" / "demo-v1.json"
    mpath.write_text(json.dumps(_minimal_manifest()), encoding="utf-8")

    # Offline flag skips network call cleanly even when token is set
    rep_offline = preflight.run(mpath, work_dir=work, offline=True)
    assert rep_offline["gates"]["server-validate"]["passed"] is True
    assert rep_offline["info"]["server-validate"] == {"skipped": "offline"}
    assert seen == []

    # Online: server errors fail the server-validate gate
    state["body"] = {
        "valid": False,
        "errors": ["facsimile pars-1 has no la text for text_offset 0"],
        "warnings": ["Text screen (split_word) in Caput 1: 1 × split word"],
        "screen_findings": [{"code": "split_word", "count": 1}],
        "validation_report": {},
    }
    rep_bad = preflight.run(mpath, work_dir=work)
    assert rep_bad["gates"]["server-validate"]["passed"] is False
    assert rep_bad["passed"] is False
    assert any("text_offset 0" in f for f in rep_bad["gates"]["server-validate"]["findings"])
    assert any("split_word" in f for f in rep_bad["gates"]["server-validate"]["findings"])

    # A manifest the server refuses outright (422) is a finding that names the field, not a crash
    state["code"], state["body"] = 422, {"detail": [{"loc": ["body", "manifest", "sources", 1, "source_url"], "msg": "Field required"}]}
    rep_refused = preflight.run(mpath, work_dir=work)
    assert any("source_url: Field required" in f for f in rep_refused["gates"]["server-validate"]["findings"])
    state["code"] = 200

    # No token: skips gracefully and never breaks offline preflight
    for env_name in validate.TOKEN_ENV_NAMES:
        monkeypatch.delenv(env_name, raising=False)
    monkeypatch.delenv("DIGITIZATION_ENV", raising=False)
    monkeypatch.delenv("SCHOLA_ENV", raising=False)
    rep_no_tok = preflight.run(mpath, work_dir=work)
    assert rep_no_tok["gates"]["server-validate"]["passed"] is True
    assert "skipped" in rep_no_tok["info"]["server-validate"]


def test_submit_dry_run_calls_validate_without_recording_staged(validate_server, tmp_path):
    _, seen, state = validate_server
    work = tmp_path / "w"
    (work / "manifests").mkdir(parents=True)
    mpath = work / "manifests" / "w-v1.json"
    mpath.write_text(json.dumps(_minimal_manifest()), encoding="utf-8")
    sha = hashlib.sha256(mpath.read_bytes()).hexdigest()
    preflight.report_path(mpath).write_text(
        json.dumps({"sha256": sha, "passed": True, "gates": {}, "exscriptor": release.identity(),
                    "info": {"oov": {"forms": 0}, "server-validate": {"valid": True}}}),
        encoding="utf-8",
    )

    runner = CliRunner()
    ok = runner.invoke(submit.app, [str(mpath), "--dry-run"])
    assert ok.exit_code == 0, ok.output
    assert seen[-1][0] == "/api/corpus-imports/validate"
    assert not (work / "staged.jsonl").exists()

    state["body"]["warnings"] = ["Text screen (split_word) in Caput 1: 1 × split word"]
    warn = runner.invoke(submit.app, [str(mpath), "--dry-run"])
    assert warn.exit_code == 2

    state["body"]["valid"] = False
    state["body"]["errors"] = ["missing image: scans/demo-work/aaa.webp"]
    err = runner.invoke(submit.app, [str(mpath), "--dry-run"])
    assert err.exit_code == 1
    assert not (work / "staged.jsonl").exists()


def test_validate_cli_exit_codes(validate_server, tmp_path):
    _, _, state = validate_server
    mpath = tmp_path / "m.json"
    mpath.write_text(json.dumps(_minimal_manifest()), encoding="utf-8")
    runner = CliRunner()

    r_ok = runner.invoke(validate.app, [str(mpath), "--json"])
    assert r_ok.exit_code == 0, r_ok.output
    assert json.loads(r_ok.output)["valid"] is True

    state["body"]["warnings"] = ["author merged"]
    assert runner.invoke(validate.app, [str(mpath)]).exit_code == 2

    state["body"]["valid"] = False
    state["body"]["errors"] = ["bad slug"]
    assert runner.invoke(validate.app, [str(mpath)]).exit_code == 1


def test_a_report_that_never_reached_the_platform_cannot_stage(validate_server, tmp_path, monkeypatch):
    """Of 440 saved reports, 398 never reached /validate (no token seen, offline, or older than the
    gate): the review page then showed warnings preflight had passed. Such a report stages nothing."""
    work = tmp_path / "demo"
    (work / "manifests").mkdir(parents=True)
    mpath = work / "manifests" / "demo-v1.json"
    mpath.write_text(json.dumps(_minimal_manifest()), encoding="utf-8")
    monkeypatch.setattr(preflight, "misreadings_unscreened", lambda m, r: None)
    monkeypatch.setattr(preflight, "gate_metadata", lambda m: [])
    monkeypatch.setattr(preflight.spotcheck, "needs_scan_check", lambda *a: False)
    monkeypatch.setattr(preflight.spotcheck, "translation_findings_for_preflight", lambda *a, **k: ([], {}))

    def report(**k):
        preflight.report_path(mpath).write_text(json.dumps(preflight.run(mpath, work_dir=work, **k)))
        return preflight.verify(mpath)

    assert "did not reach the platform" in report(offline=True)
    for env_name in validate.TOKEN_ENV_NAMES:
        monkeypatch.delenv(env_name, raising=False)
    monkeypatch.delenv("DIGITIZATION_ENV", raising=False)
    monkeypatch.delenv("SCHOLA_ENV", raising=False)
    assert "SCHOLA_IMPORT_TOKEN" in report()
    monkeypatch.setenv("SCHOLA_IMPORT_TOKEN", "stci_validate_test")
    assert "coverage after this batch was not measured" in report()  # the inventory did not answer
    monkeypatch.setattr(preflight.completeness, "live_works", lambda api=None: {})
    assert report() is None


def test_a_page_list_refresh_that_drops_no_leaf_is_not_a_finding():
    from exscriptor.validate import refreshes_pages
    pages = [{"filename": f"leaf-{i:04d}.jpg"} for i in (0, 1, 1, 2)]  # a leaf filed for two sections counts once
    m = {"works": [{"slug": "w", "operations": [{"op": "put_text"}, {"op": "set_facsimile", "pages": pages}]}]}
    assert refreshes_pages("Work w: facsimile replaces 3 existing pages", m)
    assert not refreshes_pages("Work w: facsimile replaces 4 existing pages", m)  # 4 rows, 3 leaves
    assert not refreshes_pages("Work x: facsimile replaces 1 existing pages", m)
    assert not refreshes_pages("Work w: something else", m)
