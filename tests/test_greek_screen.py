"""Boyer's breathing tests (aristotle-reader pipeline/tests/test_quality.py), on the ported screen."""
from exscriptor import preflight as pf
from exscriptor.greek_screen import illegal_breathing, misplaced, screen_text


def test_flags_only_marks_past_the_opening_cluster():
    for surface in ("ποιοῦσιναἱ", "τὴνφορὰνἔφαμεν", "οἰὀμεθʼ"):
        assert illegal_breathing(surface) is True
    for surface in ("ἄνθρωπος", "αἱ", "οὗτος", "κἀγώ", "τἀγαθόν"):
        assert illegal_breathing(surface) is False


def test_late_crasis_and_rho_breathing_pass():
    for surface in ("ἐγᾦδα", "ἐγᾦμαι,", "μεντἄν", "καλοκἀγαθία", "ἐῤῥήθη", "πυῤῥῷ"):
        assert illegal_breathing(surface) and not misplaced(surface)
    # rho must not launder a vowel breathing in the same word
    assert misplaced("πυῤῥῷἁ")


def test_words_are_cut_at_spaces_dashes_and_supplied_letters_not_at_stops():
    assert screen_text("ἔφη.—οὐκοῦν ὑποκείσθω—ῥηθήσεται ‹συν›οἰκήσαντος") == {}
    # a stop or comma glued to the next word is a lost space; an apostrophe keyed as a breathing is a displaced mark
    assert screen_text("φράζε.ἀλλὰ λέγομεν,οὐδὲ δοῦναἰ· φράζε.ἀλλὰ") == {"φράζε.ἀλλὰ": 2, "λέγομεν,οὐδὲ": 1, "δοῦναἰ·": 1}


def test_bekker_milestones_are_not_text():
    assert screen_text("λόγος. {{16a5}}καὶ ἄν{{16a6}}θρωπος") == {}
    # a milestone hides no space: the reader sees « λόγος.ἀλλὰ »
    assert screen_text("λόγος.{{16a5}}ἀλλὰ") == {"λόγος.ἀλλὰ": 1}


def test_preflight_gate_reads_greek_texts_and_put_text_edits():
    m = {"works": [{"slug": "w", "sections": [{"section_key": "s1", "texts": [
        {"language": "grc", "content": "τοίνυνἰδεῖν ἄνθρωπος"},
        {"language": "la", "content": "homo"}]}]},
        {"import_mode": "edit", "slug": "v", "operations": [
            {"op": "put_text", "section_id": 1, "language": "grc", "content": "ἐστινἄπειρον"}]}]}
    found = pf.gate_breathing(m)
    assert len(found) == 2
    assert found[0].startswith("w/s1 (grc): 1 × τοίνυνἰδεῖν: ")
    assert "1 × ἐστινἄπειρον" in found[1]
    assert pf._ratchet_key("breathing", found[0])[1] == 1


def test_help_is_the_usage_not_a_file_named_help(capsys):
    # every command in the skills answers --help; this one read « --help » as a path and crashed
    from exscriptor import greek_screen
    assert greek_screen.main(["--help"]) == 0 and "greek_screen" in capsys.readouterr().out
