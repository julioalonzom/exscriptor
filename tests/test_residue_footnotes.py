"""Footnote markers, « XXX sq. » and English titles: correct text the screens refused."""
from exscriptor import preflight as pf


def test_a_footnote_with_its_definition_is_no_inverted_note_opener():
    """ad-monimum (contributor work): 14,550 [^1] footnotes counted as defects by the live audit."""
    def found(text):
        return [f for f in pf.gate_residue({"works": [{"slug": "w", "sections": [
            {"section_key": "s", "texts": [{"language": "la", "content": text}]}]}]}) if "inverted note" in f]

    good = ("Ipse laudandus est in utriusque[^1] muneris gratia.\n\n"
            "[^1]:\\tCod. ms. Thuan.: *munere gratiae.*")
    assert not found(good)
    assert found("vt patet [^1 in Physicis] dictum.")  # work 79: a note written backwards
    assert found("in utriusque[^2] muneris.\n\n[^1]:\\tCod.")  # no definition, and one nobody cites
    assert found(good + "\n\n[^2]: nobody refers to this.")


def test_xxx_before_sq_is_a_page_and_a_latin_work_in_english_has_english_titles():
    assert not pf.RESIDUE["todo"].search("In Timaeo (p. 69 sq.); XXX sq. – Cf. Caietanum")
    work = {"slug": "city-of-god", "original_language": "la", "sections": [
        {"section_key": "s", "title": "Of the Judgment", "texts": [{"language": "en", "content": "Of this."}]}]}
    assert not pf.gate_orthography({"works": [work]}, set())
    work["sections"][0]["texts"].append({"language": "la", "content": "De hoc."})
    assert pf.gate_orthography({"works": [work]}, set())  # its Latin titles are screened
