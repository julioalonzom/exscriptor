"""A batch that leaves a language partial is refused, and every report says how much each covers."""
import pytest

from exscriptor import completeness as c

LIVE = {"physica": [{"id": 1, "text_bytes": {}}, {"id": 2, "text_bytes": {"grc": 400, "en": 200}},
                    {"id": 3, "text_bytes": {"grc": 400, "en": 200}}]}
OUTLINE = {"sections": [{"id": 1, "slug": "opus", "title": "Opus", "children": [
    {"id": 2, "slug": "liber-1", "title": "Book I"}, {"id": 3, "slug": "liber-2", "title": "Book II"}]}]}


@pytest.fixture(autouse=True)
def platform(monkeypatch):
    monkeypatch.setattr(c, "live_works", lambda api=None: LIVE)
    monkeypatch.setattr(c.snapshot, "get", lambda api, path: OUTLINE)


def edit(*ops):
    return {"works": [{"slug": "physica", "import_mode": "edit", "operations": list(ops)}]}


def text(lang, content="word " * 40):
    return {"language": lang, "content": content}


ALTER = {"op": "add_sections", "parent_id": 1, "sections": [
    {"section_key": "alter", "slug": "liber-2-alter", "title": "Alter", "texts": [text("grc")]}]}


def test_a_section_added_in_one_language_leaves_the_other_partial():
    findings, after = c.check(edit(ALTER))
    assert findings == ["physica: after this batch en covers 2 of 3 sections (66.6%); without it: liber-2-alter"]
    assert after["physica"]["grc"]["percent"] == "100%"
    assert after["physica"]["en"]["text"] == "80%"  # 800 of 1000 bytes


def test_the_same_section_with_its_translation_passes():
    whole = {**ALTER, "sections": [{**ALTER["sections"][0], "texts": [text("grc"), text("en")]}]}
    assert c.check(edit(whole))[0] == []


def test_a_companion_batch_that_brings_the_translation_counts():
    more = {"works": [{"slug": "physica", "import_mode": "append_texts", "sections": [
        {"section_key": "o", "slug": "opus", "texts": []},
        {"section_key": "a", "parent_key": "o", "slug": "liber-1", "texts": [text("la")]}]}]}
    assert c.check(more)[0] == [
        "physica: after this batch la covers 1 of 2 sections (50%); without it: opus/liber-2"]
    rest = {"works": [{"slug": "physica", "import_mode": "edit", "operations": [
        {"op": "put_text", "section_id": 3, **text("la")}]}]}
    assert c.check(more, [rest])[0] == []


def test_a_correction_of_a_partial_work_is_not_held_for_the_gap(monkeypatch):
    monkeypatch.setattr(c, "live_works", lambda api=None: {"physica": [LIVE["physica"][1], {"id": 3, "text_bytes": {"grc": 9}}]})
    fix = {"op": "put_text", "section_id": 2, **text("en", "better")}
    findings, after = c.check(edit(fix))
    assert findings == [] and after["physica"]["en"]["lacks"] == ["opus/liber-2"]


def test_a_new_work_answers_for_itself():
    work = {"slug": "new", "import_mode": "create", "sections": [
        {"section_key": "a", "slug": "a", "texts": [text("la"), text("en")]},
        {"section_key": "b", "slug": "b", "texts": [text("la"), text("en", " ")]}]}
    assert c.check({"works": [work]})[0] == ["new: after this batch en covers 1 of 2 sections (50%); without it: b"]


def test_almost_all_is_never_called_all():
    assert c.share(1105, 1107) == "99.8%" and c.share(9999, 10000) == "99.9%" and c.share(7, 7) == "100%"
