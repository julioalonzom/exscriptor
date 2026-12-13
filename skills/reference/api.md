# Submission API

Set API origin via SCHOLA_API_URL; all paths below are relative to it. Public discovery uses GET /api/works/{slug}, GET /api/works/{slug}/outline and GET /api/authors/{slug}.

- GET /api/corpus-imports/works/{slug}/guard-context: the work's stored source declarations.
- GET /api/corpus-imports?offset=0&limit=25: batches owned by this key's human owner.
- GET /api/corpus-imports?batch_slug=<url-encoded slug>: find your batch after a timeout. Empty list means no owned match.

Rotation permits an active replacement key from the same person to supersede a batch; it does not release quarantine.

## What staging checks

Staging is a dry run (`corpus-import`, "The modes"). Approval applies the batch again under locks. If the live work changed in between, approval refuses with a fresh report and the batch stays pending.

One entry per work slug per manifest: several changes to one live work are one `edit` entry with several operations; two entries for the same slug are refused.

## Licences

`license_code` is a closed list — anything else is refused, and the database holds the same list: `public_domain`, `CC0-1.0`, `CC-BY-4.0`, `CC-BY-SA-4.0`, `redistribution_permission`, `display_permission`. The last two are a rights holder's own terms, named by the source's `license_url`; the others are licences.

- Text we transcribed, edited or translated is `CC-BY-4.0`, with `license_url` `https://creativecommons.org/licenses/by/4.0/` and an `attribution_text` crediting Vetera Novis, for example "Latin edition by Vetera Novis (veteranovis.org), from <the print>": `own_contribution` for a translation or transcription we made, `public_domain_edition` for our own edition of a public-domain print.
- A third party's text keeps its own licence: `open_license` with its code, or `public_domain` when the text itself is out of copyright (Jowett, a CSEL edition, a digital text taken as is), naming whose it is.
- **Which licence is "ours" depends on who runs exscriptor.** A contributor (the default) dedicates their text under CC0 1.0, as the submission terms say: the builders and `exscriptor.submit` require `license_code` `CC0-1.0` and `license_url` `https://creativecommons.org/publicdomain/zero/1.0/`, with no Vetera Novis credit, and refuse CC-BY. The maintainers' own environment sets `EXSCRIPTOR_LICENCE=CC-BY-4.0`, which switches every rule above on. A review cannot change a licence afterwards.
- Contributions made on the website run under the site's submission terms, which
  dedicate a contributor's own text under `CC0-1.0`; they go through the review
  queue, not this API.

## Work modes

Any staging key, a Scriptor's or a Magister's, stages every mode; only the Custos approves or rejects a batch.

- `edit`: an ordered list of `operations` on a live work, addressing sections by the ids in `GET /api/works/{slug}/outline`. Each operation states what it expects to find, so it is refused if the work moved on.
  - `add_sections {parent_id, before_section_id | after_section_id, sections}`: insert new sections anywhere. `parent_id: null` is the work root, and siblings are renumbered. Front matter before chapter 1 is `{"parent_id": null, "before_section_id": <chapter 1 id>}`.
  - `put_text {section_id, language, content, expected_text_id}` (unchanged content is a warning that writes nothing; never delete a language to replace it): `expected_text_id: null` adds a language and needs `source_key` and `role`. An id writes a new version of that text, inheriting every source link of the current version with its role and terms, unless `source_key` or other provenance is given. Earlier versions stay in the history. Text ids come from `GET /api/works/{slug}/sections/texts?section_ids=A&section_ids=B` (repeat the parameter, up to 40 per request).
  - `update_section {section_id, expected, set}` and `update_work {expected, set}`: change fields, each guarded by its current value in `expected`. `canonical_locus` and `canonical_key` can be added but not changed. `update_work` also supports `series_slug` (existing series slug or `null` to detach, which automatically clears any stale `part_title`), `part_title`, and `catalogue_position`.
  - `move_section {section_id, expected_parent_id, parent_id, before_section_id | after_section_id}` and `delete_section {section_id, delete_texts, expected_text_ids}` (only a section with no children, scans or `canonical_locus`). A section with text is refused unless `delete_texts: true`, which needs `expected_text_ids`: the section's current text ids, one per language, as the texts endpoint above lists them. Those texts and all their earlier versions are deleted, in every language, with their source links, and pending corrections to them are rejected. If the section's current texts are not exactly those ids, the operation is refused, so a version or language added after staging is never deleted unseen. The approved batch is the record of what was deleted: its report lists every deleted text with its id, language, version and creator, and a deletion the report (300 lines per work) could not list in full is refused, so split such a batch. The content itself is recoverable only from the daily database backup, so set the flag only for text you mean to discard, such as sections to be redone from scratch.

Titles: changing an existing title is `edit` `update_section` with `expected: {"title_translations": <current map or {}>}` and `set` the full new map: an `edit`, not an append.

## Page scans

The server re-encodes the page (WebP, long edge 2400 px; metadata such as GPS is dropped) and screens it for sexual content. A held page is not public: approving the batch publishes it with the text, and rejecting the batch publishes nothing. Held pages expire 30 days after sending; a batch staged after that is refused for a missing image, so send again, then stage. 413 means the file is over 30 MB; 422 that it is not an image, its hash does not match, or the screen refused it (a genuine page the screen refused goes to the Custos); 503 that the screen or the store is down, so retry later. Send only pages you may publish: the batch's source must cover them.

## Commentary works

A commentary is its own work, linked to the work it comments on. The base work carries a path-only `canonical_locus`; the commentary carries a fully qualified `commented_locus` (`summa-theologiae:pars.I/quaestio.2/articulus.1`) and a `commentary_on` relation naming that work. A `commented_locus` with no matching relation is refused. Publish only the commentator's words: text the edition prints from the commented author belongs to the other work.
