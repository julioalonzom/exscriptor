from exscriptor import house


def test_an_ending_pair_leaves_enclitic_cum_alone():
    # Molina 1876 writes -cunque: its nobiscumque (nobiscum + que) became nobiscunque
    path = house.default_map()
    molina = ["quicunque, ubicunque, quaecunque; nobiscumque consentit, secumque, vobiscumve."]
    rows, report = house.work_rows(path, molina)
    assert house.apply_spelling(molina[0], rows)[0] == molina[0]
    mixed = ["quicunque, ubicunque, quaecumque; nobiscumque consentit."]
    rows, report = house.work_rows(path, mixed)
    assert house.apply_spelling(mixed[0], rows)[0] == "quicunque, ubicunque, quaecunque; nobiscumque consentit."
    assert any(r.startswith("-cunque 2 / -cumque 1") for r in report)  # nobiscumque is not counted
