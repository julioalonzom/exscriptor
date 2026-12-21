"""The supplied-transcription incidents: dropped words, a function word swapped for another, a lost quote."""
from exscriptor import alignment, second_witness as sw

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
