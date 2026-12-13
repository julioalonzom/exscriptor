
from pathlib import Path
import json

from exscriptor.gemini_batch_run import make_config, make_request


def test_make_config_default(tmp_path):
    cfg = make_config()
    assert cfg["temperature"] == 0
    # high by default: medium saved ~5% and lost accuracy on every slice (e2e benchmark 2026-11-23)
    assert cfg["mediaResolution"] == "MEDIA_RESOLUTION_HIGH"
    assert "thinkingConfig" not in cfg
    assert "mediaResolution" not in make_config(resolution="default")


def test_make_config_knobs():
    cfg = make_config(resolution="high", thinking="minimal")
    assert cfg["mediaResolution"] == "MEDIA_RESOLUTION_HIGH"
    assert cfg["thinkingConfig"] == {"thinkingLevel": "minimal"}


def test_make_request_uses_prompt_and_key(tmp_path):
    img = tmp_path / "pg-007.jpg"
    img.write_bytes(b"\xff\xd8\xffjpeg")
    req = make_request(7, tmp_path, "TRANSCRIBE THIS")
    assert "metadata" not in req
    req = make_request(7, tmp_path, "TRANSCRIBE THIS", key=True)
    assert req["metadata"]["key"] == "pg-007"
    inner = req["request"]
    parts = inner["contents"][0]["parts"]
    assert parts[0]["text"] == "TRANSCRIBE THIS"
    assert parts[1]["inline_data"]["mime_type"] == "image/jpeg"


def test_submitting_pages_requires_an_explicit_model(tmp_path, monkeypatch):
    """A paid route must never run on a default model (AGENTS.md, Money)."""
    from typer.testing import CliRunner
    from exscriptor import gemini_batch_run as g

    def no_network(*a, **k):
        raise AssertionError("must refuse before any API call")
    monkeypatch.setattr(g, "call", no_network)
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("transcribe")
    result = CliRunner().invoke(g.app, [
        "--images", str(tmp_path), "--out", str(tmp_path / "out"),
        "--jobs", str(tmp_path / "jobs.json"), "--prompt-file", str(prompt),
        "--pages", "1-2"])
    assert result.exit_code != 0
    assert "--model" in result.output


def test_module_carries_no_default_model():
    from exscriptor import gemini_batch_run as g
    assert not hasattr(g, "MODEL")


def test_thinking_off_is_a_zero_budget():
    """Legacy models can still request a zero thinking budget."""
    assert make_config(thinking="off")["thinkingConfig"] == {"thinkingBudget": 0}


def test_gemini_38_refuses_unsupported_off_and_minimal():
    import pytest
    for level in (None, "off", "minimal"):
        with pytest.raises(ValueError, match="3.8.*low"):
            make_config(thinking=level, model="models/gemini-3.8-flash")
    assert make_config(thinking="low", model="models/gemini-3.8-flash")["thinkingConfig"] == {"thinkingLevel": "low"}


def test_gemini_38_page_submission_refuses_off_before_network(tmp_path, monkeypatch):
    import pytest
    from exscriptor import gemini_batch_run as g
    monkeypatch.setattr(g, "call", lambda *a, **k: pytest.fail("must refuse before network"))
    with pytest.raises(ValueError, match="3.8.*low"):
        g.submit(tmp_path, tmp_path, [1], 1, tmp_path / "jobs.json", "read", thinking="off",
                 model="models/gemini-3.8-flash")


def test_gemini_38_page_submission_requires_explicit_output_cap(tmp_path, monkeypatch):
    from exscriptor import gemini_batch_run as g
    (tmp_path / "pg-001.jpg").write_bytes(b"jpeg")
    sent = []
    monkeypatch.setattr(g, "call", lambda path, payload=None, **kwargs: sent.append(payload) or {
        "name": "batches/1", "metadata": {"state": "BATCH_STATE_PENDING"}})
    monkeypatch.setattr(g.time, "sleep", lambda *a: None)
    g.submit(tmp_path, tmp_path, [1], 1, tmp_path / "jobs.json", "read", thinking="low",
             model="models/gemini-3.8-flash")
    config = sent[0]["batch"]["input_config"]["requests"]["requests"][0]["request"]["generationConfig"]
    assert config["maxOutputTokens"] == 24000


def test_gemini_38_page_submission_sends_explicit_cap(tmp_path, monkeypatch):
    from exscriptor import gemini_batch_run as g
    (tmp_path / "pg-001.jpg").write_bytes(b"jpeg")
    sent = []
    monkeypatch.setattr(g, "call", lambda path, payload=None, **kwargs: sent.append(payload) or {
        "name": "batches/1", "metadata": {"state": "BATCH_STATE_PENDING"}})
    monkeypatch.setattr(g.time, "sleep", lambda *a: None)
    g.submit(tmp_path, tmp_path, [1], 1, tmp_path / "jobs.json", "read", thinking="low",
             model="models/gemini-3.8-flash")
    config = sent[0]["batch"]["input_config"]["requests"]["requests"][0]["request"]["generationConfig"]
    assert config["thinkingConfig"] == {"thinkingLevel": "low"}
    assert config["maxOutputTokens"] == 24000


def _job_status(items):
    return {"response": {"inlinedResponses": {"inlinedResponses": items}}}


def _item(page, text, finish="STOP"):
    return {"key": f"pg-{page:03d}", "response": {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}}}


def test_harvest_rejects_a_page_that_did_not_finish(tmp_path):
    """A page cut by the token cap or a recitation block is never written as a page file."""
    from exscriptor.gemini_batch_run import harvest
    job = {"name": "batches/x", "pages": [1, 2], "first_page": 1}
    harvest(job, _job_status([_item(1, "whole page"), _item(2, "half a pa", "MAX_TOKENS")]), tmp_path)
    assert (tmp_path / "pg-001.md").read_text() == "whole page\n"
    assert not (tmp_path / "pg-002.md").exists()
    assert "MAX_TOKENS" in (tmp_path / "rejected" / "pg-002.md").read_text()
    usage = [json.loads(l) for l in (tmp_path / "usage.jsonl").read_text().splitlines()]
    assert [u["finish"] for u in usage] == ["STOP", "MAX_TOKENS"]


def test_a_rejected_page_is_submitted_again(tmp_path, monkeypatch):
    """Resubmission follows the page files, not the job list: a page with no file goes out again."""
    from exscriptor import gemini_batch_run as g
    (tmp_path / "pg-001.jpg").write_bytes(b"\xff\xd8\xffjpeg")
    (tmp_path / "pg-002.jpg").write_bytes(b"\xff\xd8\xffjpeg")
    out = tmp_path / "out"; out.mkdir()
    (out / "pg-001.md").write_text("done\n")
    jobs = tmp_path / "jobs.json"
    jobs.write_text(json.dumps([{"name": "batches/old", "pages": [1, 2], "first_page": 1,
                                 "state": "BATCH_STATE_SUCCEEDED", "harvested": True}]))
    sent = []
    monkeypatch.setattr(g, "call", lambda path, payload=None, **k: sent.append(payload) or
                        {"name": "batches/new", "metadata": {"state": "PENDING"}})
    monkeypatch.setattr(g.time, "sleep", lambda s: None)
    g.submit(out, tmp_path, [1, 2], 15, jobs, "p", model="models/m")
    keys = [r["metadata"]["key"] for r in sent[0]["batch"]["input_config"]["requests"]["requests"]]
    assert keys == ["pg-002"]


def test_poll_survives_a_transient_5xx(tmp_path, monkeypatch, capsys):
    """One failed status check must not kill the run: the job is retried next poll.

    Tome VIII died mid-poll on a single HTTP 500 "Failed to convert server response
    to JSON", with forty batches in flight and nothing wrong with any of them.
    """
    import exscriptor.gemini_batch_run as gbr

    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text(json.dumps([{"name": "batches/one", "pages": [7], "state": "PENDING"}]))
    calls = []

    def flaky(name):
        calls.append(name)
        if len(calls) == 1:
            raise RuntimeError("HTTP 500 {\"status\": \"INTERNAL\"}")
        return {"metadata": {"state": "BATCH_STATE_SUCCEEDED"},
                "response": {"inlinedResponses": {"inlinedResponses": []}}}

    monkeypatch.setattr(gbr, "call", flaky)
    monkeypatch.setattr(gbr.time, "sleep", lambda s: None)
    gbr.poll(jobs_path, tmp_path / "out", wait_s=5)
    assert calls == ["batches/one", "batches/one"], calls
    assert json.loads(jobs_path.read_text())[0]["state"] == "BATCH_STATE_SUCCEEDED"
    assert "retried next poll" in capsys.readouterr().out


def test_poll_once_harvests_terminal_and_counts_running(tmp_path, monkeypatch):
    """poll_once is the free pass main() runs before submitting: it must harvest what is
    done and report what is not, so a refused submit costs no finished page."""
    import exscriptor.gemini_batch_run as gbr

    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text(json.dumps([
        {"name": "batches/done", "pages": [7], "state": "BATCH_STATE_RUNNING"},
        {"name": "batches/live", "pages": [8], "state": "BATCH_STATE_RUNNING"},
    ]))
    import base64

    def fake_call(name):
        if name.endswith("live"):
            return {"metadata": {"state": "BATCH_STATE_RUNNING"}}
        return {"metadata": {"state": "BATCH_STATE_SUCCEEDED"},
                "response": {"inlinedResponses": {"inlinedResponses": [
                    {"metadata": {"key": "pg-007"},
                     "response": {"candidates": [{"finishReason": "STOP",
                                                  "content": {"parts": [{"text": "pagina septima"}]}}]}}]}}}

    monkeypatch.setattr(gbr, "call", fake_call)
    assert gbr.poll_once(jobs_path, tmp_path / "out") == 1
    assert (tmp_path / "out" / "pg-007.md").read_text().strip() == "pagina septima"
    assert json.loads(jobs_path.read_text())[1]["state"] == "BATCH_STATE_RUNNING"


def test_call_defaults_to_post_with_payload_surfaces_stderr_and_tags_billing(monkeypatch):
    import pytest
    import exscriptor.gemini_batch_run as gbr

    seen = []

    class Proc:
        def __init__(self, rc, stdout, stderr=b""):
            self.returncode, self.stdout, self.stderr = rc, stdout, stderr

    monkeypatch.setattr(gbr, "api_key", lambda: "k")

    def fake_run(cmd, **kw):
        seen.append(cmd)
        return Proc(0, b'{"ok": true}\n200')

    monkeypatch.setattr(gbr.subprocess, "run", fake_run)
    assert gbr.call("m:generateContent", {"contents": []}) == {"ok": True}
    assert seen[0][seen[0].index("-X") + 1] == "POST"

    monkeypatch.setattr(gbr.subprocess, "run", lambda cmd, **kw: Proc(28, b"\n000", b"Operation timed out"))
    with pytest.raises(RuntimeError, match="Operation timed out"):
        gbr.call("batches/1")

    monkeypatch.setattr(
        gbr.subprocess, "run",
        lambda cmd, **kw: Proc(0, b'{"error": {"status": "RESOURCE_EXHAUSTED"}}\n402'),
    )
    with pytest.raises(RuntimeError, match="BILLING/QUOTA HTTP 402"):
        gbr.call("m:batchGenerateContent", {"batch": {}})


def _jpeg(w, h):
    """SOI, an APP0 segment, then a baseline frame header carrying the size."""
    return (b"\xff\xd8" + b"\xff\xe0\x00\x04ab" + b"\xff\xc0\x00\x11\x08"
            + h.to_bytes(2, "big") + w.to_bytes(2, "big") + b"\x03" + b"\x00" * 9)


def test_a_thumbnail_is_refused_before_any_request(tmp_path, monkeypatch):
    """Brizeño's 94x159 leaves came back as fluent Latin that is on no page: refuse, don't pay."""
    from exscriptor import gemini_batch_run as g
    assert g.jpeg_size(_jpeg(94, 159)) == (94, 159)
    (tmp_path / "pg-001.jpg").write_bytes(_jpeg(2000, 3000))
    (tmp_path / "pg-002.jpg").write_bytes(_jpeg(94, 159))
    monkeypatch.setattr(g, "call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    import pytest
    with pytest.raises(SystemExit, match="pg-002 is 94x159"):
        g.submit(tmp_path / "out", tmp_path, [1, 2], 15, tmp_path / "jobs.json", "p", model="models/m")
    assert g.too_small(tmp_path, [1]) == []


def test_a_page_the_reader_did_not_finish_twice_is_not_submitted_a_third_time(tmp_path, monkeypatch, capsys):
    """Do not grind: a refusal is the provider's, and a third request buys nothing."""
    import pytest
    from exscriptor import gemini_batch_run as g
    (tmp_path / "pg-002.jpg").write_bytes(b"\xff\xd8\xffjpeg")
    out = tmp_path / "out"; out.mkdir()
    (out / "usage.jsonl").write_text((json.dumps({"page": 2, "finish": "RECITATION"}) + "\n") * 2)
    monkeypatch.setattr(g, "call", lambda *a, **k: pytest.fail("submitted a page withheld twice"))
    g.submit(out, tmp_path, [2], 15, tmp_path / "jobs.json", "p", model="models/m")
    assert "pg-002" in capsys.readouterr().out
