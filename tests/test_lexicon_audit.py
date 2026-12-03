"""The lexicon is the authority the oov screen trusts, so it may not learn junk.

Two failures are measured here, both seen on a real corpus lexicon before this
guard existed: 477 entries carrying a superscript footnote sign (`lege¹`,
`potest⁴`), and no check at all on what a rebuild adds — a rebuild admits every
new form as vocabulary for every work screened afterwards.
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


def test_attestation_needs_a_source(tmp_path: pathlib.Path):
    p = tmp_path / "att.tsv"
    p.write_text("amoventis\tForcellini, s.v. amoveo\tparticiple, Billuart t4 p. 313\n"
                 "celatio\t\tno source, so not an attestation\n")
    assert L.read_attestations(p) == {"amoventis"}


def test_build_refuses_an_unattested_addition(tmp_path: pathlib.Path):
    """The gate is structural: a rebuild cannot admit a word nobody checked."""
    import typer
    src = tmp_path / "a.md"
    src.write_text("lex est mensura")
    base = tmp_path / "base.json"
    L.save(L.Counter({"lex": 1}), base, 1)
    att = tmp_path / "att.tsv"
    att.write_text("est\tLewis & Short\tsum, esse\n")  # 'mensura' and 'est' new, one attested
    out = tmp_path / "out.json"
    try:
        L.build_cmd([str(src)], out, None, "la", base, att, False)
    except typer.Exit as e:
        assert e.exit_code == 2
    else:
        raise AssertionError("an unattested addition was written")
    assert not out.exists()
