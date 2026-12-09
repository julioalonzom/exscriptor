"""Reviewing a pending item: what is sent, what is written, what is refused."""
import json
import stat
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from typer.testing import CliRunner

from exscriptor import editorial

HASH = "a" * 64
BATCH = {
    "kind": "batch", "id": 9, "content_hash": HASH,
    "payload": {"works": [{
        "slug": "w", "import_mode": "create",
        "sections": [{"section_key": f"s{i}", "slug": f"s{i}", "section_type": "articulus",
                      "title": f"S{i}",
                      "texts": [{"language": "la", "content": f"Textus {i} ex-\nemplum."}]}
                     for i in range(6)],
        "facsimile": [{"section_path": f"s{i}", "filename": f"p{i}.jpg", "page_label": str(10 + i),
                       "text_offset": 0 if i else None} for i in range(6)],
    }]},
}
# What hash aaaa… draws: a change to the seed or the bands changes every review's sample.
SAMPLED = ['s0', 's2', 's5']
PAGES = ['p0.jpg', 'p2.jpg', 'p4.jpg']
CORRECTION = {
    "kind": "correction", "id": 4, "content_hash": HASH,
    "payload": {"content": "Primum.\n\nSecundum novum."},
    "screen": [{"code": "split_word", "where": "Art. 1 · en", "message": "Words split.",
                "count": 1, "examples": ["nov- um"], "fixable": True}],
    "evidence": {"before_snapshot": {"content": "Primum.\n\nSecundum vetus."},
                 "context": {"section_title": "Art. 1", "edited_language": "en",
                             "original_language": "la", "original_text": "Primo.\n\nSecundo."}},
}


@pytest.fixture
def server(monkeypatch):
    """A local platform: records each request; the screen joins split words."""
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _answer(self, body):
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            seen.append(("GET", self.path, dict(self.headers), None))
            self._answer({"items": [], "total": 0})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(("POST", self.path, dict(self.headers), body))
            if self.path == "/api/text-screen":
                self._answer({"results": [
                    {"key": t["key"], "findings": [], "fixed": t["content"].replace("-\n", "")}
                    for t in body["texts"]]})
            else:
                self._answer({"id": 31, "recommendation": body["recommendation"]})

    httpd = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("SCHOLA_API_URL", f"http://127.0.0.1:{httpd.server_port}")
    monkeypatch.setenv("SCHOLA_EDITORIAL_REVIEW_TOKEN", "stci_test")
    yield seen
    httpd.shutdown()


def run(*args):
    return CliRunner().invoke(editorial.app, [str(a) for a in args])


def test_a_review_names_one_recommendation_and_edits_only_with_a_fix():
    good = {"original_content_hash": HASH, "recommendation": "approve", "summary": "Sound."}
    assert editorial.validate_review(good) == []
    assert editorial.validate_review({**good, "recommendation": "propose_revision"})
    assert editorial.validate_review({**good, "edits": [{"path": ["content"], "value": "x"}]})
    assert editorial.validate_review({**good, "recommendation": "publish"})
    fix = {**good, "recommendation": "propose_revision", "edits": [{"path": ["content"], "value": "x"}]}
    assert editorial.validate_review(fix) == []
    assert editorial.validate_review({**fix, "edits": [{"path": [], "value": "x"}]})
    # the fields of the retired work-submission review are refused before sending
    assert "contributor_feedback" in editorial.validate_review({**good, "contributor_feedback": "x"})[0]


def test_the_sample_is_seeded_by_the_content_hash_and_draws_from_each_third():
    work = editorial.sample_batch(BATCH, 1)["works"][0]
    assert [s["section_key"] for s in work["sections"]] == SAMPLED
    assert [p["filename"] for p in work["pages"]] == PAGES
    assert work["scan_order"] == "print_label" and work["missing_text_offset_count"] == 1
    other = {**BATCH, "content_hash": "b" * 64}
    draws = {tuple(s["section_key"] for s in editorial.sample_batch({**BATCH, "content_hash": h * 64}, 1)
                   ["works"][0]["sections"]) for h in "abcdef"}
    assert len(draws) > 1 and editorial.sample_batch(other, 1) != editorial.sample_batch(BATCH, 1)


def test_staging_sends_the_review_once_with_its_key_and_writes_a_private_file(server, tmp_path):
    review = tmp_path / "review.json"
    review.write_text(json.dumps({"original_content_hash": HASH, "recommendation": "reject",
                                  "summary": "Wrong edition."}))
    out = tmp_path / "staged.json"
    result = run("stage-review", "batch", 9, review, "--idempotency-key", "batch-9-aaaa-v1",
                 "--output", out)
    assert result.exit_code == 0, result.output
    method, path, headers, body = server[-1]
    assert (method, path) == ("POST", "/api/editorial-review/batch/9/reviews")
    assert headers["Authorization"] == "Bearer stci_test"
    assert headers["Idempotency-Key"] == "batch-9-aaaa-v1"
    assert body == {"original_content_hash": HASH, "recommendation": "reject",
                    "summary": "Wrong edition."}
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert "stci_test" not in result.output
    # an existing output is refused before a second review is sent
    again = run("stage-review", "batch", 9, review, "--idempotency-key", "k", "--output", out)
    assert again.exit_code and "exists" in again.output
    assert len(server) == 1


def test_an_invalid_review_is_refused_before_anything_is_sent(server, tmp_path):
    review = tmp_path / "review.json"
    review.write_text(json.dumps({"original_content_hash": HASH, "recommendation": "propose_revision",
                                  "summary": "Fix."}))
    result = run("stage-review", "correction", 4, review, "--idempotency-key", "k",
                 "--output", tmp_path / "o.json")
    assert result.exit_code and "edits must be" in result.output
    assert server == []


def test_clean_writes_each_repair_as_an_edit_of_the_batch_payload(server, tmp_path):
    item = tmp_path / "item.json"
    item.write_text(json.dumps(BATCH))
    out = tmp_path / "edits.json"
    assert run("clean", item, "--output", out).exit_code == 0
    edits = json.loads(out.read_text())
    assert edits[0] == {"path": ["works", 0, "sections", 0, "texts", 0, "content"],
                        "value": "Textus 0 exemplum."}
    assert len(edits) == 6
    assert "Authorization" not in server[0][2]  # the screen needs no key


def test_a_correction_shows_the_platform_screen_of_what_it_adds_and_is_not_machine_cleaned(tmp_path):
    item = tmp_path / "item.json"
    item.write_text(json.dumps(CORRECTION))
    shown = run("screen", item)
    assert "1 × split_word" in shown.output and "1 finding(s) the correction adds." in shown.output
    refused = run("clean", item, "--output", tmp_path / "e.json")
    assert refused.exit_code and "by hand" in refused.output


def test_diff_of_a_correction_shows_the_changed_words_beside_the_source(tmp_path):
    lines = editorial.diff_lines(CORRECTION, None)
    assert "-- ¶2" in lines
    assert "   source: Secundo." in lines
    assert "   words:  Secundum [-vetus.-] {+novum.+}" in lines
    assert lines[-1] == "1 paragraph(s) changed."
