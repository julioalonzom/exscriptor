import json

import pytest

from exscriptor import expand as ex
from exscriptor import house
from exscriptor import preflight as pf

MAP = """form\tedition\treason
charit\tcarit\tfalse h
caeter\tceter\tfalse ae
coeter\tceter\tfalse oe
coetern\tcoetern\tco-aeternus is genuine
quum$\tcum\tpseudo-classical
Sylvi\tSylvi\tthe name Sylvius
sylv\tsilv\tfalse y
intellig\tintellig\tscholastic form, kept (CT)
"""


@pytest.fixture
def rows(tmp_path):
    (tmp_path / house.MAP_NAME).write_text(MAP, encoding="utf-8")
    return house.read_map(tmp_path / house.MAP_NAME)


def test_respell_prefix_case_keep_and_whole_word(rows):
    got = {w: (house.respell(w, rows) or (w,))[0] for w in
           ["Charitas", "CAETERUM", "coeteris", "coeternus", "quum", "quumque", "Sylvius",
            "SYLVIUS", "sylvis", "Sylvae", "intelligere", "deus"]}
    assert got == {"Charitas": "Caritas", "CAETERUM": "CETERUM", "coeteris": "ceteris",
                   "coeternus": "coeternus", "quum": "cum", "quumque": "quumque",
                   "Sylvius": "Sylvius", "SYLVIUS": "SYLVIUS", "sylvis": "silvis", "Sylvae": "Silvae",
                   "intelligere": "intelligere", "deus": "deus"}


def test_map_refuses_rows_without_reason_or_twice(tmp_path):
    p = tmp_path / house.MAP_NAME
    p.write_text("form\tedition\treason\ncharit\tcarit\t\n", encoding="utf-8")
    with pytest.raises(ValueError, match="reason"):
        house.read_map(p)
    p.write_text("form\tedition\treason\ncharit\tcarit\th\nCharit\tcarit\th\ncharit\tcarit\tx\n", encoding="utf-8")
    with pytest.raises(ValueError, match="twice"):
        house.read_map(p)


def test_expand_applies_map_and_spacing_but_not_inside_editors_notes(rows):
    text = "Charitas est ; caetera quum sint :^[Editor's note: the print reads charitas.]"
    r = ex.expand_text(text, "p001", rules=[], decisions=[], lexicon=None, spelling=rows)
    assert r.text == "Caritas est; cetera cum sint:^[Editor's note: the print reads charitas.]"
    methods = {m for _, _, m, _ in r.changes}
    assert {"spelling", "rule"} <= methods


def test_expand_leaves_allow_file_tokens(rows):
    r = ex.expand_text("Charitas", "p001", rules=[], decisions=[], lexicon=None,
                       spelling=rows, keep={"Charitas"})
    assert r.text == "Charitas"


def test_spacing_keeps_markdown_tables_and_ellipses():
    t = "| a | b |\n| :--- | ---: |\nsic . . . non"
    assert house.fix_spacing(t) == (t, 0)
    assert house.fix_spacing("est : sed , non ?") == ("est: sed, non?", 3)
    # a stop before a note or an opening quote loses its space too
    assert house.fix_spacing("monachorum :^[⟦M⟧ note.] Non") == ("monachorum:^[⟦M⟧ note.] Non", 1)
    assert house.fix_spacing("ait August. : « Indurare") == ("ait August.: « Indurare", 1)
    # the space after a protected span (a rubric's note) is still a space before a stop
    assert house.fix_spacing("conclusio^[⟦M⟧⟦R⟧ Postrema.] : Id") == ("conclusio^[⟦M⟧⟦R⟧ Postrema.]: Id", 1)


def test_english_quotes_nesting_and_apostrophes():
    t = "He says « the Lord’s word « fiat » is true » and the Fathers’ reading."
    assert house.english_quotes(t) == "He says “the Lord’s word ‘fiat’ is true” and the Fathers’ reading."
    # a quote running over two paragraphs opens each again, at the outer level
    assert house.english_quotes("He writes: « One.\n\n« Two ». So.") == "He writes: “One.\n\n“Two”. So."


def test_english_quotes_refuse_a_repetition_mark():
    # the French print repeats « inside one quote: not a nested quote (Billot 1906, cap1_2_s3)
    with pytest.raises(ValueError, match="line 1"):
        house.english_quotes("He says: « Inspiration can be. « I maintain first: no ». So.")
    with pytest.raises(ValueError, match="line 2"):
        house.english_quotes("ok\nstray »")


def test_punctuation_rows_may_move_marks_or_case_never_letters(tmp_path):
    p = tmp_path / "punctuation.tsv"
    head = "page\tfind\toccurrence\treplace\trule\tevidence\n"
    p.write_text(head + "p001\tdicendum, quod\t1\tdicendum quod\tdaril-quod\tdeclarative\n"
                        "p001\tTheologus\t*\ttheologus\tcase-common\tcommon noun\n", encoding="utf-8")
    rows = house.read_punctuation(p)
    text, applied, stale = house.apply_punctuation("Theologus: dicendum, quod sic.", "p001", rows)
    assert text == "theologus: dicendum quod sic." and len(applied) == 2 and not stale
    _, _, stale = house.apply_punctuation("nihil", "p001", rows)
    assert len(stale) == 2
    p.write_text(head + "p001\tdicendum, quod\t1\tdicendum, quia\tdaril-quod\tx\n", encoding="utf-8")
    with pytest.raises(ValueError, match="changed a letter"):
        house.read_punctuation(p)
    p.write_text(head + "p001\tdicendum, quod\t1\tDicendum quod\tdaril-quod\tx\n", encoding="utf-8")
    with pytest.raises(ValueError, match="changed a letter or its case"):
        house.read_punctuation(p)
    p.write_text(head + "p001\ta, b\t1\ta b\tmy-taste\tx\n", encoding="utf-8")
    with pytest.raises(ValueError, match="closed list"):
        house.read_punctuation(p)


def test_preflight_gates_spelling_and_quotes(tmp_path):
    (tmp_path / house.MAP_NAME).write_text(MAP, encoding="utf-8")
    wd = tmp_path / "works" / "w"
    (wd / "manifests").mkdir(parents=True)
    m = {"work": {"slug": "w", "original_language": "la", "sections": [{
        "section_key": "s1", "title": "Prooemium",
        "texts": [{"language": "la", "role": "source", "content": "Charitas est ; sed non."},
                  {"language": "en", "role": "translation", "content": "Love « is »; but not."}]}]}}
    mp = wd / "manifests" / "m.json"
    mp.write_text(json.dumps(m), encoding="utf-8")
    rep = pf.run(mp, work_dir=wd)
    assert not rep["gates"]["spelling"]["passed"]
    assert any("Charitas->Caritas" in f for f in rep["gates"]["spelling"]["findings"])
    assert any("before a stop" in f for f in rep["gates"]["spelling"]["findings"])
    assert not rep["gates"]["quotes"]["passed"]
    assert rep["info"]["spelling-map"]["sha"]


def test_seam_fragments_keep_the_halves_a_page_break_splits(tmp_path):
    """simi- + liter is one word: respelling the half that a rule matches
    (liter -> litter) would assemble similitter."""
    (tmp_path / house.MAP_NAME).write_text(MAP + "liter\tlitter\tclassicized\n", encoding="utf-8")
    pages = tmp_path / "transcription"
    pages.mkdir()
    a = pages / "p001.md"
    b = pages / "p002.md"
    a.write_text("ergo simi-\n\n<!-- notes: catchword: liter; joins-next: hyphen -->\n", encoding="utf-8")
    b.write_text("liter cum reprobis, et charitas.\n\n<!-- notes: joins-next: space -->\n", encoding="utf-8")
    kept = house.seam_fragments([a, b])
    assert kept[a] == {"simi"} and kept[b] == {"liter"}
    assert not any(v for v in house.seam_fragments([a]).values() if v != {"simi"})
    # the halves survive `apply`, the whole word inside the line does not
    from typer.testing import CliRunner
    runner = CliRunner()
    result = runner.invoke(house.app, ["apply", str(pages / "p0*.md")])
    assert result.exit_code == 0, result.output
    assert b.read_text().startswith("liter cum reprobis, et caritas.")
    assert a.read_text().startswith("ergo simi-")


def test_expand_decides_a_page_break_word_on_the_joined_word(rows, tmp_path):
    rows2 = rows + [house.Row("liter", "litter", False, False, "test")]
    rows2 = sorted(rows2, key=lambda r: (-len(r.form), not r.whole))
    a = ex.expand_text("sed simi-", "p1", rules=[], decisions=[], lexicon=None, spelling=rows2,
                       next_head="liter")
    b = ex.expand_text("liter dicit, liter", "p2", rules=[], decisions=[], lexicon=None,
                       spelling=rows2, prev_tail="simi")
    assert a.text == "sed simi-" and b.text.startswith("liter dicit")
    c = ex.expand_text("Charitas et cha-<!-- notes -->", "p1", rules=[], decisions=[], lexicon=None,
                       spelling=rows, next_head="ritas")
    assert c.text == "Caritas et ca-<!-- notes -->"


def test_rekey_carries_only_pairs_changed_by_the_house_rules(rows):
    from exscriptor import alignment as al
    old = {"s": ("Charitas est .\n\nSed alia.", "Love « is ».\n\nBut other.")}
    new = {"s": ("Caritas est.\n\nSed aliud.", "Love “is”.\n\nBut other.")}
    rep = {"sections": {"s": {"flags": [
        {"index": 1, "disposition": {"verdict": "aligned", "note": "one two three four five six"}},
        {"index": 2, "disposition": {"verdict": "aligned", "note": "six five four three two one"}}]}}}
    carried, unread = al.rekey(old, new, rep, rows)
    assert list(carried) == [al.pair_key("s", 1, "Caritas est.", "Love “is”.")]
    assert unread == ["s#2: changed beyond the house rules"]


def test_join_decisions_survive_a_house_pass_and_nothing_else(rows):
    """A scan-adjudicated join is about the seam, which a house pass never moves:
    rebind it when each page changed by the house pass alone (Billot 1907: nine
    decisions went stale after the map and stop spacing)."""
    import hashlib
    sha = lambda s: hashlib.sha256(s.encode()).hexdigest()
    old = {"pg-001": "Caeterum in coelo ait :", "pg-002": "Velut etiam charitas."}
    new = {k: house.fix_spacing(house.apply_spelling(v, rows)[0])[0] for k, v in old.items()}
    joins = {"pg-001->pg-002": {"join": "para", "left_sha256": sha(old["pg-001"]),
                                "right_sha256": sha(old["pg-002"]), "evidence": "indent on the scan"}}
    carried, problems = house.rekey_joins(joins, old, new, rows)
    assert problems == []
    assert carried["pg-001->pg-002"] == {**joins["pg-001->pg-002"], "left_sha256": sha(new["pg-001"]),
                                         "right_sha256": sha(new["pg-002"])}
    new["pg-002"] = "Velut etiam caritas, sed aliter."
    carried, problems = house.rekey_joins(joins, old, new, rows)
    assert carried == {} and problems == ["pg-001->pg-002: pg-002 changed beyond the house pass: re-adjudicate"]


# --- the shipped list and its pair rows -------------------------------------

def test_shipped_list_parses_and_guards_the_known_traps():
    path = house.default_map()
    rows = house.read_map(path)
    got = {w: (house.respell(w, rows) or (w,))[0] for w in
           ["faetus", "precis", "precise", "sepes", "sepe", "paenitet", "paenitus", "stomachus",
            "stomacus", "humidus", "coeternus", "Diffinitio", "inherentia", "allii"]}
    assert got == {"faetus": "fetus", "precis": "precis", "precise": "praecise", "sepes": "sepes",
                   "sepe": "saepe", "paenitet": "paenitet", "paenitus": "penitus", "stomachus": "stomachus",
                   "stomacus": "stomachus", "humidus": "humidus", "coeternus": "coeternus",
                   "Diffinitio": "Definitio", "inherentia": "inhaerentia",
                   "allii": "allii"}
    assert house.read_pairs(path) == []


def test_rows_of_2026_12_31_change_what_they_name_and_spare_what_they_must():
    path = house.default_map()
    rows = house.read_map(path)

    def edition(word):
        return (house.respell(word, rows) or (word,))[0]

    dated = [r for r in rows if "Renemann (2026-12-31)" in r.reason]
    assert len(dated) == 304
    # a longer or a keep row must not shadow a new one
    assert [r.form for r in dated if not r.keep and edition(r.form).lower() != r.edition.lower()] == []
    changed = {"quatuor": "quattuor", "vigintiquatuor": "vigintiquattuor", "Eamdem": "Eandem", "quemdam": "quendam",
               "sequutus": "secutus", "transsubstantiatio": "transubstantiatio", "exstitit": "extitit",
               "coherentia": "cohaerentia", "coherere": "cohaerere", "cohaeredes": "coheredes",
               "cohercetur": "coercetur",
               "autoritate": "auctoritate", "autoris": "auctoris", "carta": "charta", "adhesionis": "adhaesionis",
               "caussa": "causa", "Zaphyra": "Sapphira", "substrahere": "subtrahere"}
    assert {w: edition(w) for w in changed} == changed
    spared = ["coheres", "coheredes", "coheredum", "cohereditatis", "feniculum", "Caussinus", "Causse", "Autun",
              "chimerinus", "Adherbal", "convitio", "poenitentia", "quidquid", "imo", "nil", "giri",
              "autorité", "autorités", "autorite", "autorità", "autorita", "Autorität", "autorisé", "autoriser",
              "autorisierte", "scolastique", "Grecs", "Egypte", "Palestine", "Carta", "adhesion", "estime",
              "accademiche", "celestiniens", "estimait", "denunciación", "transsubstantiation", "denunciazione",
              "equivocada", "grecs", "celestial"]
    assert [w for w in spared if edition(w) != w] == []


QUOTED = [  # as the prints have them: Franzelin, Lennerz, Meyer
    "«Le principe d'autorité ou de foi étant la base de la certitude même, la raison de chacun ne peut exister»",
    "« che qualora il Papa ometta questa formola, è necessario che l'autore della teologia giudichi »",
    "„Das Moralprinzip der kirchlichen Autorität, die Literatur und der Begriff des Rechts“",
    "C'est se rejeter dans les inconvénients, les absurdités inhérentes à cette philosophie",
    "*Studi di Filos. Neo-scolastica*",
]


@pytest.mark.parametrize("quoted", QUOTED)
def test_no_latin_rule_touches_a_quotation_in_a_modern_language(quoted):
    from collections import Counter
    rows = house.read_map(house.default_map())
    text = f"Quatuor autores dicunt: {quoted}. Sed autor noster quatuor rationes affert."
    want = f"Quattuor auctores dicunt: {quoted}. Sed auctor noster quattuor rationes affert."
    assert house.apply_spelling(text, rows)[0] == want
    old = text.replace("Sed autor", "Sed ejus autor quòd")
    got = ex.expand_text(old, "pg-001", rules=[], decisions=[], lexicon=Counter(), spelling=rows).text
    assert got == want.replace("Sed auctor", "Sed eius auctor quod")


def test_latin_is_not_taken_for_a_modern_language():
    for latin in ["Quatuor sunt causae, et plus una die, dans operam per se, non est par ratio.",
                  "Del. *lib. 4. disq. mag.* quatuor; And. Hostiens. quatuor.",
                  "ut in 4. di. 1. q. 1. a. 2. ad 3. quatuor de re",
                  "D. Th. in 4. di. 1. q. 1. quaestiunculâ tertiâ"]:
        assert house.foreign_spans(latin) == [], latin


def test_period_spellings_are_classical_in_every_work():
    # decided 2026-12-19: these were per-work majority pairs; a print that writes only
    # tanquam (Thomas) or only loquut- (Alvarez) is classicized like any other
    rows, report = house.work_rows(house.default_map(), ["x"])
    text = ("Tanquam homo, tanquam deus, QUICUNQUE, ubicunque, quaecumque; nunquam, unquam, quanquam, "
            "utrunque; loquutio, loquutus est, enunciatio; nobiscumque, secumque.")
    assert house.apply_spelling(text, rows)[0] == (
        "Tamquam homo, tamquam deus, QUICUMQUE, ubicumque, quaecumque; numquam, umquam, quamquam, "
        "utrumque; locutio, locutus est, enuntiatio; nobiscumque, secumque.")
    assert report == []


def test_ending_row_needs_a_hyphen_on_both_sides(tmp_path):
    p = tmp_path / house.MAP_NAME
    p.write_text("form\tedition\treason\n-cunque\tcumque\tx\n", encoding="utf-8")
    with pytest.raises(ValueError, match="ending row"):
        house.read_map(p)


def test_pairs_follow_the_works_majority_and_never_impose_across_works(tmp_path):
    path = tmp_path / house.MAP_NAME
    path.write_text("form\tedition\treason\ntanquam$|tamquam$\tmajority\tx\n-cunque|-cumque\tmajority\tx\n"
                    "loquut|locut\tmajority\tx\n", encoding="utf-8")
    mastrius = ["Tamquam homo, tamquam deus, tanquam angelus; quicunque, quaecumque, ubicumque."]
    rows, report = house.work_rows(path, mastrius)
    out = house.apply_spelling(mastrius[0], rows)[0]
    assert out == "Tamquam homo, tamquam deus, tamquam angelus; quicumque, quaecumque, ubicumque."
    assert any(r.startswith("tamquam 2 / tanquam 1") for r in report)
    thomas = ["Tanquam homo, tanquam deus, QUICUNQUE."]
    rows, _ = house.work_rows(path, thomas)
    assert house.apply_spelling(thomas[0], rows)[0] == thomas[0]  # one spelling only: nothing to change
    # a prefix pair: L&S allows loquutus beside locutus, so a print's majority stands
    alvarez = ["loquutio, loquutus est, locutionem"]
    rows, _ = house.work_rows(path, alvarez)
    assert house.apply_spelling(alvarez[0], rows)[0] == "loquutio, loquutus est, loquutionem"
    tie = ["tanquam et tamquam"]
    assert house.apply_spelling(tie[0], house.work_rows(path, tie)[0])[0] == "tanquam et tanquam"


def test_pair_row_must_be_well_formed(tmp_path):
    p = tmp_path / house.MAP_NAME
    p.write_text("form\tedition\treason\ntanquam$|tamquam\tmajority\tx\n", encoding="utf-8")
    with pytest.raises(ValueError, match="pair row"):
        house.read_map(p)


def test_expand_run_decides_a_pair_over_the_whole_work(tmp_path):
    from typer.testing import CliRunner
    d = tmp_path / "diplomatic"
    d.mkdir()
    (d / "pg-001.md").write_text("quattuor primum, quattuor secundum.\n", encoding="utf-8")
    (d / "pg-002.md").write_text("quatuor tertium.\n", encoding="utf-8")
    pair = tmp_path / house.MAP_NAME
    pair.write_text("form\tedition\treason\nquatuor|quattuor\tmajority\tx\n", encoding="utf-8")
    res = CliRunner().invoke(ex.app, ["run", "--pages", str(d / "*.md"), "--out-dir", str(tmp_path / "edition"),
                                      "--record", str(tmp_path / "expansions.tsv"), "--keep-uv",
                                      "--spelling-map", str(pair)])
    assert res.exit_code == 0, res.output
    assert (tmp_path / "edition" / "pg-002.md").read_text() == "quattuor tertium.\n"
    assert "quattuor 2 / quatuor 1" in res.output


def test_preflight_flags_a_mixed_pair(tmp_path):
    wd = tmp_path / "works" / "w"
    (wd / "manifests").mkdir(parents=True)
    m = {"work": {"slug": "w", "original_language": "la", "sections": [{
        "section_key": "s1", "title": "Prooemium",
        "texts": [{"language": "la", "role": "source", "content": "Quattuor homines, quattuor dei, quatuor angeli."}]}]}}
    mp = wd / "manifests" / "m.json"
    mp.write_text(json.dumps(m), encoding="utf-8")
    rep = pf.run(mp, work_dir=wd)
    assert any("quatuor->quattuor" in f for f in rep["gates"]["spelling"]["findings"])


def test_citation_numerals_are_capitals_outside_editors_notes():
    # house style rule 1; batch 1017 staged « Qu. xxvii » and was superseded for it
    text = "supra^[Qu. xxvii, art. 4; qu. XLI.] lib. ii, cap. v; art. vix ^[Editor's note: the print reads qu. xx.] Q. 25"
    out, changed = house.citation_capitals(text)
    assert out == "supra^[Qu. XXVII, art. 4; qu. XLI.] lib. II, cap. V; art. vix ^[Editor's note: the print reads qu. xx.] Q. 25"
    assert changed == [("xxvii", "XXVII"), ("ii", "II"), ("v", "V")]


def test_citations_command_rewrites_a_translation(tmp_path):
    from typer.testing import CliRunner
    f = tmp_path / "q1.md"
    f.write_text("As he says^[Leonine edition: Qu. ix, art. 6.].", encoding="utf-8")
    r = CliRunner().invoke(house.app, ["citations", str(f)])
    assert r.exit_code == 0 and "1 citation numerals" in r.output
    assert f.read_text(encoding="utf-8") == "As he says^[Leonine edition: Qu. IX, art. 6.]."


def test_coelectus_and_coele_syria_are_not_caelum():
    rows = house.read_map(house.default_map())
    text = "ecclesia coelecta, in discordia coelectum; invasit Coelen Syriam, Coeles Syriae; coelum, Coelestis"
    assert house.apply_spelling(text, rows)[0] == (
        "ecclesia coelecta, in discordia coelectum; invasit Coelen Syriam, Coeles Syriae; caelum, Caelestis")

