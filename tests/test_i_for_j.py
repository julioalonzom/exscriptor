"""A house pass writes i for j; what reads the text must read both (the house wave of 2026-12-21)."""
from exscriptor import preflight as pf
from exscriptor import scripture


def test_a_book_is_cited_with_i_as_with_j():
    for j, i in (("Jacob. V, 16", "Iacob. V, 16"), ("Jos. VI, 6", "Ios. VI, 6"), ("Jonas II, 1", "Ionas II, 1")):
        a, b = (scripture.pending({"la": f"Sic {c}. dicit."}, frozenset())["la"][1] for c in (j, i))
        assert [c.target for c in a] == [c.target for c in b] and len(b) == 1, i


def test_the_ratchet_knows_a_live_finding_under_its_house_spelling():
    live = "work/section-10078 [la]: unlinked 'Joan. v, 39' -> ioannes:5:39"
    now = "work/section-10078 [la]: unlinked 'Ioan. V, 39' -> ioannes:5:39"
    assert pf._ratchet_key("scripture", live) == pf._ratchet_key("scripture", now)
    assert pf._ratchet_key("scripture", now) != pf._ratchet_key("scripture", now.replace("39", "40"))
