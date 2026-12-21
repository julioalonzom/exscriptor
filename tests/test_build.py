import json

from typer.testing import CliRunner

from exscriptor import build


def test_build_stops_at_the_first_missing_piece_and_names_the_fix(tmp_path):
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}}))
    r = CliRunner().invoke(build.app, [str(tmp_path)])
    assert r.exit_code == 1 and "manifest.batch_slug" in r.output and "next:" in r.output


def test_facsimile_rows_are_stale_when_the_section_tree_changed(tmp_path):
    (tmp_path / "assembled").mkdir()
    (tmp_path / "assembled" / "a-1.md").write_text("Textus.")
    (tmp_path / "assembled" / "a-1-sectio-1.md").write_text("Sectio.")
    (tmp_path / "assembled" / "t.md").write_text("")             # a node: no text, no rows
    (tmp_path / "structure.json").write_text(json.dumps({"sections": [{"key": "t"}, {"key": "a-1"}]}))
    fm = tmp_path / "facsimile-manifest.json"
    fm.write_text(json.dumps([{"section_path": "t/a-1", "filename": "pg-001.jpg"}]))
    assert build._stale_facsimile(tmp_path, fm) == ""
    (tmp_path / "structure.json").write_text(json.dumps({"sections": [{"key": "t"}, {"key": "a-1"}, {"key": "a-1-sectio-1"}]}))
    assert "no rows for ['a-1-sectio-1']" in build._stale_facsimile(tmp_path, fm)
    (tmp_path / "structure.json").write_text(json.dumps({"sections": [{"key": "t"}]}))
    assert "rows under ['a-1']" in build._stale_facsimile(tmp_path, fm)


def test_a_work_without_facsimiles_skips_every_facsimile_step(tmp_path, monkeypatch):
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}, "facsimile": False,
                                                    "manifest": {"batch_slug": "w-v1"}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": []}))
    steps = []
    monkeypatch.setattr(build, "_run", lambda step, cmd: steps.append(step))
    r = CliRunner().invoke(build.app, [str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "facsimile" not in steps and "preflight" in steps


def test_a_work_with_facsimiles_still_aligns_and_fixes_them(tmp_path, monkeypatch):
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}, "manifest": {"batch_slug": "w-v1"}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": []}))
    steps = []
    monkeypatch.setattr(build, "_run", lambda step, cmd: steps.append(step))
    CliRunner().invoke(build.app, [str(tmp_path)])
    assert steps.count("facsimile") >= 2


def test_an_explicit_lexicon_reaches_expand_when_expand_json_lacks_one(tmp_path, monkeypatch):
    # Álvarez (2026-12-06): EXPAND.json without a lexicon, and build --lexicon was dropped,
    # so every nasal bar went to pending.tsv
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}, "facsimile": False,
                                                    "manifest": {"batch_slug": "w-v1"}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": []}))
    (tmp_path / "edition").mkdir()
    (tmp_path / "edition" / "EXPAND.json").write_text(json.dumps({"table": "abbreviations.tsv"}))
    lex = tmp_path / "lex.json"
    lex.write_text("{}")
    cmds = {}
    monkeypatch.setattr(build, "_run", lambda step, cmd: cmds.setdefault(step, cmd))
    r = CliRunner().invoke(build.app, [str(tmp_path), "--lexicon", str(lex)])
    assert r.exit_code == 0, r.output
    assert str(lex.resolve()) in cmds["expand"]


def test_edition_rules_and_dropped_layers_reach_assemble(tmp_path, monkeypatch):
    # Berthold on Proclus (2026-12-06): the commentary prints the text it comments on; each is its own work
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}, "facsimile": False,
                                                    "edition_rules": "edition_rules.py", "drop_layers": ["PROCLUS"],
                                                    "manifest": {"batch_slug": "w-v1"}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": []}))
    cmds = {}
    monkeypatch.setattr(build, "_run", lambda step, cmd: cmds.setdefault(step, cmd))
    r = CliRunner().invoke(build.app, [str(tmp_path)])
    assert r.exit_code == 0, r.output
    a = cmds["assemble"]
    assert a[a.index("--edition-rules") + 1] == str(tmp_path / "edition_rules.py")
    assert a[a.index("--drop-layer") + 1] == "PROCLUS"


def test_join_decisions_file_reaches_assemble(tmp_path, monkeypatch):
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}, "facsimile": False,
                                                    "manifest": {"batch_slug": "w-v1"}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": []}))
    cmds = {}
    monkeypatch.setattr(build, "_run", lambda step, cmd: cmds.setdefault(step, cmd))
    assert CliRunner().invoke(build.app, [str(tmp_path)]).exit_code == 0
    assert "--join-decisions" not in cmds["assemble"]
    cmds.clear()
    (tmp_path / "joins.json").write_text("{}")
    assert CliRunner().invoke(build.app, [str(tmp_path)]).exit_code == 0
    a = cmds["assemble"]
    assert a[a.index("--join-decisions") + 1] == str(tmp_path / "joins.json")


def test_a_table_added_after_the_first_build_reaches_expand(tmp_path, monkeypatch):
    # Correctorium (2026-12-11): abbreviations.tsv written in QA; EXPAND.json recorded none, so
    # build went on expanding « etc. » without it
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}, "facsimile": False,
                                                    "manifest": {"batch_slug": "w-v1"}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": []}))
    (tmp_path / "edition").mkdir()
    (tmp_path / "edition" / "EXPAND.json").write_text(json.dumps({"keep_uv": True}))
    (tmp_path / "abbreviations.tsv").write_text("mark\texpansion\n")
    cmds = {}
    monkeypatch.setattr(build, "_run", lambda step, cmd: cmds.setdefault(step, cmd))
    r = CliRunner().invoke(build.app, [str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert str((tmp_path / "abbreviations.tsv").resolve()) in cmds["expand"]


def test_a_translation_in_the_folder_is_built_into_the_batch(tmp_path, monkeypatch):
    # A rebuild after a fix ran « build <work> » and staged a Latin-only batch that passed preflight.
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}, "facsimile": False,
                                                    "languages": ["la", "en", "es"], "manifest": {"batch_slug": "w-v1"}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": []}))
    (tmp_path / "translation-en").mkdir()
    (tmp_path / "translation-en" / "q1.md").write_text("Text.")
    cmds = {}
    monkeypatch.setattr(build, "_run", lambda step, cmd: cmds.__setitem__(step, cmd))
    assert CliRunner().invoke(build.app, [str(tmp_path)]).exit_code == 0
    assert cmds["manifest"][cmds["manifest"].index("--languages") + 1] == "la,en"  # es: declared, not translated yet
    assert CliRunner().invoke(build.app, [str(tmp_path), "--languages", "la", "--force"]).exit_code == 0
    assert cmds["manifest"][cmds["manifest"].index("--languages") + 1] == "la"  # an explicit choice stands


def test_rows_are_stale_when_a_section_moved_under_another_parent(tmp_path):
    (tmp_path / "assembled").mkdir()
    (tmp_path / "assembled" / "a-1.md").write_text("Textus.")
    (tmp_path / "structure.json").write_text(json.dumps({"sections": [
        {"key": "liber"}, {"key": "tractatus", "parent": "liber"}, {"key": "a-1", "parent": "tractatus"}]}))
    fm = tmp_path / "facsimile-manifest.json"
    fm.write_text(json.dumps([{"section_path": "liber/a-1", "filename": "pg-001.jpg"}]))
    assert "liber/a-1" in build._stale_facsimile(tmp_path, fm)
    fm.write_text(json.dumps([{"section_path": "liber/tractatus/a-1", "filename": "pg-001.jpg"}]))
    assert build._stale_facsimile(tmp_path, fm) == ""


def test_a_data_file_the_edition_rules_read_rebuilds_the_latin(tmp_path):
    (tmp_path / "pg-001.md").write_text("Textus.")
    cfg = {"edition_rules": "edition_rules.py"}
    before = build.latin_inputs_sha(tmp_path, tmp_path, cfg, {})
    (tmp_path / "citations.tsv").write_text("a\tb\n")
    assert build.latin_inputs_sha(tmp_path, tmp_path, cfg, {}) != before
    before = build.latin_inputs_sha(tmp_path, tmp_path, cfg, {})
    (tmp_path / "expansions.tsv").write_text("derived")
    assert build.latin_inputs_sha(tmp_path, tmp_path, cfg, {}) == before


def test_check_rebuilds_a_copy_and_writes_nothing(tmp_path):
    work = tmp_path / "w"
    (work / "diplomatic").mkdir(parents=True)
    (work / "diplomatic" / "pg-001.md").write_text("<!-- page 1 -->\n\n# Caput\n\nTextus breuis.\n")
    (work / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 1}, "manifest": {"batch_slug": "w-v1"}}))
    before = {p: p.read_bytes() for p in work.rglob("*") if p.is_file()}
    ok, said = build.check(work)
    assert not ok and "[structure] FAILED" in said
    assert {p: p.read_bytes() for p in work.rglob("*") if p.is_file()} == before


def test_excluded_pages_are_not_asked_of_assemble(tmp_path, monkeypatch):
    # the Lyons Cajetan: leaves photographed twice, skipped by a work script because build did not
    (tmp_path / "work.json").write_text(json.dumps({"pages": {"first": 1, "last": 4, "exclude": [[2, 3]]},
                                                    "facsimile": False, "manifest": {"batch_slug": "w-v1"}}))
    (tmp_path / "structure.json").write_text(json.dumps({"sections": []}))
    seen = {}
    monkeypatch.setattr(build, "_run", lambda step, cmd: seen.setdefault(step, cmd))
    CliRunner().invoke(build.app, [str(tmp_path)])
    assert seen["assemble"][-2:] == ["--skip-range", "2-3"]


def test_a_lexicon_rebuilt_in_place_rebuilds_the_latin(tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    (tmp_path / "lex.json").write_text("{}")
    before = build.latin_inputs_sha(work, work, {}, {"lexicon": "../lex.json"})
    (tmp_path / "lex.json").write_text('{"a": 1}')
    assert build.latin_inputs_sha(work, work, {}, {"lexicon": "../lex.json"}) != before
