"""A Latin title in title case, and a title that runs over two lines."""
from exscriptor import preflight as pf


def test_a_latin_title_is_sentence_cased_and_on_one_line():
    """« Quotuplex Sit Malum »: 195 title-cased Latin titles passed the gate (2026-12)."""
    for title in ("Quotuplex Sit Malum", "De subiecto, fundamento Ac termino"):
        assert "capitalizes" in pf.title_form(title, latin=True)
    for title in ("Quotuplex sit malum", "Cusanus, De visione Dei", "An sit? Et quid sit", "Sit ne ita",
                  "Why the Just Sit", "Tomus octavus: De gratia. Et initium"):
        assert not pf.title_form(title, latin=True), title
    assert pf.title_form("Quid sit\ngratia") == "runs over two lines"
    works = [{"slug": "w", "import_mode": "create", "title": "Summa", "sections": [
        {"section_key": "q1", "title": "Utrum Deus Sit", "title_translations": {"en": "Whether God Is And Does Sit"}}]}]
    assert [f.split(":")[0] for f in pf.gate_title_form({"works": works})] == ["q1"]
