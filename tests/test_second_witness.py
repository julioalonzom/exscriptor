"""The supplied-transcription incidents: dropped words, a function word swapped for another, a lost quote."""
import json

from exscriptor import alignment, preflight, second_witness as sw

PRINT = """OF THE PARTS OF ANIMALS 35
It is plain that the end of the things that undergo boiling is not always the same: some are meant
to be eaten, some drunk, and some are intended for other uses. He who would be the judge of it must
say that it is what we call boiling, a word which the poets use in 'many' senses [as we saw].
"""
OURS = ("It is plain that is not always the same: some are meant to be eaten, some drunk, and some are intended "
        "for other uses. He who would he the judge of it must say that it is what we call boil-\ning, a word "
        "which the poets use in many senses (as we saw).")


def manifest(content, **meta):
    return {"sources": [{"source_key": "en-src", "metadata": meta}],
            "works": [{"sections": [{"section_key": "c1", "texts": [
                {"language": "en", "source_key": "en-src", "content": content}]}]}]}


def test_drops_swaps_and_marks_are_flags():
    flags = sw.report(manifest(OURS, digital_text="someone's copy"), PRINT)["flags"]
    got = {(f["kind"], f["ours"], f["witness"]) for f in flags}
    assert ("words", "", "the end of the things that undergo boiling") in got
    assert ("words", "he", "be") in got  # a function word is damage until a reader says otherwise
    assert ("quote", "many", "'many'") in got
    assert ("bracket", "(as", "[as") in got
    assert len(flags) == 5, got  # and the closing « saw] »: no running head, no hyphenated word


def test_gate_needs_a_current_settled_report():
    m = manifest(OURS, digital_text="someone's copy")
    assert sw.check(manifest(OURS), []) == []  # nothing declared
    assert "no current second-witness collation" in sw.check(m, [])[0]
    rep = sw.report(m, PRINT)
    assert len(sw.check(m, [rep])) == 5
    for f in rep["flags"]:
        f["disposition"] = "settled on the page"
    assert sw.check(m, [rep]) == []
    assert sw.check(manifest(OURS + " More.", digital_text="x"), [rep])  # the report is bound to the text
    again = sw.report(m, PRINT, previous=rep)
    assert all(f["disposition"] for f in again["flags"])
    assert rep["sections"]["c1:en"] == alignment.sha(OURS)


def test_a_text_host_declares_itself():
    assert sw.declares_supplied({"source_url": "https://raw.githubusercontent.com/x/y.xml"})
    assert not sw.declares_supplied({"source_url": "https://archive.org/details/a-scan"})


def test_preflight_runs_the_gate(tmp_path):
    (tmp_path / "manifests").mkdir()
    path = tmp_path / "manifests" / "m.json"
    path.write_text(json.dumps(manifest(OURS, digital_text="x")), encoding="utf-8")
    rep = preflight.run(path, work_dir=tmp_path, offline=True)
    assert "no current second-witness collation" in rep["gates"]["witness"]["findings"][0]
    (tmp_path / "collation").mkdir()
    done = sw.report(manifest(OURS, digital_text="x"), PRINT)
    for f in done["flags"]:
        f["disposition"] = "settled"
    (tmp_path / "collation" / "m.json").write_text(json.dumps(done), encoding="utf-8")
    assert preflight.run(path, work_dir=tmp_path, offline=True)["gates"]["witness"]["passed"]


def test_an_edit_that_repairs_words_owes_no_collation():
    edit = {"sources": manifest("", digital_text="x")["sources"],
            "works": [{"import_mode": "edit", "operations": [
                {"op": "put_text", "section_id": 7, "language": "en", "content": OURS.replace("would he", "would be")}]}]}
    assert sw.check(edit, [], {"7:en": OURS}) == []
    assert sw.check(edit, [], {"7:en": "A placeholder."})  # supplied text put where there was none
    assert sw.check(edit, [])  # live text unreadable: owed


def test_the_witnesss_footnotes_and_e_for_c_are_not_flags():
    body = [f"and we say that we must see how we may boil the water of vessel {w} and then we stop."
            for w in "one two three four five six".split()]
    ours = manifest(" ".join(body), digital_text="x")
    page = [body[0], body[1].replace("we stop", "wc stop"), "2 Read TOVTO in 1 25 with EJFHN Al. 374^",
            body[2], "lo", body[3].replace("then we", "then 3 Cf. the water may boil and then we see, 2. 14. we"),
            *body[4:]]
    rep = sw.report(ours, "\n".join(page))
    assert rep["flags"] == [] and len(rep["witness_footnotes_skipped"]) == 3, rep
    dropped = [*body[:3], "we must see how we may boil 2 vessel and then we", *body[3:]]
    assert sw.report(ours, " ".join(dropped))["flags"]  # a dropped sentence with a numeral still is


def test_a_link_is_read_by_its_display():
    # porphyry-isagoge and boethius-in-isagogen: every link was flagged, its target read as the print's word
    assert [w for _, w in sw.tokens("in [[Praedicamentis|aristotle-categories]], ut [[Matth. 5|matthew:5]].")] == [
        "in", "Praedicamentis,", "ut", "Matth.", "5."]


def test_greek_elision_and_old_kappa_are_not_flags():
    """Ammonius, CAG IV.5: 15,408 flags, most of them καθʼ against καθ᾽ and the κ of old type read as χ."""
    ours = "λέγει καθʼ ἑαυτὸ πάλιν ἀλλʼ οὐχὶ τοῦτο ζητεῖ τὸ κενόν " + " καὶ ".join("πρῶτον ὄνομα ῥῆμα λόγος φάσις ψυχὴ νόημα σημεῖον εἶδος μέρος δόξα".split())
    print_ = ours.replace("ʼ", "᾽").replace("κ", "χ").replace("χαθ", "καθ")
    flags = sw.report(manifest(ours, digital_text="someone's copy"), print_)["flags"]
    assert [(f["ours"], f["witness"]) for f in flags] == [("κενόν", "χενόν")]  # a rare word is still looked at


def test_required_passing_spotcheck_satisfies_witness_when_no_collation_exists(tmp_path, monkeypatch):
    """A digital-source work verified by a passing blind page-image spot-check owes no second-witness OCR diff."""
    from exscriptor import spotcheck

    (tmp_path / "manifests").mkdir()
    (tmp_path / "work.json").write_text(json.dumps({"spot_check": {"required": True}}), encoding="utf-8")
    path = tmp_path / "manifests" / "m.json"
    path.write_text(json.dumps(manifest(OURS, digital_text="x")), encoding="utf-8")

    # Missing/failing spot-check: both spot-check and witness fail.
    monkeypatch.setattr(spotcheck, "findings_for_preflight", lambda *a, **kw: (["spotcheck missing"], ""))
    rep_fail = preflight.run(path, work_dir=tmp_path, offline=True)
    assert not rep_fail["gates"]["spot-check"]["passed"]
    assert not rep_fail["gates"]["witness"]["passed"]

    # Passing spot-check with no collation report: witness passes.
    monkeypatch.setattr(spotcheck, "findings_for_preflight", lambda *a, **kw: ([], "wer=0.001"))
    rep_pass = preflight.run(path, work_dir=tmp_path, offline=True)
    assert rep_pass["gates"]["spot-check"]["passed"]
    assert rep_pass["gates"]["witness"]["passed"]

    # If a collation report DOES exist with unsettled flags, witness still enforces it.
    (tmp_path / "collation").mkdir()
    unsettled = sw.report(manifest(OURS, digital_text="x"), PRINT)
    (tmp_path / "collation" / "m.json").write_text(json.dumps(unsettled), encoding="utf-8")
    rep_col = preflight.run(path, work_dir=tmp_path, offline=True)
    assert not rep_col["gates"]["witness"]["passed"]
