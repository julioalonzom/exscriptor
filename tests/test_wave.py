import hashlib
import json
from pathlib import Path

import pytest

from exscriptor import wave


def _work(tmp_path, slug, deletes=0, texts_each=2, waived=(), report=True):
    """A per-work manifest past its own preflight, with an en alignment report."""
    ops = [{"op": "update_work", "expected": {}, "set": {"canonical_key": slug}}]
    ops += [{"op": "delete_section", "section_id": i, "delete_texts": True,
             "expected_text_ids": list(range(i * 10, i * 10 + texts_each))} for i in range(deletes)]
    ops.append({"op": "add_sections", "parent_id": None, "sections": [
        {"section_key": "dialogue", "slug": "dialogue", "texts": [
            {"language": "grc", "content": "Α.", "source_key": "src-grc"},
            {"language": "en", "content": "A.", "source_key": "src-en"}]}]})
    m = {"schema_version": 1, "batch_slug": f"{slug}-x", "title": slug, "summary": "s", "authors": [],
         "sources": [{"source_key": "src-grc", "url": "u"}, {"source_key": "src-en", "url": "u"}],
         "works": [{"slug": slug, "mode": "edit", "operations": ops}]}
    d = tmp_path / "w"
    (d / "manifests").mkdir(parents=True, exist_ok=True)
    (d / "alignment").mkdir(exist_ok=True)
    p = d / "manifests" / f"{slug}-x.json"
    p.write_text(json.dumps(m))
    pre = {"passed": True, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
           "gates": {"parity": {"waived": [{"finding": f, "reason": "the translator's own notes"} for f in waived]}}}
    p.with_name(p.stem + ".preflight.json").write_text(json.dumps(pre))
    if report:
        (d / "alignment" / f"{slug}-x.json").write_text(json.dumps(
            {"source_language": "grc", "target": "en", "seed": 0, "sections": {"dialogue": {"flags": [1]}}}))
    return p


def test_parts_keep_every_new_op_first_and_split_only_deletions():
    ops = [{"op": "update_work"}] + [{"op": "delete_section", "expected_text_ids": [1, 2]} for _ in range(200)] \
        + [{"op": "add_sections", "sections": [{"texts": [1, 2]}]}]
    ps = wave.parts(ops, lines=290)
    assert ps[0][0]["op"] == "update_work" and ps[0][-1]["op"] == "add_sections"
    assert sum(len(p) for p in ps) == len(ops)
    for p in ps:
        assert sum(wave.cost(o) + wave.new_lines(o) for o in p) <= 290
    assert all(o["op"] == "delete_section" for p in ps[1:] for o in p)
    assert wave.parts([{"op": "update_work"}]) == [[{"op": "update_work"}]]


def test_join_waves_qualify_reports_and_waivers_and_order_the_parts(tmp_path):
    big = _work(tmp_path, "big", deletes=150, waived=["dialogue: footnotes differ: en=2, grc=0"])
    small = [_work(tmp_path, f"s{i}") for i in range(4)]
    out = tmp_path / "w"
    paths = wave.join([big, *small], out, "pass", "Plato", "Rebuilt.", max_works=3, max_mb=4.0)
    rows = json.loads((out / "manifests" / "pass.waves.json").read_text())
    assert [r["works"] for r in rows] == [["big"], ["s0", "s1", "big"], ["s2", "s3"]]  # the part takes a place
    w1, w2 = (json.loads(p.read_text()) for p in paths[:2])
    assert w1["title"] == "Plato, wave 1 of 3" and "approve the waves in order" in w1["summary"]
    assert "big (part 2 of 2)" in w2["summary"] and "Approve after wave 1" in w2["summary"]
    assert all(o["op"] == "delete_section" for o in w2["works"][-1]["operations"])
    rep2 = json.loads((out / "alignment" / "pass-2.json").read_text())
    assert set(rep2["sections"]) == {"s0/dialogue", "s1/dialogue"}  # the part carries no text
    rep1 = json.loads((out / "alignment" / "pass-1.json").read_text())
    assert set(rep1["sections"]) == {"dialogue"}  # one work: bare keys
    W = json.loads((out / "preflight-waivers.json").read_text())
    assert {"gate": "parity", "finding": "big/dialogue: footnotes differ: en=2, grc=0",
            "reason": "the translator's own notes"} in W
    assert wave.after_ids(rows, 1, {"pass-1.json": 1437}) == [1437]
    assert wave.after_ids(rows, 2, {"pass-1.json": 1437, "pass-2.json": 1438}) == []


def test_join_refuses_a_work_whose_preflight_is_stale(tmp_path):
    p = _work(tmp_path, "a")
    p.write_text(p.read_text() + " ")
    with pytest.raises(SystemExit, match="preflight has not passed"):
        wave.join([p], tmp_path / "w", "pass", "T", "S")


def test_join_carries_create_works_whole(tmp_path):
    ps = []
    for slug in ("a", "b"):
        p = _work(tmp_path, slug)
        m = json.loads(p.read_text())
        w = m["works"][0]
        del w["operations"], w["mode"]
        w.update(import_mode="create", sections=[{"section_key": "c1", "texts": [{"language": "en", "content": "A."}]}])
        p.write_text(json.dumps(m))
        p.with_name(p.stem + ".preflight.json").write_text(json.dumps(
            {"passed": True, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "gates": {}}))
        ps.append(p)
    (path,) = wave.join(ps, tmp_path / "w", "new", "Two works", "New works.")
    batch = json.loads(path.read_text())
    assert [w["slug"] for w in batch["works"]] == ["a", "b"]
    assert all("operations" not in w and w["sections"][0]["section_key"] == "c1" for w in batch["works"])
    rep = json.loads((tmp_path / "w" / "alignment" / "new-1.json").read_text())
    assert set(rep["sections"]) == {"a/dialogue", "b/dialogue"}


def test_stage_skips_a_wave_already_staged_with_the_same_bytes(tmp_path, monkeypatch):
    d = tmp_path / "w"
    (d / "manifests").mkdir(parents=True)
    for n in (1, 2):
        (d / "manifests" / f"pass-{n}.json").write_text(json.dumps({"n": n}))
    (d / "manifests" / "pass.waves.json").write_text(json.dumps(
        [{"manifest": "pass-1.json", "works": ["a"]}, {"manifest": "pass-2.json", "works": ["b"]}]))
    sha1 = hashlib.sha256((d / "manifests" / "pass-1.json").read_bytes()).hexdigest()
    (d / "staged.jsonl").write_text(json.dumps({"batch_id": 1494, "manifest": "pass-1.json", "sha256": sha1}) + "\n")
    ran = []

    class Done:
        returncode = 0

    monkeypatch.setattr(wave.subprocess, "run", lambda cmd, **k: ran.append(Path(cmd[-1]).name) or Done())
    wave.stage_cmd(d, "pass", submit="submit")
    assert ran == ["pass-2.json", "pass-2.json"]  # wave 1 neither preflighted nor submitted again
    (d / "manifests" / "pass-1.json").write_text(json.dumps({"n": 1, "fixed": True}))
    ran.clear()
    wave.stage_cmd(d, "pass", submit="submit", only=[1])
    assert ran == ["pass-1.json", "pass-1.json"]  # changed since: a revision, staged again
