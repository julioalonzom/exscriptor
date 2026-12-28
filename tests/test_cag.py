"""exscriptor.cag: a First1KGreek TEI of a CAG volume, read and cut at its lemmata."""
from exscriptor import cag

XML = """<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="edition">
<pb n="1"/><p>Πολὺ μὲν ἐν σοφοῖσι
5 τὸ βιβλίον δι᾿ ὧν ἀποφαν-
τικὸν τοῦ ᾿Αριστοτέλους | λόγου ‘ἔστιν᾿.</p>
<note type="marginal">p. 16a1</note><p>Πρῶτον δεῖ θέσθαι τί ὄνομα.</p>
<pb n="2"/><p>Πρόκειται μέν.
3 μὲν] om. A || δεῖ F
</p><note type="footnote">1 μὲν add. A</note>
<note type="marginal">p. 16a3</note><p>Ἔστι μὲν οὖν.</p><p>Καὶ τοῦτο λέγει.</p>
</div></body></text></TEI>"""


def test_extract_strips_what_stands_round_the_text():
    got = cag.extract(XML)
    text = "\n".join(got.lines)
    assert "τὸ βιβλίον δι\u02bc ὧν" in text and "5" not in text and "τοῦ Ἀριστοτέλους λόγου ‘ἔστιν’." in text
    assert "|" not in text and "om." not in text and "add." not in text
    assert [x for x in got.lines if x.startswith("==")] == ["== 16a1", "== 16a3"]
    assert "{{2}}" in got.lines and any("apparatus" in r for r in got.report)


def test_a_bekker_number_on_a_line_of_its_own_marks_the_next_line():
    got = cag.extract(XML.replace('<note type="marginal">p. 16a3</note><p>Ἔστι', '<p>p. 16 a 3\nἜστι'))
    assert got.lines == cag.extract(XML).lines


def test_a_wrong_page_number_can_be_relabelled():
    assert "{{4}}" in cag.extract(XML, {2: 4}).lines


def test_a_roman_page_of_a_preface_is_passed_over():
    got = cag.extract(XML.replace('<pb n="1"/>', '<pb n="xxii"/><p>SIGLA</p><pb n="1"/>'))
    assert got.lines == cag.extract(XML).lines


TEXT = """{{1}}
Προοίμιον ἀποφαν-
τικόν.
> στίχος εἷς
> στίχος δύο
καὶ τὸ ἑξῆς.

== 16a1
Πρῶτον δεῖ θέσθαι τί ὄνομα
{{2}}
καὶ τί ῥῆμα.

Πρόκειται.

| α | β |
|---|---|
| γ | δ |

== 16a4
Ἔστι μὲν οὖν τὰ ἐν τῇ φωνῇ.

Καὶ τοῦτο λέγει.
"""
BASE = "{{16a1}} Πρῶτον δεῖ θέσθαι τί ὄνομα καὶ τί {{16a2}} ῥῆμα, ἔπειτα τί ἐστιν. {{16a3}} Ἔστι μὲν οὖν τὰ ἐν τῇ φωνῇ {{16a4}} τῶν ἐν τῇ ψυχῇ."


def test_cut_joins_lines_and_keeps_verse_and_tables():
    pro, one, two = cag.cut(TEXT)
    assert pro.ref is None and pro.paragraphs == ["Προοίμιον ἀποφαντικόν.  \nστίχος εἷς  \nστίχος δύο  \nκαὶ τὸ ἑξῆς."]
    assert one.paragraphs == ["Πρῶτον δεῖ θέσθαι τί ὄνομα καὶ τί ῥῆμα.", "Πρόκειται.", "| α | β |\n|---|---|\n| γ | δ |"]
    assert (one.first, one.last) == ((1, 6), (2, 5)) and two.ref == "16a4"


def test_spans_find_the_lemma_in_the_commented_text():
    got = cag.spans(cag.cut(TEXT), BASE)
    assert [s for _, s, _ in got] == [None, "16a1-16a3", "16a4"]
    assert "found at 16a3" in got[2][2] and not got[1][2]            # the number printed is not the lemma's line


def test_a_main_division_typed_commentary_is_read_like_an_edition():
    assert cag.extract(XML.replace('type="edition"', 'type="commentary"')) == cag.extract(XML)
