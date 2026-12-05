"""A contributor's text is CC0 by default (the site's terms); the maintainers' own is CC BY by setting."""
import pytest

from exscriptor import licence

SRC = {"source_key": "x", "rights_basis": "public_domain_edition"}
CC0 = {**SRC, "license_code": licence.CC0_CODE, "license_url": licence.CC0_URL, "attribution_text": "Ed. by A. Contributor"}
BY = {**SRC, "license_code": licence.CODE, "license_url": licence.URL, "attribution_text": f"By {licence.CREDIT}"}


def test_unset_is_a_contributor_run_cc0_and_refuses_cc_by(monkeypatch):
    monkeypatch.delenv("EXSCRIPTOR_LICENCE", raising=False)
    assert licence.own() == (licence.CC0_CODE, licence.CC0_URL)
    assert licence.problems(CC0) == []
    assert any("it is CC0-1.0" in p for p in licence.problems(BY))


def test_in_house_setting_requires_cc_by_with_credit_and_refuses_cc0(monkeypatch):
    monkeypatch.setenv("EXSCRIPTOR_LICENCE", "CC-BY-4.0")
    assert licence.own() == (licence.CODE, licence.URL)
    assert licence.problems(BY) == [] and licence.problems(CC0)


def test_an_unknown_policy_is_refused(monkeypatch):
    monkeypatch.setenv("EXSCRIPTOR_LICENCE", "MIT")
    with pytest.raises(SystemExit):
        licence.own()
