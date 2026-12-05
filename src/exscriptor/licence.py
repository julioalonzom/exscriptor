"""The licence of Vetera Novis's own transcriptions and translations.

What this pipeline makes is CC BY 4.0: anyone may reuse it, commercially too,
if they credit Vetera Novis. A third party's text keeps its own licence.

A contributor's text is different: the site's submission terms dedicate it
under CC0 1.0, so that is the default and the checks then require CC0 and no
credit. The maintainers' own work sets ``EXSCRIPTOR_LICENCE=CC-BY-4.0``.
Because a CC0 slip on their text is permanent, every in-house environment must
set it (scriptorium does, in its submit wrapper and project settings).

A source staged under an own basis must carry this licence and the credit.
The builders check it early; ``exscriptor.submit`` checks every batch, however
it was built. A CC0 slip is permanent (a dedication cannot be taken back), so
both refuse rather than fix it up. A source under an own basis whose text is
not ours (a third party's public-domain translation, a digital text taken as
is) says why in ``metadata.schola_license_exempt``.
"""
from __future__ import annotations

import os

CODE = "CC-BY-4.0"
URL = "https://creativecommons.org/licenses/by/4.0/"
CREDIT = "Vetera Novis (veteranovis.org)"
CC0_CODE = "CC0-1.0"
CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"


def contributor() -> bool:
    """True unless ``EXSCRIPTOR_LICENCE=CC-BY-4.0`` marks an in-house run."""
    value = os.environ.get("EXSCRIPTOR_LICENCE", "").strip()
    if value and value not in (CODE, CC0_CODE):
        raise SystemExit(f"EXSCRIPTOR_LICENCE must be {CODE} or {CC0_CODE}, not {value!r}")
    return value != CODE


def own() -> tuple[str, str]:
    """The (code, url) our own text carries under this run's policy."""
    return (CC0_CODE, CC0_URL) if contributor() else (CODE, URL)
# A text under these bases is ours to license: made here from public-domain
# material, or our own translation. A third party's out-of-copyright text
# (``public_domain_life_70``) is never ours: it keeps its own licence and
# must declare ``metadata.schola_license_exempt``.
OWN_BASES = {"public_domain_edition", "own_contribution"}
THIRD_PARTY_PD_BASES = {"public_domain_life_70"}


def problems(source: dict) -> list[str]:
    basis = source.get("rights_basis")
    if basis not in OWN_BASES and basis not in THIRD_PARTY_PD_BASES:
        return []
    if (source.get("metadata") or {}).get("schola_license_exempt"):
        return []
    name = f"source {source.get('source_key')} ({basis})"
    if basis in THIRD_PARTY_PD_BASES:
        return [
            f"{name}: a third party's out-of-copyright text is not ours to license; "
            "keep its own licence and say whose it is in metadata.schola_license_exempt"
        ]
    found: list[str] = []
    code, url = own()
    if source.get("license_code") != code or source.get("license_url") != url:
        found.append(
            f"{name}: if we made this text it is {code}; set license_code "
            f"{code!r} and license_url {url!r} (a live source keeps its terms: "
            "declare a new source_key)"
        )
    if not contributor() and CREDIT not in (source.get("attribution_text") or ""):
        found.append(f"{name}: if we made this text, attribution_text must credit {CREDIT!r}")
    if not found:
        return []
    return [
        f"{name}: a third party's text (a public-domain translation or edition taken as is) "
        "keeps its own licence: say whose it is in metadata.schola_license_exempt. Otherwise:",
        *found,
    ]


def manifest_problems(manifest: dict) -> list[str]:
    """Every source a batch declares for new text, checked as above. An edit
    batch is not: a correction keeps the licence of the text it corrects."""
    if all(w.get("import_mode") == "edit" for w in manifest.get("works") or []):
        return []
    return [p for source in manifest.get("sources") or [] for p in problems(source)]
