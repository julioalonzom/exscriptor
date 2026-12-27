"""Staging refuses before sending what preflight, the licence or the library would refuse."""
import hashlib
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from typer.testing import CliRunner

from exscriptor import batch_status, preflight, release, submit

OURS = {"source_key": "x-en", "rights_basis": "own_contribution", "license_code": "CC-BY-4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "attribution_text": "English translation by Vetera Novis (veteranovis.org)"}


PENDING: list[dict] = []  # what the local platform lists as our pending batches


@pytest.fixture
def server(monkeypatch):
    """A local platform: records each request, answers with ``reply``."""
    seen, reply = [], {"id": 7, "status": "pending", "validation_report": {"warnings": []}}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _answer(self, body: dict):
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            n = int(self.headers["Content-Length"])
            seen.append((self.path, self.headers["Authorization"], json.loads(self.rfile.read(n))))
            self._answer(reply)

        def do_GET(self):
            seen.append((self.path, self.headers["Authorization"], None))
            if self.path.startswith("/api/corpus-imports?status=pending"):
                return self._answer({"items": PENDING, "total": len(PENDING)})
            self._answer({"status": "approved", "review_note": "ok"})

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("SCHOLA_API_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("SCHOLA_IMPORT_TOKEN", "stci_test")
    monkeypatch.setattr(submit, "existing_authors", lambda authors, api: [])
    monkeypatch.setattr(release, "problems", lambda: [])  # a test runs from a branch
    yield seen, reply
    srv.shutdown()
    PENDING.clear()


ONLINE = {"server-validate": {"valid": True, "errors": 0, "warnings": 0}}


def staged_manifest(tmp_path, sources=(OURS,), passed=True):
    work = tmp_path / "w"
    (work / "manifests").mkdir(parents=True)
    path = work / "manifests" / "w-v1.json"
    m = {"batch_slug": "w-v1", "sources": list(sources),
         "works": [{"import_mode": "append_texts", "sections": [{"texts": [{"language": "en"}]}]}]}
    path.write_text(json.dumps(m))
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    preflight.report_path(path).write_text(json.dumps({"sha256": sha, "passed": passed, "gates": {},
                                                             "exscriptor": release.identity(), "info": ONLINE}))
    return path


def run(path, *args):
    return CliRunner().invoke(submit.app, [str(path), *args])


def test_a_passing_batch_is_sent_with_the_key_and_recorded(server, tmp_path):
    seen, _ = server
    path = staged_manifest(tmp_path)
    r = run(path, "--supersedes-batch-id", "6")
    assert r.exit_code == 0, r.output
    (route, auth, body), = seen
    assert route == "/api/corpus-imports" and auth == "Bearer stci_test"
    assert body["manifest"]["batch_slug"] == "w-v1" and body["supersedes_batch_id"] == 6
    line = json.loads((tmp_path / "w" / "staged.jsonl").read_text())
    assert line["batch_id"] == 7 and line["manifest"] == "w-v1.json"
    assert "stci_test" not in r.output


def test_a_key_that_is_not_an_agent_key_is_never_sent(server, tmp_path, monkeypatch):
    seen, _ = server
    monkeypatch.setenv("SCHOLA_IMPORT_TOKEN", "a-session-token")
    r = run(staged_manifest(tmp_path))
    assert r.exit_code != 0 and "stci_" in str(r.exception) + r.output and not seen


def test_nothing_is_sent_without_a_matching_preflight(server, tmp_path):
    seen, _ = server
    path = staged_manifest(tmp_path)
    path.write_text(path.read_text() + " ")  # changed after preflight
    r = run(path)
    assert r.exit_code != 0 and "changed after preflight" in r.output and seen == []


def test_our_own_text_under_cc0_is_refused_before_sending(server, tmp_path):
    seen, _ = server
    path = staged_manifest(tmp_path, sources=[{**OURS, "license_code": "CC0-1.0"}])
    r = run(path)
    assert r.exit_code != 0 and "if we made this text it is CC-BY-4.0" in r.output and seen == []


def test_a_warning_is_a_defect(server, tmp_path):
    _, reply = server
    reply["validation_report"] = {"warnings": ["author merged by name"]}
    r = run(staged_manifest(tmp_path))
    assert r.exit_code == 2 and "author merged by name" in r.output


def test_a_page_list_refresh_is_not_a_defect(server, tmp_path):
    """An edit batch re-sending a work's whole page list: the platform warns that it replaces
    the pages, which drops no leaf, so the batch stages clean."""
    _, reply = server
    path = staged_manifest(tmp_path)
    m = json.loads(path.read_text())
    m["works"] = [{"slug": "w", "import_mode": "edit", "operations": [
        {"op": "set_facsimile", "pages": [{"filename": "leaf-001.jpg"}, {"filename": "leaf-002.jpg"}]}]}]
    path.write_text(json.dumps(m))
    report = json.loads(preflight.report_path(path).read_text())
    report["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    preflight.report_path(path).write_text(json.dumps(report))
    reply["validation_report"] = {"warnings": ["Work w: facsimile replaces 2 existing pages"]}
    r = run(path)
    assert r.exit_code == 0 and "WARNING" not in r.output, r.output
    reply["validation_report"] = {"warnings": ["Work w: facsimile replaces 3 existing pages"]}
    assert run(path).exit_code == 2


def test_batch_status_requires_what_the_platform_says(server, tmp_path):
    seen, _ = server
    run(staged_manifest(tmp_path))
    work = tmp_path / "w"
    assert batch_status.report(work, None, "approved")["ok"] is True
    assert batch_status.report(work, None, "rejected")["ok"] is False
    assert seen[-1][0] == "/api/corpus-imports/7"
    assert "no such work dir" in batch_status.report(tmp_path / "none", None, None)["error"]


def test_no_preflight_report_at_all_is_refused(server, tmp_path):
    seen, _ = server
    path = staged_manifest(tmp_path)
    preflight.report_path(path).unlink()
    r = run(path)
    assert r.exit_code != 0 and "no preflight report" in r.output and seen == []


def test_an_unreadable_library_warns_and_the_batch_still_goes(server, tmp_path, monkeypatch):
    seen, _ = server

    def down(authors, api):
        raise OSError("connection refused")

    monkeypatch.setattr(submit, "existing_authors", down)
    r = run(staged_manifest(tmp_path))
    assert r.exit_code == 0 and "could not check the declared authors" in r.output and len(seen) == 1


def test_batch_status_reports_an_unreachable_platform_without_crashing(tmp_path, monkeypatch):
    run_dir = tmp_path / "w"
    run_dir.mkdir()
    (run_dir / "staged.jsonl").write_text('{"batch_id": 9, "manifest": "m.json", "status": "pending"}\n')
    monkeypatch.setenv("SCHOLA_IMPORT_TOKEN", "stci_test")
    monkeypatch.setenv("SCHOLA_API_URL", "http://127.0.0.1:9")
    out = batch_status.report(run_dir, None, "approved")
    assert out["ok"] is False and out["batches"][0]["status"].startswith("unreachable")
    gone = batch_status.report(run_dir, None, None, fetch=lambda api, token, b: {"status": "http-404"})
    assert gone["ok"] is False


def test_an_edit_batch_keeps_the_licence_of_what_it_corrects():
    from exscriptor import licence
    cc0 = {"source_key": "fix", "license_code": "CC0-1.0", "rights_basis": "own_contribution"}
    assert licence.manifest_problems({"sources": [cc0], "works": [{"import_mode": "edit"}]}) == []
    assert licence.manifest_problems({"sources": [cc0], "works": [{"import_mode": "append_texts"}]})


def test_no_answer_says_the_batch_may_be_staged(server, tmp_path, monkeypatch):
    def slow(req, timeout):
        raise TimeoutError("The read operation timed out")

    monkeypatch.setattr(submit.https, "urlopen", slow)
    r = run(staged_manifest(tmp_path))
    assert r.exit_code != 0 and "w-v1 got no answer" in r.output and "send the same file again" in r.output


def test_nothing_is_sent_from_code_that_is_not_origins_main(server, tmp_path, monkeypatch):
    seen, _ = server
    monkeypatch.setattr(release, "problems", lambda: ["exscriptor is on fix/x, not main"])
    result = run(staged_manifest(tmp_path))
    assert result.exit_code != 0 and "not main" in result.output
    assert seen == []


def test_a_report_from_other_code_is_refused(server, tmp_path, monkeypatch):
    seen, _ = server
    path = staged_manifest(tmp_path)
    monkeypatch.setattr(release, "identity", lambda root=None: "0" * 40)
    result = run(path)
    assert result.exit_code != 0 and "other exscriptor code" in result.output
    assert seen == []


def test_submit_refuses_ungrouped_multi_volume_work_against_live_author(server, tmp_path, monkeypatch):
    seen, _ = server
    from exscriptor import manifest as bm

    monkeypatch.setattr(
        bm,
        "fetch_json",
        lambda url: {"slug": "billuart", "work_series": [{"slug": "billuart-summa"}], "works": []},
    )
    work = tmp_path / "ws"
    (work / "manifests").mkdir(parents=True)
    path = work / "manifests" / "ws-v1.json"
    m = {
        "batch_slug": "ws-v1",
        "sources": [OURS],
        "works": [
            {
                "import_mode": "create",
                "author_slug": "billuart",
                "title": "Summa S. Thomae, Tomus II",
                "slug": "billuart-summa-ii",
                "sections": [{"texts": [{"language": "la"}]}],
            }
        ],
    }
    path.write_text(json.dumps(m))
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    preflight.report_path(path).write_text(
        json.dumps({"sha256": sha, "passed": True, "gates": {}, "exscriptor": release.identity(), "info": ONLINE})
    )
    result = run(path)
    assert result.exit_code != 0 and "billuart-summa" in result.output and seen == []

    # Setting standalone: true clears the refusal and submits cleanly.
    m["works"][0]["standalone"] = True
    path.write_text(json.dumps(m))
    sha2 = hashlib.sha256(path.read_bytes()).hexdigest()
    preflight.report_path(path).write_text(
        json.dumps({"sha256": sha2, "passed": True, "gates": {}, "exscriptor": release.identity(), "info": ONLINE})
    )
    result2 = run(path)
    assert result2.exit_code == 0, result2.output
    assert len([sent for sent in seen if sent[2] is not None]) == 1  # the pending listing is read too


def _listing(monkeypatch, *pages):
    """The platform's pending listing, a page per call; returns the URLs asked."""
    asked, answers = [], iter(pages)

    class Page:
        def __init__(self, body): self.body = json.dumps(body).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, *a): return self.body

    def urlopen(req, timeout=None):
        asked.append(req.full_url)
        return Page(next(answers))
    monkeypatch.setattr(submit.https, "urlopen", urlopen)
    return asked


def _pending(batch_id, slug, works, supersedes=None):
    return {"id": batch_id, "batch_slug": slug, "work_slugs": works, "supersedes_batch_id": supersedes}


W1 = {"batch_slug": "w1-fix", "works": [{"slug": "w1"}]}


def test_a_second_pending_batch_on_a_work_is_named(monkeypatch):
    asked = _listing(monkeypatch, {"items": [_pending(5, "w1-latin", ["w1", "w2"]),
                                             _pending(6, "other", ["w3"])], "total": 2})
    found = submit.pending_on_its_works(W1, "http://api", "stci_test")
    assert len(found) == 1 and "batch 5 (w1-latin) is pending on w1" in found[0]
    assert "--supersedes-batch-id 5" in found[0] and "--after-batch-id 5" in found[0]
    assert asked == ["http://api/api/corpus-imports?status=pending&include_manifest=false&limit=100&offset=0"]


def test_the_batch_it_corrects_its_older_revisions_and_a_retry_are_not_in_the_way(monkeypatch):
    chain = {"items": [_pending(5, "w1-v1", ["w1"]), _pending(6, "w1-v2", ["w1"], supersedes=5)], "total": 2}
    _listing(monkeypatch, chain)
    assert submit.pending_on_its_works(W1, "http://api", "stci_test", frozenset([6])) == []
    _listing(monkeypatch, {"items": [_pending(9, "w1-fix", ["w1"])], "total": 1})
    assert submit.pending_on_its_works(W1, "http://api", "stci_test") == []


def test_the_pending_listing_is_read_past_a_full_page_whatever_total_says(monkeypatch):
    full = [_pending(n, f"b{n}", ["w9"]) for n in range(100)]
    asked = _listing(monkeypatch, {"items": full}, {"items": [_pending(200, "b", ["w1"])], "total": 0})
    assert len(submit.pending_on_its_works(W1, "http://api", "stci_test")) == 1
    assert asked[1].endswith("offset=100")


@pytest.mark.parametrize("page", [
    [], {"items": "no"}, {"items": [7]}, {"total": 3},
    {"items": [{"id": 5, "work_slugs": None}]}, {"items": [{"work_slugs": ["w1"]}]},
    # a platform older than the light listing, and a page that mixes both
    {"items": [{"id": 5, "batch_slug": "x", "manifest": {"works": [{"slug": "w1"}]}}]},
    {"items": [{"id": 5, "batch_slug": "x", "work_slugs": ["w1"]}, {"id": 6, "manifest": {}}]},
])
def test_a_listing_in_another_shape_is_an_error_the_caller_warns_about(monkeypatch, page):
    _listing(monkeypatch, page)
    with pytest.raises(ValueError):
        submit.pending_on_its_works(W1, "http://api", "stci_test")


def test_a_listing_submit_cannot_read_is_a_warning_and_the_batch_still_goes(server, tmp_path, monkeypatch):
    monkeypatch.setattr(submit.work_series, "check_manifest_work_series", lambda *a, **k: ([], []))
    PENDING.append({"id": 5, "batch_slug": "x", "work_slugs": [{}]})  # passes the shape check, cannot be hashed
    r = run(_with_slug(staged_manifest(tmp_path)))
    assert r.exit_code == 0 and "could not check for a pending batch" in r.output, r.output


def _with_slug(path, slug="w1"):
    """Give the staged manifest's work a slug, and a preflight report for the new bytes."""
    m = json.loads(path.read_text())
    m["works"][0]["slug"] = slug
    path.write_text(json.dumps(m))
    report = json.loads(preflight.report_path(path).read_text())
    report["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    preflight.report_path(path).write_text(json.dumps(report))
    return path


def test_a_pending_batch_on_the_same_work_stops_the_submission(server, tmp_path, monkeypatch):
    seen, _ = server
    monkeypatch.setattr(submit.work_series, "check_manifest_work_series", lambda *a, **k: ([], []))
    PENDING.append(_pending(5, "w1-latin", ["w1"]))
    path = _with_slug(staged_manifest(tmp_path))
    r = run(path)
    assert r.exit_code != 0 and "REFUSED" in r.output and "batch 5 (w1-latin) is pending on w1" in r.output
    assert [sent for sent in seen if sent[2] is not None] == []  # the listing was read, nothing was sent

    # built on it, and saying so: it goes, and the record keeps the order
    r = run(path, "--after-batch-id", "5")
    assert r.exit_code == 0, r.output
    assert json.loads((tmp_path / "w" / "staged.jsonl").read_text())["after_batch_ids"] == [5]


def test_a_batch_built_on_a_pending_one_goes_when_it_says_so(server, tmp_path, monkeypatch):
    seen, _ = server
    asked = {}
    monkeypatch.setattr(submit, "pending_on_its_works",
                        lambda m, api, token, expected: asked.update(expected=expected) or [])
    r = run(staged_manifest(tmp_path), "--after-batch-id", "5", "--after-batch-id", "8", "--supersedes-batch-id", "6")
    assert r.exit_code == 0, r.output
    assert asked["expected"] == {5, 6, 8} and len(seen) == 1


def test_an_unreadable_listing_warns_and_the_batch_still_goes(server, tmp_path, monkeypatch):
    def down(*a, **k):
        raise OSError("no route")
    monkeypatch.setattr(submit, "pending_on_its_works", down)
    r = run(staged_manifest(tmp_path))
    assert r.exit_code == 0, r.output
    assert "could not check for a pending batch" in r.output


def test_a_report_stands_when_only_a_module_preflight_does_not_import_changed(tmp_path):
    """2026-12-18: two merges that changed no gate refused a 40-minute preflight twice."""
    pkg = tmp_path / "src" / "exscriptor"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "preflight.py").write_text("def run():\n    from exscriptor import seams\n")
    (pkg / "seams.py").write_text("from exscriptor.house import rows\n")
    (pkg / "house.py").write_text("rows = []\n")
    (pkg / "collate.py").write_text("x = 1\n")
    (pkg / "spelling-map.tsv").write_text("a\tb\n")

    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t.t",
                               *args], capture_output=True, text=True, check=True).stdout.strip()

    def commit(name, text):
        (pkg / name).write_text(text)
        git("add", "-A")
        git("commit", "-qm", name)
        return git("rev-parse", "HEAD")

    git("init", "-q")
    ran = commit("house.py", "rows = [1]\n")
    assert preflight.other_code(ran, commit("collate.py", "x = 2\n"), tmp_path) is None
    now = commit("house.py", "rows = [2]\n")  # imported through seams, from inside a function
    assert "src/exscriptor/house.py changed" in preflight.other_code(ran, now, tmp_path)
    assert "spelling-map.tsv changed" in preflight.other_code(now, commit("spelling-map.tsv", "a\tc\n"), tmp_path)
    assert "run preflight again" in preflight.other_code(now + "+dirty", now, tmp_path)
    assert "run preflight again" in preflight.other_code("0" * 40, now, tmp_path)


def test_what_is_staged_says_how_much_each_language_covers(tmp_path):
    m = tmp_path / "w" / "manifests" / "x-v1.json"
    m.parent.mkdir(parents=True)
    after = {"w": {"en": {"percent": "88.8%", "lacks": ["liber-7-alter"]}}}
    preflight.report_path(m).write_text(json.dumps({"info": {"completeness": after}}))
    assert submit.coverage(m) == after
