"""A work description says what the work is; it never dates.

The rule lives here as a table of the sentences that actually shipped. Each row is a
real description that went to the site and would read false within a month, and the
matching durable description of the same work.
"""
import pytest

from exscriptor import preflight


def manifest_with(description: str, summary: str = "St Thomas's commentary on Aristotle.") -> dict:
    return {"summary": summary,
            "works": [{"slug": "x", "work": {"slug": "x", "description": description}}]}


def found(description: str) -> list[str]:
    return preflight.gate_prose(manifest_with(description))


@pytest.mark.parametrize("description", [
    # what shipped on aristotelis-physica (work 349) and on the Physics commentary
    "The Greek is held for a later transcription and is not published here, so the work "
    "is presented in its Latin form only.",
    "The Greek is not yet transcribed as a text of its own.",
    "The Greek is not published here.",
    "The work is published in its Latin form only.",
    "There is no Greek text yet.",
    "An English translation will be added.",
    "Translations will follow.",
])
def test_a_description_that_dates_is_refused(description):
    assert found(description), description


@pytest.mark.parametrize("description", [
    # the same works, described by what they are
    "Aristotle's Physics in eight books, in the Latin translation of William of Moerbeke, "
    "which St Thomas Aquinas read and expounded lectio by lectio.",
    "St Thomas Aquinas's commentary on Aristotle's Physics in eight books of lectiones; each "
    "lectio quotes the passage it expounds and comments on it sentence by sentence.",
    "The Greek text of Aristotle stands beside the Latin in the source volume.",
])
def test_a_description_of_the_work_passes(description):
    assert not found(description), description


def test_the_gap_claim_is_named_where_it_appears():
    m = manifest_with("Fine.", summary="The Physics in Latin; the Greek is held for a later pass.")
    assert any("summary" in f for f in preflight.gate_prose(m))
