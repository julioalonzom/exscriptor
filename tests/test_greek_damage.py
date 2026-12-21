"""Sites that went live from a converted digital Greek text past every gate."""
from collections import Counter

from exscriptor import greek_screen as g, preflight


def found(text, counts=None):
    return [w for w, _ in g.damage(text, counts or Counter(g.words(text)))]


def test_the_incidents():
    assert found("Ὅταν δ ἀντιστρέφῃ τὰ ἄκρα")  # lost apostrophe
    assert found("κατ ἀριθμόν") and found("ἐπ τῆς")
    assert found("ἐγγυητὰς δʼ ἐκ") == found("τὸν δ, καὶ ὁ δ τοῦ") == []
    assert found("αὕ?τ?η ἀναγορεύεται") and found("οὐκ ἔ0στιν")
    assert found("τοῦ βαρυτέρου τέρου τὴν φύσιν")
    assert found("ἐν αὐτοῖς τοῖς λόγοις") == []
    assert found("λέγεται]. τὸ δὲ") and not found("[τὸν] περὶ")
    assert found("τί λέγεις; {{16a5}} ἀλλʼ οὔ") == []


def test_a_lone_rho_carries_no_breathing_and_a_pair_does():
    assert g.misplaced("ἄῤ")
    assert not g.misplaced("πυῤῥῷ") and not g.misplaced("ἐῤῥήθη")


def test_the_gate_reports_them():
    m = {"works": [{"sections": [{"section_key": "c1", "texts": [
        {"language": "grc", "content": "Ὅταν δ ἀντιστρέφῃ"}]}]}]}
    assert "without its apostrophe" in preflight.gate_breathing(m)[0]
