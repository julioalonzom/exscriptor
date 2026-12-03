"""The lexicon is the authority the oov screen trusts, so it may not learn junk.

Two failures are measured here, both seen on a real corpus lexicon before this
guard existed: 477 entries carrying a superscript footnote sign (`lege¹`,
`potest⁴`), and one work's misread counting as vocabulary for every work
screened afterwards.
"""
import pathlib

from exscriptor import lexicon as L


def test_tokens_drops_a_word_carrying_a_footnote_sign():
    # '¹' is \w but not a letter: without the guard the lexicon learns 'lege¹'.
    assert L.tokens("in lege¹ et potest⁴") == ["in", "et"]
    assert "lege¹" not in L.tokens("in lege¹ et potest⁴")


def test_tokens_drops_roman_numeral_glyphs():
    assert L.tokens("ⅹⅳ et lux") == ["et", "lux"]


def test_suspect_names_what_cannot_be_a_latin_word():
    assert L.suspect("lex") is None
    assert L.suspect("lege¹").startswith("non-letter")
    assert L.suspect("a") == "single letter"
    assert L.suspect("") == "empty"
    assert L.suspect("a" * 25) == "longer than 24 letters"


def test_audit_groups_by_reason():
    forms = L.Counter({"lex": 3, "lege¹": 1, "a": 2})
    found = L.audit(forms)
    assert sum(len(v) for v in found.values()) == 2
    assert [f for f, _ in found["non-letter (U+00B9)"]] == ["lege¹"]


def test_build_records_how_many_units_attest_each_form(tmp_path: pathlib.Path):
    """Volumes of one series share a reader: they count as one unit."""
    for name, text in (("works/scotus-t2/a.md", "lex babeat"), ("works/scotus-t3/b.md", "babeat lex"),
                       ("works/soto/c.md", "lex est")):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    out = tmp_path / "lex.json"
    L.build_cmd([str(tmp_path / "works/*/*.md")], out, None, "la", r"works/(.+?)(?:-t\d+)?/", False)
    assert L.load(out)["babeat"] == 2
    assert set(L.load(out, L.SCREEN_SPREAD)) == {"lex"}
    old = tmp_path / "old.json"
    old.write_text('{"forms": {"lex": 1}}')
    try:
        L.load(old, L.SCREEN_SPREAD)
    except ValueError as e:
        assert "rebuild it" in str(e)
    else:
        raise AssertionError("a lexicon without spread screened")
