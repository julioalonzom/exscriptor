"""A staged batch is the one `exscriptor.build` made from the page files as they stand.

Poinsot De anima (2026-12-05) staged a manifest assembled with a scratch script (joinrun.py):
it passed every gate and no rebuild reproduces it. The build records what it made; preflight
refuses a manifest that is not that, or inputs changed since."""
import json

from exscriptor import build, preflight as pf


def work(tmp_path):
    w = tmp_path / "w"
    (w / "diplomatic").mkdir(parents=True)
    (w / "manifests").mkdir()
    (w / "work.json").write_text(json.dumps({"page_files": {"dir": "diplomatic"}, "manifest": {"batch_slug": "w-v1"}}))
    (w / "structure.json").write_text("{}")
    (w / "diplomatic" / "pg-001.md").write_text("Textus.\n")
    m = w / "manifests" / "w-v1.json"
    m.write_text(CREATE)
    return w, m


CREATE = json.dumps({"works": [{"import_mode": "create", "sections": [{"section_key": "s1", "texts": [
    {"language": "la", "content": "Textus."}]}]}]})


def gate(w, m):
    return pf.gate_build(m, w)


def test_a_built_manifest_passes_and_any_change_after_the_build_fails(tmp_path):
    w, m = work(tmp_path)
    assert "not one exscriptor.manifest wrote" in gate(w, m)[0]
    build.record(w, m)
    assert gate(w, m) == []
    (w / "assembled").mkdir()
    (w / "assembled" / "s1.md").write_text("Textus.\n")
    (w / "assembled" / "ASSEMBLY.json").write_text(json.dumps({"sections": {"s1": {
        "sha256": __import__("hashlib").sha256(b"Textus.").hexdigest()}}}))
    build.record(w, m)
    assert gate(w, m) == []
    (w / "assembled" / "s1.md").write_text("Textus iunctus a manu.\n")
    assert "not what exscriptor.assemble wrote" in gate(w, m)[0]
    (w / "assembled" / "s1.md").write_text("Textus.\n")
    (w / "diplomatic" / "pg-001.md").write_text("Textus correctus.\n")
    assert "changed since w-v1.json was written" in gate(w, m)[0]
    build.record(w, m)
    m.write_text(CREATE.replace("Textus.", "Textus emendatus."))
    assert "not one exscriptor.manifest wrote" in gate(w, m)[0]


def test_legacy_works_translation_and_edit_batches_are_not_asked(tmp_path):
    w, m = work(tmp_path)
    other = w / "manifests" / "w-en-v1.json"
    other.write_text(CREATE.replace('"create"', '"append_texts"').replace('"la"', '"en"'))
    assert gate(w, other) == []
    m.write_text(CREATE.replace('"create"', '"edit"'))
    assert gate(w, m) == []
    (w / "work.json").write_text("{}")
    m.write_text(CREATE)
    assert gate(w, m) == []
