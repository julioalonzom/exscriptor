from collections import Counter
import csv

import pytest

from typer.testing import CliRunner

from exscriptor import expand as ex
from exscriptor import lexicon as lx

LEX = Counter({"non": 274477, "nom": 280, "tamen": 41400, "voluntas": 900, "vel": 30000, "uel": 3,
               "universalis": 500, "quod": 90000, "pravorum": 46, "sed": 50000, "sit": 40000,
               "fit": 9000, "concursum": 50, "numquam": 999, "nunquam": 2507, "praecisam": 3,
               "obiectum": 800, "aeternus": 300, "et": 900000,
       "voluit": 5000, "volvit": 40, "ut": 80000, "vt": 2})


def run(text, **kw):
    kw.setdefault("rules", [])
    kw.setdefault("decisions", [])
    kw.setdefault("lexicon", LEX)
    return ex.expand_text(text, "p001", **kw)


def test_builtin_and_lexicon_decisions():
    r = run("Nõ uel prauorum & æternus, tamẽ obiectũ ſed &c. QVOD")
    # &c. is etc., and etc. is the house's et cetera (BUILTIN_ABBREVIATIONS)
    assert r.text == "Non vel pravorum et aeternus, tamen obiectum sed et cetera QUOD"
    methods = Counter(m for _, _, m, _ in r.changes)
    assert methods["lexicon"] >= 5 and methods["rule"] >= 3
    assert r.pending == []


def test_marks_without_a_decision_stay_and_are_pending():
    r = run("ꝓcisam nũquam tõpus")
    assert r.text == "ꝓcisam nũquam tõpus"
    assert [(t, s) for t, _, s, _ in r.pending] == [("ꝓcisam", "other-marks"), ("nũquam", "variant"),
                                                     ("tõpus", "none")]


def test_table_rules_and_editor_decisions_win():
    rules = [ex.Rule("ꝓ", "pro", "literal"), ex.Rule(r"^(.*)q;$", r"\1que", "regex",
                                                    __import__("re").compile(r"^(.*)q;$"))]
    dec = [ex.Decision("p001", "ꝓcisam", "1", "praecisam", "scan", "p. 4: p-bar, not p-loop")]
    r = run("ꝓcisam ꝓcisam ꝓ", rules=rules, decisions=dec)
    # 2nd occurrence: the table yields a non-word, so it waits for the editor
    assert r.text == "praecisam ꝓcisam ꝓ"
    assert [(t, s) for t, _, s, _ in r.pending] == [("ꝓcisam", "rule-oov"), ("ꝓ", "rule-oov")]


def test_prefer_breaks_a_variant_by_the_editions_habit():
    r = run("nũquam", prefer=Counter({"numquam": 4}))
    assert r.text == "numquam"


def test_comments_copied_untouched():
    r = run("nõ <!-- notes: nõ as printed -->")
    assert r.text == "non <!-- notes: nõ as printed -->"


def test_long_s_report():
    assert ex.long_s_report(["fed fit"], LEX) == []  # no long s in the print: an f is an f
    rows = ex.long_s_report(["fed fit ſic"], LEX)
    assert ("fed", 1, "sed", 50000, "misread") in rows
    assert ("fit", 1, "sit", 40000, "context") in rows


def test_cli_writes_edition_and_record_and_blocks_on_pending(tmp_path):
    (tmp_path / "dip").mkdir()
    (tmp_path / "dip/p001.md").write_text("Nõ uel tõpus.\n")
    lexf = tmp_path / "lex.json"
    lx.save(LEX, lexf, 1)
    args = ["--pages", str(tmp_path / "dip/*.md"), "--out-dir", str(tmp_path / "ed"),
            "--record", str(tmp_path / "expansions.tsv"), "--lexicon", str(lexf)]
    r = CliRunner().invoke(ex.app, ["run"] + args)
    assert r.exit_code == 1 and "pending" in r.output
    (tmp_path / "decisions.tsv").write_text("page\ttoken\toccurrence\tedition\tmethod\tevidence\n"
                                            "p001\ttõpus\t1\ttempus\tscan\tp. 1 line 3: e with bar\n")
    r = CliRunner().invoke(ex.app, ["run"] + args + ["--decisions", str(tmp_path / "decisions.tsv")])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "ed/p001.md").read_text() == "Non vel tempus.\n"
    with (tmp_path / "expansions.tsv").open(newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert any(row["diplomatic"] == "tõpus" and row["edition"] == "tempus"
               and row["method"] == "scan" for row in rows)


def test_a_form_one_source_attests_never_respells_the_print(tmp_path):
    # Billuart t5 pg-388: the print's vitupero became uitupero because one
    # live work's misread was the only spelling the lexicon knew.
    (tmp_path / "dip").mkdir()
    (tmp_path / "dip/p001.md").write_text("nec vitupero, nec uel.\n")
    lexf = tmp_path / "lex.json"
    forms = LEX + Counter({"uitupero": 1})
    lx.save(forms, lexf, 2, spread=Counter({f: 2 for f in LEX}) + Counter({"uitupero": 1}))
    r = CliRunner().invoke(ex.app, ["run", "--pages", str(tmp_path / "dip/*.md"), "--out-dir",
                                    str(tmp_path / "ed"), "--record", str(tmp_path / "x.tsv"),
                                    "--lexicon", str(lexf)])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "ed/p001.md").read_text() == "nec vitupero, nec vel.\n"


def test_accents_and_capital_v():
    r = run("Quòd à verò SVMMARIVM QVAESTIO XIV aër")
    assert r.text == "Quod a vero SUMMARIUM QUAESTIO XIV aër"


def test_a_nasal_stroke_cut_like_an_accent_is_a_nasal_bar():
    # Hurtado 1624 (pilot 3): the fount's nasal stroke over o and a slants
    # like an acute, so the reader writes reſpódeo; stripped as an accent it
    # published respodeo. A real accent leaves a known word and stays one.
    lex = LEX + Counter({"respondeo": 3000, "contingens": 2000, "nusquam": 900,
                         "simulque": 400, "qua": 20000, "quam": 30000})
    r = run("reſpódeo cótingens nuſquá ſimúlque quá", lexicon=lex)
    assert r.text == "respondeo contingens nusquam simulque qua"
    assert ("reſpódeo", "respondeo", "lexicon", "unique") in r.changes


def test_roman_numerals_untouched():
    assert run("lib. iv, cap. xv, lxv, v. XIV vlli").text == "lib. IV, cap. XV, lxv, v. XIV ulli"  # u/v never touches a numeral; rule 1 capitalizes a citation one


def test_lexicon_never_turns_a_word_into_a_numeral():
    lex = LEX + Counter({"v": 11717, "u": 16, "lv": 300, "iv": 4000, "iu": 22})
    assert run("u Lu iu", lexicon=lex).text == "u Lu iu"


def test_allowed_tokens_kept_verbatim():
    assert run("Peñà cùm", keep={"Peñà"}).text == "Peñà cum"


def test_medial_v_is_never_varied():
    assert run("volvit voluit vt uoluit").text == "volvit voluit ut voluit"


def test_small_caps_v_and_vowel_u_fallback():
    assert run("Qvibvs vbiqve concursiua QVibus").text == "Quibus ubique concursiva QUibus"


def test_brief_lists_each_mark_with_code_points(tmp_path):
    table = tmp_path / "abbreviations.tsv"
    table.write_text("pattern\texpansion\tkind\tnote\tglyph\n"
                     "ꝓ\tpro\tliteral\tp with loop through the descender, p. 12\t\n"
                     "^(.*)q;$\t\\1que\tregex\tsemicolon after q at a word's end\tq;\n")
    out = CliRunner().invoke(ex.app, ["brief", str(table)]).output
    assert "`ꝓ` (U+A753) -- p with loop" in out
    assert "`q;`" in out and "ſ (U+017F)" in out


def test_non_letter_marks_expand_in_running_text():
    r = run("Deus ⁊ homo <!-- notes: ⁊ seen -->", rules=[ex.Rule("÷", "est", "literal")])
    assert r.text == "Deus et homo <!-- notes: ⁊ seen -->"
    assert run("id ÷ verum", rules=[ex.Rule("÷", "est", "literal")]).text == "id est verum"


def test_text_regex_rule_consumes_abbreviation_stop_before_token_normalization(tmp_path):
    table = tmp_path / "abbreviations.tsv"
    table.write_text("pattern\texpansion\tkind\tnote\tglyph\n"
                     r"(?<=[A-Za-zſ])q\.(?=\s+[a-zſ])" + "\tq\ttext-regex\tabbreviation stop\tq\n"
                     r"(?<=[A-Za-zſ])q$" + "\tque\tregex\tenclitic\tq\n")
    rules = ex.read_table(table)
    r = run("bonumq. facit. q. 23. bonumq. Deus. <!-- bonumq. facit -->",
            rules=rules, lexicon=Counter({"bonumque": 10}))
    assert r.text == "bonumque facit. q. 23. bonumque. Deus. <!-- bonumq. facit -->"
    assert r.pending == []
    assert any(a == "q." and b == "q" and kind == "rule" for a,b,kind,_ in r.changes)


def test_long_s_doubt_closed_by_a_decision():
    d = [ex.Decision("p001", "fit", "1", "fit", "scan", "crossbar visible")]
    rows = ex.long_s_report(["fit ſic fit"], LEX, ["p001"], d)
    assert [r[:2] for r in rows] == [("fit", 1)]
    d.append(ex.Decision("p001", "fit", "2", "sit", "scan", "no crossbar"))
    assert ex.long_s_report(["fit ſic fit"], LEX, ["p001"], d) == []


def test_keep_uv_leaves_a_modern_print_alone():
    assert run("Patav. Prov. vt prauorum & æternus quòd", keep_uv=True).text == \
        "Patav. Prov. vt prauorum et aeternus quod"


def test_hyphen_fragment_is_decided_on_the_joined_word():
    lex = LEX + Counter({"iustitiam": 900, "ivstitiam": 0, "virtutem": 900, "iv": 4000})
    assert run("uel iu-", lexicon=lex).text == "vel iu-"  # no other half: left alone
    assert run("uel iu-", lexicon=lex, next_head="stitiam").text == "vel iu-"
    assert run("et uir-", lexicon=lex, next_head="tutem").text == "et vir-"
    assert run("uorum est", prev_tail="pra").text == "vorum est"


def test_cli_refuses_a_rerun_that_drops_the_recorded_options(tmp_path):
    (tmp_path / "dip").mkdir()
    (tmp_path / "dip/p001.md").write_text("Jésus toujours.\n")
    args = ["run", "--pages", str(tmp_path / "dip/*.md"), "--out-dir", str(tmp_path / "ed"),
            "--record", str(tmp_path / "expansions.tsv")]
    assert CliRunner().invoke(ex.app, args + ["--keep-uv"]).exit_code == 0
    built = (tmp_path / "ed/p001.md").read_text()
    assert (tmp_path / "ed/EXPAND.json").read_text() == '{\n "keep_uv": true\n}\n'
    r = CliRunner().invoke(ex.app, args)
    assert r.exit_code != 0 and "--keep-uv" in r.output
    assert (tmp_path / "ed/p001.md").read_text() == built
    assert CliRunner().invoke(ex.app, args + ["--new-flags"]).exit_code == 0
    # a new option (the editor's decisions, later) is recorded, not refused
    (tmp_path / "d.tsv").write_text("page\ttoken\toccurrence\tedition\tmethod\tevidence\n")
    assert CliRunner().invoke(ex.app, args + ["--decisions", str(tmp_path / "d.tsv")]).exit_code == 0
    assert '"decisions": "d.tsv"' in (tmp_path / "ed/EXPAND.json").read_text()


def test_cli_joins_seams_across_pages(tmp_path):
    (tmp_path / "pg-001.md").write_text("et pra-\n\n<!-- notes: joins-next: hyphen -->\n")
    (tmp_path / "pg-002.md").write_text("uorum est.\n")
    lexf = tmp_path / "lex.json"
    lexf.write_text(__import__("json").dumps({"forms": dict(LEX)}))
    out = tmp_path / "ed"
    r = CliRunner().invoke(ex.app, ["run", "--pages", str(tmp_path / "pg-*.md"), "--out-dir", str(out),
                                     "--record", str(tmp_path / "expansions.tsv"), "--lexicon", str(lexf)])
    assert r.exit_code == 0, r.output
    assert (out / "pg-002.md").read_text() == "vorum est.\n"


def test_consonantal_u_fallback_for_unknown_forms():
    assert run("uenerabilium conuocasse inuitantibus").text == "venerabilium convocasse invitantibus"


def test_editors_note_quotes_the_print_verbatim():
    # the note's uel is occurrence 1, so the decision on occurrence 3 is the last uel
    r = run("ad uiuificantem^[Editor's note: the print reads iuuificantem uel; read uiuificantem.] & uel uel",
            decisions=[ex.Decision("p001", "uel", "3", "uel", "editor", "kept as printed")])
    assert r.text == ("ad vivificantem^[Editor's note: the print reads iuuificantem uel; read uiuificantem.] "
                      "et vel uel")


def test_unmarked_uv_variant_goes_to_the_editor():
    lex = LEX + Counter({"praeuia": 300, "praevia": 400})
    r = run("praeuia", lexicon=lex)
    assert r.text == "praeuia" and [p[2] for p in r.pending] == ["uv-variant"]
    assert run("praeuia", lexicon=lex, keep_uv=True).pending == []
    d = [ex.Decision("*", "praeuia", "*", "praevia", "editor", "house u/v")]
    assert run("praeuia", lexicon=lex, decisions=d).text == "praevia"


def test_long_s_report_skips_capital_f():
    # long s has no capital form: Fit is an F, only the lower-case fit is a doubt
    assert [r[:2] for r in ex.long_s_report(["Fit ſic fit"], LEX)] == [("fit", 1)]


def test_rubric_marker_is_metadata_not_an_expandable_letter():
    decisions = [ex.Decision('p001', 'R', '1', 'Res', 'scan', 'Printed abbreviation.')]
    r = run('nõ^[⟦M⟧⟦R⟧ nõ] R', decisions=decisions)
    assert r.text == 'non^[⟦M⟧⟦R⟧ non] Res'
    assert [(a, b) for a, b, *_ in r.changes].count(('R', 'Res')) == 1


def test_rubric_editor_attachment_is_protected_as_an_editor_note():
    r = run("nõ^[⟦M⟧⟦R⟧ nõ.]^[⟦R-NOTE⟧ Editor's note: the print has nõ & æ.] nõ")
    assert r.text == "non^[⟦M⟧⟦R⟧ non.]^[⟦R-NOTE⟧ Editor's note: the print has nõ & æ.] non"


@pytest.mark.parametrize("expansion, separator", [(r"\n\n", "\n\n"),
                                                   (r"\r", "\r"),
                                                   (r"\r\n", "\r\n"),
                                                   (r"\t", "\t")])
def test_cli_text_rules_preserve_source_and_round_trip_control_characters(tmp_path, expansion, separator):

    source = tmp_path / "pg-001.md"
    original = "Praefatio. ***Item I:*** Vera.\n\n<!-- notes: copied verbatim -->\n"
    source.write_text(original)
    table = tmp_path / "editorial-rules.tsv"
    table.write_text("pattern\texpansion\tkind\tnote\n" +
                     r"(?<=\.)[ \t]+(?=\*\*\*Item )" + "\t" + expansion +
                     "\ttext-regex\tEditorial paragraph split\n")
    record = tmp_path / "expansions.tsv"
    out = tmp_path / "edition"
    args = ["run", "--pages", str(source), "--out-dir", str(out),
            "--record", str(record), "--table", str(table), "--keep-uv"]
    result = CliRunner().invoke(ex.app, args)
    assert result.exit_code == 0, result.output
    expected = original.replace(". ***Item", "." + separator + "***Item")
    assert source.read_text() == original
    assert (out / source.name).read_bytes() == expected.encode()
    assert "".join(original.split()) == "".join(expected.split())
    with record.open(newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert len(rows) == 1
    assert rows[0]["diplomatic"] == " "
    assert rows[0]["edition"] == separator
    assert rows[0]["count"] == "1"
    first_edition, first_record = (out / source.name).read_bytes(), record.read_bytes()
    assert CliRunner().invoke(ex.app, args).exit_code == 0
    assert (out / source.name).read_bytes() == first_edition
    assert record.read_bytes() == first_record


def test_the_que_mark_takes_its_sign_and_a_lone_q_stays_a_siglum():
    from exscriptor.expand import Rule, expand_text
    rules = [Rule("q$", "que", "regex", __import__("re").compile("q$"))]
    out = expand_text("easq; probat, sumq3, ut 1. p. q. 25. art. et c.6.q 5.", "pg-001",
                      rules=rules, decisions=[], lexicon=None).text
    assert out == "easque probat, sumque, ut 1. p. q. 25. art. et c.6.q 5."


def test_configured_paragraph_marks_split_and_keep_literal_exceptions(tmp_path):
    import hashlib, json
    (tmp_path / 'dip').mkdir()
    (tmp_path / 'dip/p001.md').write_text('Alpha. ¶ Beta. ¶ signature.\n')
    config = tmp_path / 'paragraphs.json'
    config.write_text(json.dumps({'marker': '¶', 'literal': {'p001': [2]}, 'page_sha256': {'p001': hashlib.sha256((tmp_path / 'dip/p001.md').read_bytes()).hexdigest()}}))
    args = ['run', '--pages', str(tmp_path / 'dip/*.md'), '--out-dir', str(tmp_path / 'ed'),
            '--record', str(tmp_path / 'expansions.tsv'), '--keep-uv', '--paragraphs', str(config)]
    result = CliRunner().invoke(ex.app, args)
    assert result.exit_code == 0, result.output
    assert (tmp_path / 'ed/p001.md').read_text() == 'Alpha.\n\nBeta. ¶ signature.\n'
    assert CliRunner().invoke(ex.app, args + ['--check']).exit_code == 0


def test_paragraph_rule_refuses_stale_literal_exception(tmp_path):
    import hashlib, json
    (tmp_path / 'dip').mkdir()
    (tmp_path / 'dip/p001.md').write_text('Alpha. ¶ Beta.\n')
    config = tmp_path / 'paragraphs.json'
    config.write_text(json.dumps({'marker': '¶', 'literal': {'p001': [2]}, 'page_sha256': {'p001': hashlib.sha256((tmp_path / 'dip/p001.md').read_bytes()).hexdigest()}}))
    result = CliRunner().invoke(ex.app, ['run', '--pages', str(tmp_path / 'dip/*.md'),
        '--out-dir', str(tmp_path / 'ed'), '--record', str(tmp_path / 'expansions.tsv'),
        '--paragraphs', str(config)])
    assert result.exit_code != 0


def test_paragraph_mark_at_page_start_and_literal_in_note():
    assert ex.paragraph_breaks('¶ First. ¶ Next.\n', 'p001', '¶', set())[0] == 'First.\n\nNext.\n'
    with pytest.raises(ValueError, match='inside a note'):
        ex.paragraph_breaks('Text.^[note ¶ signature]', 'p001', '¶', set())
    assert ex.paragraph_breaks('Text.^[note ¶ signature]', 'p001', '¶', {1})[0] == 'Text.^[note ¶ signature]'


def test_literal_exceptions_are_bound_to_their_source_page(tmp_path):
    import hashlib, json
    (tmp_path / 'dip').mkdir()
    page = tmp_path / 'dip/p001.md'
    page.write_text('¶ signature.\n')
    config = tmp_path / 'paragraphs.json'
    config.write_text(json.dumps({'marker': '¶', 'literal': {'p001': [1]},
        'page_sha256': {'p001': hashlib.sha256(page.read_bytes()).hexdigest()}}))
    args = ['run', '--pages', str(page), '--out-dir', str(tmp_path / 'ed'),
            '--record', str(tmp_path / 'expansions.tsv'), '--paragraphs', str(config)]
    assert CliRunner().invoke(ex.app, args).exit_code == 0
    page.write_text('¶ start. ¶ signature.\n')
    r = CliRunner().invoke(ex.app, args)
    assert r.exit_code != 0 and 'hash' in r.output.lower()


def test_stop_space_after_a_protected_note_is_dropped():
    # the space follows a note's closing bracket, a protected span: the stop still loses its space
    r = run("conclusio^[⟦M⟧ Editor's note: as printed.] : Id unde")
    assert r.text == "conclusio^[⟦M⟧ Editor's note: as printed.]: Id unde"
    assert run("Sit^[⟦M⟧ note.] : Id").text == "Sit^[⟦M⟧ note.]: Id"


def test_unknown_name_inside_a_sentence_keeps_its_u():
    # Billuart V: the consonantal-u fallback made Ivenin of Juenin and Bovillon of Bouillon
    assert run("ut docet Juenin et Bouillon. Euentus suauis").text == "ut docet Iuenin et Bouillon. Eventus suavis"


def test_a_drop_cap_read_with_its_small_capital_is_one_word_in_the_edition():
    res = ex.expand_text("DIco 1º. Absolvendus est.\n\n**QUæritur** an sit.\n\nIIae partis.\n\nSSmi Sacramenti.\n\n"
                         "^[⟦M⟧ *Q. 11.*] *DIco*: Iure.\n\nHÆc quaestio.^[ibid.]  2º. Medicus.\n\n"
                         "DE impedimento.\n\nIV quaestio.\n\nDIXI hoc.\n",
                         "pg-001", rules=[], decisions=[], lexicon=None)
    assert res.text.startswith("Dico 1º. Absolvendus est.\n\n**Quaeritur** an sit.\n\nIIae partis.\n\nSSmi Sacramenti.")
    assert "*Dico*: Iure." in res.text and "Haec quaestio.^[ibid.] 2º. Medicus." in res.text
    assert "DE impedimento.\n\nIV quaestio.\n\nDIXI hoc." in res.text      # whole capitals stay


def test_the_u_v_choice_comes_from_work_json(tmp_path):
    """A forgotten --keep-uv once restyled a modern print; work.json now decides."""
    import pytest, typer
    from exscriptor.expand import work_uv
    wj = tmp_path / "work.json"
    assert work_uv(wj, False) is False  # no work.json: the flag alone
    wj.write_text('{"uv": "as-printed"}')
    assert work_uv(wj, False) is True
    wj.write_text('{"uv": "normalize"}')
    assert work_uv(wj, False) is False
    with pytest.raises(typer.BadParameter):
        work_uv(wj, True)


def test_unambiguous_abbreviations_are_expanded():
    """sc./scil. are scilicet and etc. is et cetera: one expansion in every context, so
    no edition has to decide them (Julio, 2026-12-09)."""
    r = run("Dicitur sc. quod etc. et sequitur, scil. quod")
    assert r.text == "Dicitur scilicet quod et cetera et sequitur, scilicet quod"
    assert [c[3] for c in r.changes if c[2] == "rule"] == ["builtin:abbreviation"] * 3


def test_an_ambiguous_abbreviation_stays_as_printed():
    """cap. (caput? capite?) and lib. (liber? libro?) depend on their case: not expanded."""
    assert run("ut patet cap. IV lib. II").text == "ut patet cap. IV lib. II"


def test_the_edition_table_overrides_a_builtin_abbreviation(tmp_path):
    table = tmp_path / "abbreviations.tsv"
    table.write_text("pattern\texpansion\tkind\tnote\tglyph\n"
                     r"\betc\." + "\tetc.\ttext-regex\tthe edition keeps it\t\n")
    r = run("et cetera dicit etc. et", rules=ex.read_table(table))
    assert r.text == "et cetera dicit etc. et"
