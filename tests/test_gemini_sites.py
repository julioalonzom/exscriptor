import json

from exscriptor.gemini_sites import harvest, make_site_request


def test_a_site_request_names_neither_form_and_carries_both_images(tmp_path):
    (tmp_path / "c.png").write_bytes(b"png")
    (tmp_path / "z.png").write_bytes(b"zoom")
    site = {"id": "m41", "a": "mediar", "b": "media", "context": "non […] conceptus",
            "crop": str(tmp_path / "c.png"), "zoom": str(tmp_path / "z.png")}
    req = make_site_request(site)
    parts = req["request"]["contents"][0]["parts"]
    assert req["metadata"]["key"] == "m41"
    assert "non […] conceptus" in parts[0]["text"]
    assert "mediar" not in parts[0]["text"] and "media" not in parts[0]["text"]
    assert [p["inline_data"]["mime_type"] for p in parts[1:]] == ["image/png", "image/png"]
    assert make_site_request(site, thinking="low")["request"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}


def test_harvest_writes_one_reading_per_key(tmp_path):
    st = {"response": {"inlinedResponses": {"inlinedResponses": [
        {"metadata": {"key": "m41"}, "response": {"candidates": [{"content": {"parts": [
            {"text": json.dumps({"found": True, "word": "mediat", "printed_line": "x",
                                 "confidence": "high", "note": ""})}]}}]}},
        {"key": "m42", "response": {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}},
    ]}}}
    assert harvest(st, {"m41": {"unit": "pg-085", "a": "mediar"}}, tmp_path) == 2
    rows = [json.loads(l) for l in (tmp_path / "readings.jsonl").read_text().splitlines()]
    assert rows[0]["word"] == "mediat" and rows[0]["edition"] == "mediar"
    assert "error" in rows[1]


def test_a_site_not_found_in_its_crop_is_resent_once_with_its_page(tmp_path, monkeypatch):
    # Hurtado p3-021: the OCR lost p. 35's lines, the crop held a look-alike line, and the
    # reader rightly said the passage was not there.
    import exscriptor.gemini_sites as G
    from PIL import Image
    (tmp_path / "c.png").write_bytes(b"img")
    Image.new("RGB", (4000, 6000), "white").save(tmp_path / "p.jpg")
    sites = [{"id": "w02", "unit": "pg-035", "a": "ſecúda", "context": "in prima, & […] propoſitione, & negatos",
              "crop": str(tmp_path / "c.png"), "page": str(tmp_path / "p.jpg")},
             {"id": "w03", "unit": "pg-064", "a": "hæc", "context": "Quia verò […] ſententia",
              "crop": str(tmp_path / "c.png"), "page": str(tmp_path / "p.jpg")}]
    out = tmp_path / "run"
    out.mkdir()
    (out / "readings.jsonl").write_text(
        json.dumps({"id": "w02", "found": False, "word": ""}) + "\n" + json.dumps({"id": "w03", "found": True, "word": "hęc"}) + "\n")
    sent = []
    monkeypatch.setattr(G, "call", lambda path, payload=None, method="GET": sent.append(payload) or {"name": "batches/1"})
    G.submit(sites, out, "models/m", 12)
    reqs = sent[0]["batch"]["input_config"]["requests"]["requests"]
    assert [q["metadata"]["key"] for q in reqs] == ["w02#page"]
    parts = reqs[0]["request"]["contents"][0]["parts"]
    assert "one whole page" in parts[0]["text"] and len(parts) == 2
    import base64, io
    assert Image.open(io.BytesIO(base64.b64decode(parts[1]["inline_data"]["data"]))).size == (2048, 3072)
    st = {"response": {"inlinedResponses": {"inlinedResponses": [{"metadata": {"key": "w02#page"}, "response": {
        "candidates": [{"content": {"parts": [{"text": json.dumps({"found": True, "word": "ſecũda"})}]}}]}}]}}}
    harvest(st, {s["id"]: s for s in sites}, out)
    last = json.loads((out / "readings.jsonl").read_text().splitlines()[-1])
    assert (last["id"], last["wide"], last["word"], last["unit"]) == ("w02", True, "ſecũda", "pg-035")
    (out / "jobs.json").write_text(json.dumps([{"name": "batches/1", "ids": ["w02#page"], "harvested": True}]))
    sent.clear()
    G.submit(sites, out, "models/m", 12)
    assert not sent  # read once wide: nothing left to send
    assert last["context"] == sites[0]["context"]
    G.submit(sites, out, "models/m", 12, wide=frozenset({"w03"}))  # preflight: w03 read on a look-alike line
    assert [q["metadata"]["key"] for q in sent[0]["batch"]["input_config"]["requests"]["requests"]] == ["w03#page"]


def test_the_print_is_described_not_assumed(tmp_path):
    from exscriptor.gemini_sites import make_site_request
    crop = tmp_path / "s1.png"; crop.write_bytes(b"\x89PNG")
    req = make_site_request({"id": "s1", "context": "a […] b", "crop": str(crop)}, printed="in Rome in 1889")
    text = req["request"]["contents"][0]["parts"][0]["text"]
    assert "in Rome in 1889" in text and "17th" not in text


def test_an_adjudication_shows_both_readings_the_line_and_the_page(tmp_path):
    # Leonine s0040: shown only a marginal note's words, the model read the body text beside it.
    from PIL import Image
    (tmp_path / "c.png").write_bytes(b"png")
    Image.new("RGB", (40, 60), "white").save(tmp_path / "p.jpg")
    site = {"id": "s40", "a": "Qu lv art 2", "b": "dictum est et ideo", "context": "ut supra […] dictum est",
            "line": "ut supra^[⟦M⟧ Qu. lv, art. 2.] dictum est", "crop": str(tmp_path / "c.png"), "page": str(tmp_path / "p.jpg")}
    req = make_site_request(site, thinking="off", adjudicate=True)
    parts = req["request"]["contents"][0]["parts"]
    assert req["metadata"]["key"] == "s40#adj"
    assert all(x in parts[0]["text"] for x in ("Qu lv art 2", "dictum est et ideo", "^[⟦M⟧ Qu. lv, art. 2.]", "marginal note"))
    assert [p["inline_data"]["mime_type"] for p in parts[1:]] == ["image/png", "image/jpeg"]
    assert req["request"]["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}


def test_gemini_38_site_submission_refuses_off_before_network(tmp_path, monkeypatch):
    import pytest
    from exscriptor import gemini_sites as g
    crop = tmp_path / "crop.png"
    crop.write_bytes(b"png")
    site = {"id": "s1", "context": "a [...] b", "crop": str(crop)}
    monkeypatch.setattr(g, "call", lambda *a, **k: pytest.fail("must refuse before network"))
    with pytest.raises(ValueError, match="3.8.*low"):
        g.submit([site], tmp_path, "models/gemini-3.8-flash", 1, thinking="off")


def test_gemini_38_requires_explicit_site_output_cap(tmp_path, monkeypatch):
    from exscriptor import gemini_sites as g
    crop = tmp_path / "crop.png"
    crop.write_bytes(b"png")
    site = {"id": "s1", "context": "a [...] b", "crop": str(crop)}
    sent = []
    monkeypatch.setattr(g, "call", lambda path, payload=None, method="GET": sent.append(payload) or {"name": "batches/1"})
    g.submit([site], tmp_path, "models/gemini-3.8-flash", 1, thinking="low")
    req = sent[0]["batch"]["input_config"]["requests"]["requests"][0]["request"]
    assert req["generationConfig"]["maxOutputTokens"] == g.MAX_OUTPUT


def test_site_harvest_rejects_unfinished_json_but_records_usage(tmp_path):
    st = {"response": {"inlinedResponses": {"inlinedResponses": [{"metadata": {"key": "s1"}, "response": {
        "candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": json.dumps({"found": True, "word": "x"})}]}}],
        "usageMetadata": {"thoughtsTokenCount": 1000}}}]}}}
    harvest(st, {"s1": {}}, tmp_path)
    row = json.loads((tmp_path / "readings.jsonl").read_text())
    assert row["error"] == "finishReason MAX_TOKENS"
    assert row["usage"]["thoughtsTokenCount"] == 1000


def test_an_adjudicated_reading_is_marked_so_the_evidence_says_how_it_was_read(tmp_path):
    from exscriptor.collate import tiebreak_verdict
    st = {"response": {"inlinedResponses": {"inlinedResponses": [
        {"metadata": {"key": "s40#adj"}, "response": {"candidates": [{"content": {"parts": [
            {"text": json.dumps({"found": True, "word": "Qu. lv, art. 2.", "printed_line": "x",
                                 "confidence": "high", "note": ""})}]}}]}}]}}}
    harvest(st, {"s40": {"unit": "pg-081", "a": "Qu lv art 2"}}, tmp_path)
    row = json.loads((tmp_path / "readings.jsonl").read_text())
    assert row["id"] == "s40" and row["adjudicated"]
    site = {"id": "s40", "kind": "ocr-only", "a": "Qu lv art 2", "a_text": "Qu. lv, art. 2", "ocr": "dictum est et ideo"}
    reading, evidence = tiebreak_verdict(site, row)
    assert reading == "=a" and evidence.startswith("adjudicated")


def test_several_sites_of_one_page_go_in_one_request_and_come_back_as_one_reading_each(tmp_path, monkeypatch):
    # Measuring the Scotus V/VII/VIII repair: one request per site costs ~$0.0014, the page image and the
    # instructions paid again for every site; a page's sites in one request pay them once.
    import exscriptor.gemini_sites as G
    from PIL import Image
    Image.new("RGB", (40, 60), "white").save(tmp_path / "p1.jpg")
    Image.new("RGB", (40, 60), "white").save(tmp_path / "p2.jpg")
    def site(i, page):
        return {"id": i, "unit": "pg-011", "a": f"a{i}", "b": f"b{i}", "context": f"c […] {i}", "line": f"line {i}", "page": str(tmp_path / page)}
    sites = [site("s1", "p1.jpg"), site("s2", "p1.jpg"), site("s3", "p1.jpg"), site("s4", "p2.jpg")]
    sent = []
    monkeypatch.setattr(G, "call", lambda path, payload=None, method="GET": sent.append(payload) or {"name": "batches/1"})
    out = tmp_path / "run"
    out.mkdir()
    G.submit(sites, out, "models/m", 12, adjudicate=True, per_page=2)
    reqs = sent[0]["batch"]["input_config"]["requests"]["requests"]
    assert [q["metadata"]["key"] for q in reqs] == ["s1+s2#multi", "s3#multi", "s4#multi"]
    parts = reqs[0]["request"]["contents"][0]["parts"]
    assert len(parts) == 2 and all(x in parts[0]["text"] for x in ("[s1]", "[s2]", "as1", "bs2", "line s2")) and "[s3]" not in parts[0]["text"]
    assert reqs[0]["request"]["generationConfig"]["responseSchema"] == G.MULTI_SCHEMA
    jobs = json.loads((out / "jobs.json").read_text())
    assert jobs[0]["ids"][0] == "s1+s2#multi"
    # a second submit while that batch is pending sends nothing: the ids of a multi key are pending
    sent.clear()
    G.submit(sites, out, "models/m", 12, adjudicate=True, per_page=2)
    assert not sent
    answer = [{"id": "s2", "found": True, "word": "x2", "confidence": "high", "note": ""},
              {"id": "s1", "found": True, "word": "x1", "confidence": "high", "note": ""}]
    st = {"response": {"inlinedResponses": {"inlinedResponses": [{"metadata": {"key": "s1+s2#multi"}, "response": {
        "candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}], "usageMetadata": {"promptTokenCount": 3000}}},
        {"metadata": {"key": "s3#multi"}, "response": {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}}]}}}
    assert G.harvest(st, {s["id"]: s for s in sites}, out) == 3
    rows = {r["id"]: r for r in map(json.loads, (out / "readings.jsonl").read_text().splitlines())}
    assert (rows["s1"]["word"], rows["s2"]["word"]) == ("x1", "x2")
    assert rows["s1"]["adjudicated"] and rows["s1"]["multi"] == 2 and rows["s1"]["usage"]["promptTokenCount"] == 1500
    assert "error" in rows["s3"]  # left out of the answer: a re-run reads it again
    jobs[0]["harvested"] = True
    (out / "jobs.json").write_text(json.dumps(jobs))
    G.submit(sites, out, "models/m", 12, adjudicate=True, per_page=2)
    assert [q["metadata"]["key"] for q in sent[0]["batch"]["input_config"]["requests"]["requests"]] == ["s3#multi", "s4#multi"]
