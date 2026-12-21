"""The editor's note an escalated reading needs."""


def test_the_editors_note_is_sought_at_every_place_and_to_the_footnotes_end():
    """15 rows whose sites carried their note failed for two months: a short final first
    stands elsewhere on the page, and a footnote's note stands at the footnote's end."""
    from exscriptor.preflight import escalations_without_note
    row = {"id": "e1", "unit": "pg-001", "escalate": True, "verdict": "corrected", "final": "Deus"}
    far = "Deus est. " + "verba " * 80 + "Deus^[Editor's note: the print reads Deis; read Deus.] dixit."
    assert not escalations_without_note([row], {"pg-001": far}, {})
    foot = "x^[1. Deus " + "[ibid.] longa nota " * 30 + "[Editor's note: the print reads Deis; read Deus.]] y"
    assert not escalations_without_note([row], {"pg-001": foot}, {})
    assert escalations_without_note([row], {"pg-001": "Deus " + "verba " * 80 + "^[Editor's note: alia.]"}, {})
    # « a » is not found inside a word that happens to stand beside a note
    assert escalations_without_note([dict(row, final="a")], {
        "pg-001": "a " + "verbo " * 80 + "causa^[Editor's note: the print reads causo; read causa.]"}, {})
    # a final that stands only as part of a word (an enclitic) is still held to its note
    part = dict(row, final="que")
    assert escalations_without_note([part], {"pg-001": "Deusque dixit."}, {})
    assert not escalations_without_note(
        [part], {"pg-001": "Deusque^[Editor's note: the print reads quae; read que.] dixit."}, {})
