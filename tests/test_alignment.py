import json

from typer.testing import CliRunner

from exscriptor import alignment as al
from exscriptor import house

LA = "\n\n".join(f"Latina sententia numero {i} satis longa." for i in range(1, 41))
EN = "\n\n".join(f"English sentence number {i}, long enough." for i in range(1, 41))


def manifest(la=LA, en=EN):
    return {"works": [{"sections": [{"section_key": "q1", "texts": [
        {"language": "la", "content": la}, {"language": "en", "content": en}]}]}]}


def test_screen_flags_final_sample_and_ratio():
    en = EN.replace("English sentence number 7, long enough.", "Short.")
    rep = al.screen(al.pairs_by_section(manifest(en=en), "la", "en"), seed=1)
    flags = {f["index"]: f["kinds"] for f in rep["q1"]["flags"]}
    assert "ratio" in flags[7] and flags[40] == ["final"]
    assert any("sample" in k for k in flags.values())


def test_count_mismatch_is_an_error():
    rep = al.screen(al.pairs_by_section(manifest(en=EN + "\n\nExtra."), "la", "en"))
    assert "mismatch" in rep["q1"]["error"]


def test_check_needs_dispositions_and_unchanged_text():
    pairs = al.pairs_by_section(manifest(), "la", "en")
    rep = {"sections": al.screen(pairs, seed=3)}
    assert al.check(pairs, rep)
    for f in rep["sections"]["q1"]["flags"]:
        f["disposition"] = {"verdict": "aligned", "note": f"block {f['index']}: same argument and the same closing boundary"}
    assert al.check(pairs, rep) == []
    changed = al.pairs_by_section(manifest(en=EN.replace("number 3", "no. 3")), "la", "en")
    assert "changed" in al.check(changed, rep)[0]


def test_check_without_source_names_the_flag():
    # A translate-only batch carries no source; preflight checks it against the
    # live snapshot only when given one, and must say so.
    pairs = al.pairs_by_section(manifest(), "la", "en")
    rep = {"sections": al.screen(pairs, seed=3)}
    problems = al.check({"q1": (None, EN)}, rep)
    assert len(problems) == 1 and "--source" in problems[0]


def test_rescreen_keeps_dispositions_of_unchanged_sections():
    pairs = al.pairs_by_section(manifest(), "la", "en")
    first = al.screen(pairs, seed=3)
    for f in first["q1"]["flags"]:
        f["disposition"] = {"verdict": "aligned", "note": "ok"}
    again = al.screen(pairs, seed=3, previous=first)
    assert all(f["disposition"] for f in again["q1"]["flags"])


def test_translate_only_source_from_live_snapshot(tmp_path):
    # The shapes append_texts and exscriptor.snapshot really write: the batch keys a
    # live section by its id, the outline gives the id and slug, never a section_key.
    m = {"works": [{"sections": [{"section_key": "section-7", "slug": "q1",
                                  "texts": [{"language": "en", "content": EN}]}]}]}
    live = {"id": 3, "slug": "w", "sections": [{"id": 7, "parent_id": None, "slug": "q1", "section_type": "quaestio",
                                               "texts": {"la": {"content": LA}}, "children": []}]}
    (tmp_path / "m.json").write_text(json.dumps(m))
    (tmp_path / "live.json").write_text(json.dumps(live))
    rep = tmp_path / "align.json"
    r = CliRunner().invoke(al.app, ["screen", str(tmp_path / "m.json"), "--report", str(rep),
                                    "--source", str(tmp_path / "live.json")])
    assert r.exit_code == 0, r.output
    r = CliRunner().invoke(al.app, ["check", str(tmp_path / "m.json"), "--report", str(rep),
                                    "--source", str(tmp_path / "live.json")])
    assert r.exit_code == 1 and "no disposition" in r.output


def test_a_gloss_trim_of_the_live_translation_needs_no_new_reading():
    # Removing needless glosses (exscriptor.gloss.trim) leaves the live pairing as it was;
    # any other change to the live English is read again. A note holding an italic word
    # (« says^[*Ibid.*] ») is never a gloss.
    live_en = EN.replace("number 2,", "number 2 [*numerus*], a teacher [*doctor*], as he says^[*Ibid.*],")
    live = {"id": 3, "slug": "w", "sections": [{"id": 7, "parent_id": None, "slug": "q1", "section_type": "quaestio",
                                               "texts": {"la": {"content": LA}, "en": {"content": live_en}},
                                               "children": []}]}

    def edit(content):
        return {"works": [{"slug": "w", "import_mode": "edit", "operations": [
            {"op": "put_text", "section_id": 7, "language": "en", "content": content, "expected_text_id": 1}]}]}

    trimmed = live_en.replace(" [*doctor*]", "")
    assert al.pairs_by_section(edit(trimmed), "la", "en", [live]) == {}
    assert al.pairs_by_section(edit(trimmed.replace("^[*Ibid.*]", "^[Ibid.]")), "la", "en", [live])
    assert al.pairs_by_section(edit(trimmed.replace("number 3", "no. 3")), "la", "en", [live])


def test_a_pair_that_is_only_linked_keeps_the_live_reading():
    # A link batch gives citations their targets and changes no word: the pair is the published one.
    live = {"id": 3, "slug": "w", "sections": [{"id": 7, "parent_id": None, "slug": "q1", "section_type": "quaestio",
                                               "texts": {"la": {"content": LA + " Rom. 5, 12."},
                                                         "en": {"content": EN + " Rom. 5:12."}}, "children": []}]}

    def edit(la, en):
        return {"works": [{"slug": "w", "import_mode": "edit", "operations": [
            {"op": "put_text", "section_id": 7, "language": lang, "content": content, "expected_text_id": i}
            for i, (lang, content) in enumerate((("la", la), ("en", en)), 1)]}]}

    la = LA + " [[Rom. 5, 12|epistula-ad-romanos:5:12]]."
    en = EN + " [[Rom. 5:12|epistula-ad-romanos:5:12]]."
    assert al.pairs_by_section(edit(la, en), "la", "en", [live]) == {}
    assert al.pairs_by_section(edit(la, en.replace("number 3", "no. 3")), "la", "en", [live])  # a word of the English
    assert al.pairs_by_section(edit(la.replace("Rom. 5, 12", "Rom. 5, 13"), en), "la", "en", [live])  # of the Latin
    assert al.pairs_by_section(edit(la, en), "la", "en")  # without the live text there is nothing to compare


def test_a_house_pass_over_both_texts_keeps_the_live_reading():
    # the house wave of 2026-12-21: numerals, i for j, the spelling map, English quotation marks; no word changed
    was_la, was_en = LA + " Tanquam ejus vita, lib. ii « sic ».", EN + " As his life, bk. ii « thus »."
    live = {"id": 3, "slug": "w", "sections": [{"id": 7, "parent_id": None, "section_type": "quaestio", "children": [],
            "texts": [{"id": 1, "language": "la", "role": "transcription", "content": was_la},
                      {"id": 2, "language": "en", "role": "translation", "content": was_en}]}]}

    def edit(la, en):
        return {"works": [{"import_mode": "edit", "slug": "w", "operations": [
            {"op": "put_text", "section_id": 7, "language": "la", "expected_text_id": 1, "content": la},
            {"op": "put_text", "section_id": 7, "language": "en", "expected_text_id": 2, "content": en}]}]}

    la, en = LA + " Tamquam eius vita, lib. II « sic ».", EN + " As his life, bk. II “thus”."
    assert al.pairs_by_section(edit(la, en), "la", "en", [live]) == {}
    assert al.pairs_by_section(edit(la.replace("lib. II", "lib. III"), en), "la", "en", [live])  # a numeral
    assert al.pairs_by_section(edit(la.replace("vita", "via"), en), "la", "en", [live])  # a word of the Latin
    assert al.pairs_by_section(edit(la, en.replace("life", "way")), "la", "en", [live])  # of the English


def test_a_wave_of_several_works_finds_each_works_live_text():
    # One batch links two live works: its keys carry the work's slug, a snapshot's do not.
    def live(slug, section):
        return {"id": section, "slug": slug, "sections": [{
            "id": section, "parent_id": None, "slug": "q1", "section_type": "quaestio", "children": [],
            "texts": {"la": {"content": LA + " Rom. 5, 12."}, "en": {"content": EN + " Rom. 5:12."}}}]}

    def work(slug, section, en):
        return {"slug": slug, "import_mode": "edit", "operations": [
            {"op": "put_text", "section_id": section, "language": "en", "content": en, "expected_text_id": section}]}

    linked = EN + " [[Rom. 5:12|epistula-ad-romanos:5:12]]."
    from exscriptor import ledger
    wave = {"works": [work("a", 7, linked), work("b", 8, linked)]}
    snapshots = ledger.for_batch(wave, [live("a", 7), live("b", 8)])
    assert al.pairs_by_section(wave, "la", "en", snapshots) == {}
    assert al.pairs_by_section(wave, "la", "en", ledger.for_batch(wave, [live("b", 8)])) == {
        "a/section-7": (None, linked)}  # one snapshot of the two: its work is still found, the other is not
    changed = al.pairs_by_section({"works": [work("a", 7, linked), work("b", 8, linked.replace("number 3", "no. 3"))]},
                                  "la", "en", snapshots)
    assert list(changed) == ["b/section-8"] and changed["b/section-8"][0] == LA + " Rom. 5, 12."  # the live Latin is found
    one = {"works": [work("a", 7, linked)]}
    assert ledger.for_batch(one, [live("a", 7)]) == [live("a", 7)]  # one work: bare keys, as before


def test_two_works_sharing_section_keys_are_paired_within_their_work():
    from exscriptor.alignment import pairs_by_section
    manifest = {"works": [
        {"slug": "summa", "sections": [
            {"section_key": "q50-a1", "texts": [{"language": "la", "content": "A.\n\nB.\n\nC."}]}]},
        {"slug": "caiet", "sections": [
            {"section_key": "q50-a1", "texts": [
                {"language": "la", "content": "Titulus."},
                {"language": "en", "content": "The title."}]}]}]}
    pairs = pairs_by_section(manifest, "la", "en")
    assert pairs == {"caiet/q50-a1": ("Titulus.", "The title.")}


def test_a_reconcile_aligns_only_the_sections_it_changes():
    import hashlib
    def text(lang, content, changed=False):
        live = content if not changed else content + " (old)"
        return {"language": lang, "content": content, "role": "translation",
                "expected_current_content_sha256": hashlib.sha256(live.encode()).hexdigest()}
    m = {"works": [{"slug": "w", "import_mode": "reconcile_existing", "sections": [
        {"section_key": "s1", "texts": [text("la", "Textus."), text("en", "Text.")]},
        {"section_key": "s2", "texts": [text("la", "Alius."), text("en", "Other.", changed=True)]},
    ]}]}
    assert set(al.pairs_by_section(m, "la", "en")) == {"s2"}
    for s in m["works"][0]["sections"]:
        s["texts"][1]["expected_current_content_sha256"] = hashlib.sha256(
            s["texts"][1]["content"].encode()).hexdigest()
    assert al.pairs_by_section(m, "la", "en") == {}


def test_dispose_refuses_boilerplate_and_merges_specific_notes(tmp_path):
    m = {"works": [{"slug": "w", "sections": [
        {"section_key": f"s{i}", "texts": [{"language": "la", "content": f"Primum {i}.\n\nSecundum {i}."},
                                          {"language": "en", "content": f"First {i}.\n\nSecond {i}."}]}
        for i in (1, 2)]}]}
    mp, rp = tmp_path / "m.json", tmp_path / "r.json"
    mp.write_text(json.dumps(m))
    runner = CliRunner()
    assert runner.invoke(al.app, ["screen", str(mp), "--report", str(rp)]).exit_code == 0
    shown = runner.invoke(al.app, ["show", str(mp), "--report", str(rp)]).output
    keys = [line.split()[1] for line in shown.splitlines() if line.startswith("=== ")]
    assert keys and all("@" in k for k in keys)
    dp = tmp_path / "d.json"
    dp.write_text(json.dumps({k: {"verdict": "aligned", "note": "content matches the source well"}
                              for k in keys}))
    r = runner.invoke(al.app, ["dispose", str(mp), "--report", str(rp), "--dispositions", str(dp)])
    assert r.exit_code == 1 and "same note" in r.output
    dp.write_text(json.dumps({k: {"verdict": "aligned", "note": "ok"} for k in keys[:1]}))
    assert "too short" in runner.invoke(
        al.app, ["dispose", str(mp), "--report", str(rp), "--dispositions", str(dp)]).output
    dp.write_text(json.dumps({k: {"verdict": "misaligned", "note": "x " * 8} for k in keys[:1]}))
    assert "re-screened" in runner.invoke(
        al.app, ["dispose", str(mp), "--report", str(rp), "--dispositions", str(dp)]).output
    dp.write_text(json.dumps({k: {"verdict": "aligned", "note": f"pair {k}: first and second ordinal both rendered"}
                              for k in keys}))
    r = runner.invoke(al.app, ["dispose", str(mp), "--report", str(rp), "--dispositions", str(dp)])
    assert r.exit_code == 0, r.output
    assert runner.invoke(al.app, ["check", str(mp), "--report", str(rp)]).exit_code == 0
    stale = {k.split("@")[0] + "@0000000000": {"verdict": "aligned", "note": "a reading of a text since edited"}
             for k in keys[:1]}
    dp.write_text(json.dumps(stale))
    assert "read again" in runner.invoke(
        al.app, ["dispose", str(mp), "--report", str(rp), "--dispositions", str(dp)]).output


def test_show_section_filters_to_one_key(tmp_path):
    """A whole book's `show` overflows a reader's buffer; --section must give
    exactly that section's pairs, and name a key the report does not hold."""
    two = {"works": [{"sections": [
        {"section_key": k, "texts": [{"language": "la", "content": LA},
                                     {"language": "en", "content": EN}]}
        for k in ("q1", "q2")]}]}
    mp, rp = tmp_path / "m.json", tmp_path / "r.json"
    mp.write_text(json.dumps(two))
    pairs = al.pairs_by_section(two, "la", "en")
    rp.write_text(json.dumps({"source_language": "la", "target": "en",
                              "sections": al.screen(pairs, seed=1)}))
    runner = CliRunner()
    both = runner.invoke(al.app, ["show", str(mp), "--report", str(rp)])
    assert "q1#" in both.output and "q2#" in both.output
    one = runner.invoke(al.app, ["show", str(mp), "--report", str(rp), "--section", "q2"])
    assert one.exit_code == 0
    assert "q2#" in one.output and "q1#" not in one.output
    again = runner.invoke(al.app, ["show", str(mp), "--report", str(rp), "--section", "q1", "--section", "q2"])
    assert "q1#" in again.output and "q2#" in again.output
    absent = runner.invoke(al.app, ["show", str(mp), "--report", str(rp), "--section", "q2", "--section", "q9"])
    assert absent.exit_code == 1
    assert "no such section in the report: q9" in absent.output and "q2#" not in absent.output


def test_show_names_a_requested_section_that_cannot_be_read(tmp_path):
    """A section whose counts differ has no pairs to print; asked for by name,
    it must say so rather than print nothing."""
    m = manifest(en=EN + "\n\nExtra.")
    mp, rp = tmp_path / "m.json", tmp_path / "r.json"
    mp.write_text(json.dumps(m))
    rp.write_text(json.dumps({"source_language": "la", "target": "en",
                              "sections": al.screen(al.pairs_by_section(m, "la", "en"))}))
    out = CliRunner().invoke(al.app, ["show", str(mp), "--report", str(rp), "--section", "q1"]).output
    assert "ERROR q1:" in out and "mismatch" in out


def test_show_names_a_requested_section_without_its_source(tmp_path):
    """A translate-only report shown without --source has nothing to pair."""
    full = manifest()
    report = {"source_language": "la", "target": "en",
              "sections": al.screen(al.pairs_by_section(full, "la", "en"), seed=1)}
    en_only = {"works": [{"sections": [{"section_key": "q1", "texts": [{"language": "en", "content": EN}]}]}]}
    mp, rp = tmp_path / "m.json", tmp_path / "r.json"
    mp.write_text(json.dumps(en_only))
    rp.write_text(json.dumps(report))
    out = CliRunner().invoke(al.app, ["show", str(mp), "--report", str(rp), "--section", "q1"]).output
    assert "ERROR q1: no source text" in out


def test_blocks_keep_a_multi_paragraph_note_in_its_block():
    # The reader moves each inline note out before numbering paragraphs, so a
    # blank line inside ^[…] never starts a row; splitting there mis-pairs
    # every later block (Franzelin, Merkelbach, Cursus: #393).
    text = "Haec^[Lu praemittit.\n\nQuare praecipuum…] conclusio est.\n\nSecundus locus."
    assert al.blocks(text) == [
        "Haec^[Lu praemittit.\n\nQuare praecipuum…] conclusio est.", "Secundus locus."]
    # An unclosed opener is literal text in the reader, so it does not hold
    # the blank line either; nor does an escaped bracket close a note.
    assert al.blocks("A ^[x\n\nB") == ["A ^[x", "B"]
    assert al.blocks("A^[x \\] y\n\nz] B\n\nC") == ["A^[x \\] y\n\nz] B", "C"]


def test_citation_gaps_compare_cited_numerals_as_numbers():
    # Roman and Arabic agree; a note's serial and the pronoun I are not citations.
    assert al.citation_gaps("ut ait Ioan. XV, 26.^[285. Gal. 4, 6.]",
                            "as John 15:26 says.^[12. Gal. 4, 6.] I answer.") == ([], [])
    assert al.citation_gaps("Tridentinum, Sess. 14. cap. 3.", "Trent, sess. XI, ch. 3.") == ([14], [11])
    assert al.citation_gaps("lib. 3. c. 38, et l. IV. fol. 247. sqq.", "book 3, ch. 38, book 4, fol. 247ff.") == ([], [])
    # a dropped note loses its citations
    assert al.citation_gaps("Verbum.^[Ioan. 16, 13.]^[Gal. 4, 6.]", "Word.^[Gal. 4, 6.]") == ([13, 16], [])



def test_a_plural_abbreviation_is_not_a_numeral():
    # « ll. cc. » (locis citatis) and « pp. » are plurals; minuscule numerals carry an i, v or x
    assert al.citation_gaps("SS. Patrum ll. cc. et S. Th. 1. q. 23. a. 4. et aliis ll. cc.",
                            "the Fathers in the cited works, and St Thomas, 1. q. 23. a. 4. and elsewhere") == ([], [])
    assert al.citation_gaps("Ita Petav. l. I. c. 5. n. 5. sqq.", "So Petavius, book I, ch. 5, n. 5ff.") == ([], [])
    assert al.citation_gaps("q. cxl, a. ii", "q. 140, a. 2") == ([], [])
    # an English « e. g. if » or « i. e. is » cites nothing
    assert al.citation_gaps("Οἷον εἰ τὸ Α", "e. g. if A is, i. e. is not") == ([], [])
    assert al.citation_gaps("c. v, n. x", "ch. 5, n. 10") == ([], [])

def test_screen_flags_a_pair_whose_citation_changed():
    la = LA.replace("numero 9 satis longa.", "numero nono, Matth. 25. satis longa.")
    en = EN.replace("number 9, long enough.", "number nine, Matt. 24, long enough.")
    rep = al.screen(al.pairs_by_section(manifest(la=la, en=en), "la", "en"), seed=1)
    flag = next(f for f in rep["q1"]["flags"] if f["index"] == 9)
    assert "citation" in flag["kinds"] and flag["lost"] == [25] and flag["added"] == [24]


def test_link_markup_is_not_a_text_change():
    # scripture links add `[[display|target]]` and nothing else: the pair is
    # the same reading, so its hashes and its dispositions must survive
    la = "Prima sententia satis longa est.\n\nSecunda sententia satis longa est."
    la_linked = ("Prima sententia satis longa est.\n\n"
                 "Secunda sententia, ut dicitur [[Rom. 5, 12|epistula-ad-romanos:5:12]], longa est.")
    en = "The first sentence is long enough.\n\nThe second sentence is long enough."
    assert al.sha(la_linked) != al.sha(la)  # words differ here, so of course
    plain_la = ("Prima sententia satis longa est.\n\n"
                "Secunda sententia, ut dicitur Rom. 5, 12, longa est.")
    assert al.sha(la_linked) == al.sha(plain_la)
    assert al.pair_hash(la_linked, en) == al.pair_hash(plain_la, en)
    # a printed bracket around a citation stays in the display
    assert al.link_display("[[[Rom. 4]|epistula-ad-romanos:caput.4]]") == "[Rom. 4]"
    # a note that opens on a printed bracket is no link, and the link after it still is (Suárez, DM III)
    note = "entis]^[[haec autem... entis], 1605 *add*.] et D. Thom., "
    assert al.link_display(note + "[[I, q. 11, a. 2|summa-theologiae:pars.I/quaestio.11/articulus.2]] ad 4") == note + "I, q. 11, a. 2 ad 4"


def test_a_link_only_edit_keeps_the_reading_of_a_pair():
    import copy
    la = ("Prima sententia satis longa est.\n\n"
          "Secunda sententia, ut dicitur Rom. 5, 12, satis longa est.")
    linked_la = ("Prima sententia satis longa est.\n\n"
                 "Secunda sententia, ut dicitur [[Rom. 5, 12|epistula-ad-romanos:5:12]], "
                 "satis longa est.")
    en = "The first sentence is long enough.\n\nThe second sentence is long enough."
    pairs = al.pairs_by_section(manifest(la=la, en=en), "la", "en")
    first = al.screen(pairs, seed=3)
    for f in first["q1"]["flags"]:
        f["disposition"] = {"verdict": "aligned",
                            "note": f"block {f['index']}: same argument and the same boundary"}
    again = al.screen(al.pairs_by_section(manifest(la=linked_la, en=en), "la", "en"),
                      seed=3, previous=copy.deepcopy(first))
    assert all(f["disposition"] for f in again["q1"]["flags"])
    # and the gate accepts the linked text against the unlinked report
    pairs_linked = al.pairs_by_section(manifest(la=linked_la, en=en), "la", "en")
    assert al.check(pairs_linked, {"sections": first}) == []


def test_a_bracketed_citation_link_is_still_one_citation():
    # a printed bracket joins the link: [[[Rom. 4]|…]] — the numeral inside
    # belongs to the citation, not to the link's target
    assert al._plain("[[[Rom. 4]|epistula-ad-romanos:caput.4]]") == "[Rom. 4]"
    assert al.cited("[[[Rom. 4]|epistula-ad-romanos:caput.4]]") == al.cited("[Rom. 4]")
    assert al.cited("[[Rom. 5, 12|epistula-ad-romanos:5:12]]") == al.cited("Rom. 5, 12")


def test_a_note_opening_on_a_printed_bracket_is_text_before_and_after_a_link_goes_into_it():
    """« ^[[Note by Scotus, n.17] This avails... category.]] »: no link, though it runs from « [[ » to « ]] ».
    Read as one, its brackets left the display, and came back once a citation inside it was linked."""
    note = "^[[*Note* *by* *Scotus*, cf. *Ord*. II d.1, n.17] This avails, as in Rom. 5, where it is said.]]"
    linked = note.replace("Rom. 5", "[[Rom. 5|epistula-ad-romanos:caput.5]]")
    assert al.link_display(note) == note == al.link_display(linked)


def test_a_footnote_definition_and_its_indented_paragraphs_are_no_block():
    text = "First.\n\n  Second, indented.\n\n[^1]:\tPrevented.\n\n    More of note 1.\n\n[^2]: Rom. viii. 26."
    assert al.blocks(text) == ["First.", "Second, indented."]


def test_a_pair_whose_notes_alone_change_alike_keeps_the_live_reading():
    # An apparatus the translation carries untranslated (the Leonine Contra Gentiles: each « *N » of the page)
    # restored to the note its page prints: the words outside the notes are the live ones, and the notes are
    # the source's word for word, so the pair is the published one. The anchor's spacing is the note's own.
    live = {"id": 3, "slug": "w", "sections": [{"id": 7, "parent_id": None, "slug": "q1", "section_type": "quaestio",
                                               "texts": {"la": {"content": LA + " ut probatum est ^[Cap. CXI.]."},
                                                         "en": {"content": EN + " as was proved ^[Cap. CXI.]."}},
                                               "children": []}]}

    def edit(la, en):
        return {"works": [{"slug": "w", "import_mode": "edit", "operations": [
            {"op": "put_text", "section_id": 7, "language": lang, "content": content, "expected_text_id": i}
            for i, (lang, content) in enumerate((("la", la), ("en", en)), 1)]}]}

    la = LA + " ut probatum est^[Cap. IX, « Ineffabilis Deus ».]."
    en = EN + " as was proved^[Cap. IX, “Ineffabilis Deus”.]."
    assert al.pairs_by_section(edit(la, en), "la", "en", [live]) == {}
    assert al.pairs_by_section(edit(la, en.replace("Cap. IX", "Chapter IX")), "la", "en", [live])  # notes apart
    assert al.pairs_by_section(edit(la, en.replace("number 3", "no. 3")), "la", "en", [live])  # a word of the English
    assert al.pairs_by_section(edit(la, en.replace("number 3, ", "number 3,\n\n")), "la", "en", [live])  # a block
    assert al.pairs_by_section(edit(la, en), "la", "en")  # without the live text there is nothing to compare


def test_rescreen_keeps_the_reports_source_language_and_never_drops_readings(tmp_path):
    """A Greek report re-screened without --source-language once became a report of errors
    (« no source text »), its 46 readings gone (Plato's Phaedrus, 2026-12-18)."""
    m = {"works": [{"slug": "w", "sections": [
        {"section_key": "s1", "texts": [{"language": "grc", "content": "Πρῶτον.\n\nΔεύτερον."},
                                        {"language": "en", "content": "First.\n\nSecond."}]}]}]}
    mp, rp = tmp_path / "m.json", tmp_path / "r.json"
    mp.write_text(json.dumps(m))
    runner = CliRunner()
    assert runner.invoke(al.app, ["screen", str(mp), "--report", str(rp), "--source-language", "grc"]).exit_code == 0
    keys = [l.split()[1] for l in runner.invoke(al.app, ["show", str(mp), "--report", str(rp)]).output.splitlines()
            if l.startswith("=== ")]
    dp = tmp_path / "d.json"
    dp.write_text(json.dumps({k: {"verdict": "aligned", "note": f"pair {k}: the ordinal rendered in both"}
                              for k in keys}))
    assert runner.invoke(al.app, ["dispose", str(mp), "--report", str(rp), "--dispositions", str(dp)]).exit_code == 0
    read = rp.read_text()
    r = runner.invoke(al.app, ["screen", str(mp), "--report", str(rp)])  # no --source-language: the report's
    assert r.exit_code == 0, r.output
    assert runner.invoke(al.app, ["check", str(mp), "--report", str(rp)]).exit_code == 0
    r = runner.invoke(al.app, ["screen", str(mp), "--report", str(rp), "--source-language", "la"])
    assert r.exit_code == 1 and "not written" in r.output
    assert rp.read_text() == read


def test_rekey_carries_a_pair_whose_text_changed_only_in_its_spacing():
    """Mechanica 2026-12-19: First1K's Greek ran stops into the next word ("μέγας,ἡ"); restoring
    the space after the readers had read the pairs sent 15 of 36 back to be read again."""
    from exscriptor import alignment as al
    old = {"s": ("Ὁ μέγας,ἡ δὲ μικρά.\n\nἌλλο ὥσ περ.", "The great, the small.\n\nOther.")}
    new = {"s": ("Ὁ μέγας, ἡ δὲ μικρά.\n\nἌλλο ὥσπερ τι.", "The great, the small.\n\nOther.")}
    rep = {"sections": {"s": {"flags": [
        {"index": 1, "disposition": {"verdict": "aligned", "note": "one two three four five six"}},
        {"index": 2, "disposition": {"verdict": "aligned", "note": "six five four three two one"}}]}}}
    carried, unread = al.rekey(old, new, rep, [])
    assert list(carried) == [al.pair_key("s", 1, "Ὁ μέγας, ἡ δὲ μικρά.", "The great, the small.")]
    assert unread == ["s#2: changed beyond the house rules"]


def test_rekey_keys_a_milestoned_text_as_show_does(tmp_path):
    """Mechanica 2026-12-19: the text carries Bekker milestones; `rekey` hashed them while `show`
    strips them, so every carried key was refused as stale."""
    def doc(grc):
        return {"works": [{"slug": "w", "sections": [{"section_key": "s", "texts": [
            {"language": "grc", "content": grc}, {"language": "en", "content": "{{847a1}}The great, the small."}]}]}]}
    old, new, rp, out = (tmp_path / n for n in ("old.json", "new.json", "r.json", "c.json"))
    old.write_text(json.dumps(doc("{{847a1}}Ὁ μέγας,ἡ δὲ μικρά.")))
    new.write_text(json.dumps(doc("{{847a1}}Ὁ μέγας, ἡ δὲ μικρά.")))
    runner = CliRunner()
    assert runner.invoke(al.app, ["screen", str(old), "--report", str(rp), "--source-language", "grc"]).exit_code == 0
    key = runner.invoke(al.app, ["show", str(old), "--report", str(rp)]).output.split()[1]
    (tmp_path / "d.json").write_text(json.dumps({key: {"verdict": "aligned", "note": "the great and the small, one sentence"}}))
    assert runner.invoke(al.app, ["dispose", str(old), "--report", str(rp), "--dispositions",
                                  str(tmp_path / "d.json")]).exit_code == 0
    assert runner.invoke(al.app, ["rekey", str(old), str(new), "--report", str(rp), "--out", str(out)]).exit_code == 0
    rp2 = tmp_path / "r2.json"
    runner.invoke(al.app, ["screen", str(new), "--report", str(rp2), "--source-language", "grc"])
    shown = runner.invoke(al.app, ["show", str(new), "--report", str(rp2)]).output.split()[1]
    assert list(json.loads(out.read_text())) == [shown]


def _disposed(la, en, verdict="aligned", rows=()):
    pairs = {"q1": (la, en)}
    rep = al.screen(pairs, seed=1, rows=rows)
    for f in rep["q1"]["flags"]:
        f["disposition"] = {"verdict": verdict, "note": f"read pair {f['index']} against the printed source"}
    return rep


def test_a_reading_survives_a_house_pass_that_changes_no_word():
    """Commas only (177 punctuation rows dropped 62 readings), capitals, markup, curly
    quotes, stop spacing, note periods, and a new spelling-map row: nothing to read again."""
    rows = house.read_map(house.default_map())
    la = 'Respondeo quod coelum est corpus^[1. De caelo, c. 3] ut ait "Philosophus" : q. 16.'
    en = 'I answer that the heavens are a body^[1. On the Heavens, ch. 3] as "the Philosopher" says: q. 16.'
    old = _disposed(la, en)
    new = ("Respondeo, quod *caelum* est corpus^[1. De caelo, c. 3.] ut ait «philosophus»: q. 16.",
           "I answer, that the Heavens are a body^[1. On the Heavens, ch. 3.] as “the Philosopher” says: q. 16.")
    got = al.screen({"q1": new}, seed=1, previous=old, rows=rows)["q1"]["flags"]
    assert got and all(f["disposition"] for f in got)


def test_a_changed_word_numeral_or_negation_is_read_again():
    la, en = "Et sic non est verum, q. 16.", "And so it is not true, q. 16."
    old = _disposed(la, en)
    for new in (("Et sic est verum, q. 16.", en), (la, "And so it is true, q. 16."),
                (la, "And so it is not true, q. 17."), ("Et sic non est verum, q. 17.", en)):
        assert not any(f["disposition"] for f in al.screen({"q1": new}, seed=1, previous=old)["q1"]["flags"])


def test_a_mismatch_fails_check_and_is_not_carried_over_a_repair():
    pairs = {"q1": ("Primum verbum.", "Second word.")}
    old = _disposed(*pairs["q1"], verdict="mismatch")
    assert any("q1 block 1: judged mismatch" in p for p in al.check(pairs, {"sections": old}))
    new = al.screen({"q1": ("Primum, verbum.", "Second word.")}, seed=1, previous=old)["q1"]["flags"]
    assert not new[0]["disposition"]


def test_a_recut_source_is_paired_with_the_unchanged_live_translation():
    """Eudemian Ethics v2: the Greek re-cut to the English's breaks changed every pairing
    in 27 sections and none was sampled."""
    def doc(**texts):
        return {"works": [{"slug": "w", "sections": [{"section_key": "s1", "texts": [
            {"language": l, "content": c} for l, c in texts.items()]}]}]}
    a, b, c = "α β γ δ ε ζ η θ.", "ι κ λ μ ν ξ ο π.", "ρ σ τ υ φ χ ψ ω."
    live = doc(grc=f"{a}\n\n{b} {c}", en="One.\n\nTwo.")
    recut = doc(grc=f"{a} {b}\n\n{c}")
    assert al.pairs_by_section(recut, "grc", "en", [live]) == {"s1": (f"{a} {b}\n\n{c}", "One.\n\nTwo.")}
    spelled = doc(grc=f"{a}\n\n{b} {c}ς")
    assert al.pairs_by_section(spelled, "grc", "en", [live]) == {}


def test_show_and_dispose_say_to_pass_the_live_snapshot(tmp_path):
    full = manifest()
    report = {"source_language": "la", "target": "en",
              "sections": al.screen(al.pairs_by_section(full, "la", "en"), seed=1)}
    en_only = {"works": [{"sections": [{"section_key": "q1", "texts": [{"language": "en", "content": EN}]}]}]}
    mp, rp, dp = tmp_path / "m.json", tmp_path / "r.json", tmp_path / "d.json"
    mp.write_text(json.dumps(en_only))
    rp.write_text(json.dumps(report))
    dp.write_text("{}")
    for args in (["show", str(mp), "--report", str(rp)],
                 ["dispose", str(mp), "--report", str(rp), "--dispositions", str(dp)]):
        r = CliRunner().invoke(al.app, args)
        assert r.exit_code == 1 and "--source" in r.output


def test_a_half_translated_long_block_is_flagged_against_the_batchs_own_ratio():
    """Brizeno: a long block with half its English gone was still above 0.5."""
    la = ["Respondeo dicendum quod " + "hoc verbum dicitur " * 10] * 30
    en = ["I answer that it must be said " + "this word is said " * 11] * 30
    en[10] = en[10][:len(la[10]) * 6 // 10]
    flags = al.screen({"q1": ("\n\n".join(la), "\n\n".join(en))}, seed=1)["q1"]["flags"]
    assert [f["index"] for f in flags if "ratio" in f["kinds"]] == [11]


def test_a_numeral_exchanged_for_another_is_a_gap_wherever_it_stands():
    """Palmieri, De gratia (batch 1570): some thirty wrong numbers in a published English, most not after an abbreviation."""
    for la, en, gap in (
        ("Et canone 11. haec habet", "And canon 2 has this", ([], [])),  # two is too small to tell from a list
        ("damnavit anno CCCCXVII haeresim civilis", "in the year 407 condemned the civil heresy", ([417], [407])),
        ("(cf. propp. Quesnelli 44–58.)", "(cf. propp. Quesnelli 41–58.)", ([44], [41])),
        ("XXXVI, 24. 33. 39. 40.", "36:24, 33, 39, 10.", ([40], [10])),
        ("Sic Isaiae 69. Tota die", "Thus Isaiah 65: All the day", ([69], [65])),
    ):
        assert al.citation_gaps(la, en) == gap, la
    # words that look like numerals, a century in words
    assert al.citation_gaps("illi vi civili seculo XVI docent", "they teach by civil force in the sixteenth century") == ([], [])


def test_caput_and_liber_are_not_numerals():
    # « c. » and « l. » after a period had read as 100 and 50, and a heading's CIVILI as a number.
    assert al.standing("Aug. c. 3. et l. 2. DE IURE CIVILI, CIVIL. MDCCCCII. 33. n. xxiv.") == {1902, 33, 24}


def _noted(n: int, word: str = "seven"):
    """Block 7 and the last block carry a footnote numbered ``n`` and ``n + 1``."""
    la = LA.replace("numero 7 ", "numero 7^[%d. Nota.] " % n).replace("numero 40 ", "numero 40^[%d. Nota.] " % (n + 1))
    en = EN.replace("number 7,", "number %s^[%d. Note.]," % (word, n)).replace("number 40,", "number 40^[%d. Note.]," % (n + 1))
    return al.pairs_by_section(manifest(la=la, en=en), "la", "en")


def test_renumbered_footnotes_keep_the_reading_and_a_changed_word_does_not():
    rep = {"sections": al.screen(_noted(1), seed=3)}
    for f in rep["sections"]["q1"]["flags"]:
        f["disposition"] = {"verdict": "aligned", "note": f"block {f['index']}: same argument and the same closing boundary"}
    assert al.check(_noted(5), rep) == []
    assert al.pair_key("q1", 7, "a^[1. n.]", "b^[1. n.]") == al.pair_key("q1", 7, "a^[9. n.]", "b^[9. n.]")
    assert all(f["disposition"] for f in al.screen(_noted(5), seed=3, previous=rep["sections"])["q1"]["flags"])
    assert "changed" in al.check(_noted(5, "VII"), rep)[0]


def test_a_report_read_under_the_numbered_hashes_still_holds():
    pairs = _noted(1)
    rep = {"sections": al.screen(pairs, seed=3)}
    s, t = pairs["q1"]
    rep["sections"]["q1"].update(source_sha=al.sha(s, numbered=True), target_sha=al.sha(t, numbered=True))
    for f in rep["sections"]["q1"]["flags"]:
        f["disposition"] = {"verdict": "aligned", "note": f"block {f['index']}: same argument and the same closing boundary"}
    assert al.check(pairs, rep) == []
