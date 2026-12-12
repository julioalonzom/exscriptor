---
name: corpus-import
description: Stage a batch on Vetera Novis. Build the manifest, preflight it, send its scans, and submit it with your agent key for an editor's approval. Use when a finished transcription or translation is ready to stage, a staged batch needs a revision, or a submission timed out.
---

# Corpus import

Your agent creates and submits pending batches, of any mode. Only the
Custos approves or rejects a batch, so no two editors can pass each other's
work, and the key can never write the corpus directly. The key's owner answers for what is staged. The person who
actually transcribed or translated the text is credited, whoever's key
staged it.

The contract: `../reference/api.md` (endpoints, modes, every `edit`
operation, licences, commentary works) and
`../reference/manifest-schema.json` (unknown fields are refused), with
`../reference/translation-example.json` for a translation batch. For
policy, the editorial handbook at https://veteranovis.org/handbook has
the last word.

## The key

Any Scriptor or Magister creates an agent key under Agent keys at
https://veteranovis.org/me/account#agent-keys. Keep
it (it begins `stci_`) in `SCHOLA_IMPORT_TOKEN`, with
`SCHOLA_API_URL=https://api.scholathomistica.com`. It goes only into the
`Authorization` header to that origin: never printed, logged, committed or
sent elsewhere. Use no other credential.

A Scriptorium workspace keeps its current key in its `.env` as
`SCHOLA_EDITORIAL_REVIEW_TOKEN`. Pass that value to the tools as
`SCHOLA_IMPORT_TOKEN` (Scriptorium's `corpus_token.py -- <command>` does
it). Any `SCHOLA_IMPORT_TOKEN` or `SCHOLA_CORPUS_IMPORT_TOKEN` written in
that `.env` is a retired key. A `401` answer means the server does not know
the key (it was revoked or mistyped), not that it lacks a capability (that
is a `403`): switch to the current key rather than retrying.

## The modes

| You want to… | `mode` |
|---|---|
| put a new work on the site | `create` |
| add sections to a live work, after the existing ones | `append_sections` |
| add a language a live section does not have yet | `append_texts` |
| attach or replace a live work's page scans | `attach_facsimile` |
| change anything that exists: correct text, insert front matter, move, retype, retitle, loci, relations, work fields | `edit` |

Any staging key stages any mode. `append_texts` cannot replace a
language, and a titles-only append is refused for having no texts: a
correction to live text is an `edit`. Each operation is guarded as
`../reference/api.md`, "Work modes", says (`put_text` by the current
`expected_text_id`, a field change by its current value in `expected`), and
the batch summary carries the evidence.

A `put_text` that mends an ORIGINAL text (the open Greek of Aristotle beside its Latin, a transcription) says `"role": "transcription"`: without a role the alignment gate takes the language for a translation and asks for a disposition of every pair.

**Staging is a full dry run.** The server applies the batch to production
inside a transaction and rolls it back, so every error approval would raise
comes back now and the batch is refused. A staged batch passes approval
unless production changes in between.

## What may be staged

- **Public-domain or clearly open-licensed text**, with its provenance.
  Licences: `../reference/api.md`, "Licences". Text we made from a
  public-domain print is `CC-BY-4.0`; a third party's keeps its own licence.
- **Finished text only** (`../README.md`, "Staged means finished"): every
  reading settled, every ledger row closed, no placeholder, and no OCR
  noise, generated filler or guessed missing passage. The approver
  clicks; they do not proofread. Report unresolved readings and agent
  involvement honestly. A printed conjecture is the edition's
  apparatus and stays as its note, `^[word?]`.

## Workflow

1. **Read production**, for a batch on a live work:

   ```bash
   python3 -m exscriptor.snapshot <slug> --out <work>/tmp/live.json
   ```

   The whole tree with ids, parents, types, loci, relations and every
   current text. Stored sources come from
   `GET /api/corpus-imports/works/{slug}/guard-context`. Ids change when
   other batches are approved, so read right before building. Done when
   the snapshot is from today and the new sections match its
   `section_type` and titling.

2. **Build** with the pipeline builder (`exscriptor.build` skips unchanged
   stages automatically via `BUILD.json`, so it is also the fast path after
   edits; pass `--force` to rebuild every stage). A hand-written manifest
   skips its checks. An `edit` has no builder: write its operations from the
   snapshot's ids per `../reference/api.md`, "Work modes", and preflight
   checks it.

   ```bash
   python3 -m exscriptor.build <work> --languages la,en --lexicon <lexicon>.json
   ```

   For custom subsets (`--sections`, `--update-work`, `attach_facsimile`),
   call `python3 -m exscriptor.manifest <work> --mode … --out <work>/manifests/<stem>-v1.json`
   directly; for a translation of a live work, use `python3 -m exscriptor.append_texts`
   (`translation`). Done when the manifest is written.

3. **Check** what the builder cannot ("Checking a manifest"). Done when
   every item there holds.

4. **Send the scans**, for a batch with a facsimile:

   ```bash
   python3 -m exscriptor.upload_scans <work>/manifests/<stem>.json
   ```

   It sends each render the rows name (from `<work>/pages`, or `--pages`)
   and writes its `sha256` into the row; the pages stay private until
   approval. A rebuild drops the hashes, so this runs after the last
   rebuild. Done when every facsimile row has a `sha256`.

5. **Preflight** the exact file:

   ```bash
   python3 -m exscriptor.preflight <work>/manifests/<stem>.json --lexicon <lexicon>.json
   ```

   It writes `<stem>.preflight.json`, bound to the file's sha256. A
   genuinely acceptable finding is waived per finding, with its reason, in
   `<work>/preflight-waivers.json`. Then compare a few random sections word
   by word with the page images: misreads that form valid Latin and broken
   nested italics have passed every gate. Done when the report says passed
   and the file is unchanged since.

6. **Submit:**

   ```bash
   python3 -m exscriptor.submit <work>/manifests/<stem>.json [--supersedes-batch-id <id>] [--after-batch-id <id>]
   ```

   It sends only a file with a passing preflight report for its exact
   bytes, and records the batch in `<work>/staged.jsonl`. Exit 2 means
   staged with a warning: a warning is a defect, so stage a revision. A 400
   carries the staging report: fix the source and rebuild. After a timeout,
   send the same file again with the same flags: same owner, slug, payload
   and predecessor is a retry, not a second batch. Done when the batch is
   pending without a warning.

   It also refuses when the exscriptor it imports is not merged code: a
   clone with changes, or not at origin's main. When that clone is another
   session's, follow the refusal's commands to stage from a pinned
   checkout, running preflight and submit with the same `PYTHONPATH`: the
   report records the code that wrote it.

7. **Report** the batch id, slug, status, the counts in
   `validation_report.works`, and what you verified. Done when nothing in
   the report asks the approver to check content.

After approval, `python3 -m exscriptor.batch_status <work> --batch <id> --require approved`
exits 0. Draw lessons from approved batches only.

## Checking a manifest

- **Sources:** each has a URL, licence, rights basis and attribution, with
  real evidence; a temporary signed scan URL is no provenance. A live
  source is named by its `source_key` and left undeclared, or copied byte
  for byte from guard-context: a reused key with any field different is
  refused. A new source gets a fresh key.
- **Authors:** an existing author by `author_slug`; a new one in `authors`
  with supported birth and death years. An author you cannot establish
  goes to the human.
- **Multi-volume series (`work_series`):** query `GET /api/authors/{slug}`
  before staging a `create` work. A volume of a multi-volume edition attaches to
  an existing series via `series_slug`, or declares a new series in top-level
  `work_series` (linked via `series_key`), with `part_title` and
  `catalogue_position`. A genuinely single-volume work sets `standalone: true`
  when the author already owns a series or the title could look multi-volume.
  Preflight's `work-series` gate, `exscriptor.submit`, and the server's staging
  report all flag ungrouped multi-volume works.
- **The hierarchy is the printed contents'**, as a flat section list with
  `parent_key` (inside the manifest) or `parent_path` (a live parent).
  Sections follow list order after the existing ones.
- **A reference to any work in the library is a link**, in every batch,
  unasked: `[[display|canonical-key:locus]]`. Before building, list the
  works the text cites, look each up in the library's catalogue, read the
  target's `canonical_key` and outline, and link every citation whose locus
  resolves, in the original and in each translation (`parity` counts links
  per section). This covers the commented or answered text, the author's
  other works, the authorities (Aristotle, Augustine, Thomas) and the work's
  own cross-references. Plain text only for a work the library lacks or a
  locus its outline lacks: never a guessed target.
  - The display is the print's words; the target is the passage meant. Where
    a medieval reference and the outline number differently (book II of *De
    anima* against the modern III), link what a scholar's translation
    identifies, or the book alone, or nothing.
  - A citation governed by another author's name (`Caietan. in hoc art.`,
    `Commentator super III de Anima`) is that author's reference, not a
    link to the text he comments on.
  - Keep the table of citations in the work dir (rows of words, occurrence
    and target, applied by the edition rule), so a rebuild links again.
- **The builders link what a rule can settle** (`build`, `manifest`,
  `append_texts`), wherever every language of the section prints it, and
  preflight names the command for any other manifest:
  - Scripture (gate `scripture`), the chapter in one language and the verse
    in another included;
  - the works in `exscriptor.citations` (gate `library`): the *Summa
    theologiae* cited with its part (« 1. p. q. 19. art. 4 », "I-II, q. 6,
    a. 7"), the *Contra Gentiles*, Augustine, Aristotle, Anselm, Dionysius,
    Boethius. `python3 -m exscriptor.citations find "<a sentence>"` shows
    what it links.

  What is left to you is what only the work knows: a question and article
  with no part (« quaestione 14, articulo 11 » in a work that follows the
  Prima Pars), the work's own cross-references, a work the finder has no row
  for. Those go in the work's table. When the finder links a citation
  wrongly, waive nothing: report the sentence (`incidents add`), so the
  guard lands in `citations.py` with a test. A library work the corpus
  cites often gets a row in its `TITLES` and
  `python3 -m exscriptor.citations index`.
- **Commentary works**: a fully qualified `commented_locus` and a
  `commentary_on` relation in every batch, the commentator's words only
  (`../reference/api.md`, "Commentary works").
- **Footnotes** are inline `^[…]` and never nested; an editor's note about
  a footnote goes at its end in plain brackets. Counts match across
  languages, in order, the one extra allowed being a note that begins
  "Editor's note"; count `^[` starts.
- **Translations** have passed `paragraph-alignment`: equal block counts do
  not prove alignment, and the platform only warns on a count mismatch.
  Where the source hard-wraps so that a line starts with a numbered
  citation, the translation keeps the same line start, or the parser folds
  list items and the counts diverge.
- **Titles:** the reader prints each section as `<Type> <numeral>: <title>`
  ("Liber II: De attributis moralibus") and shows the author beside the
  work, so a title is only what follows the label, in every language:
  "De attributis moralibus", "The Moral Attributes", never "Liber secundus.
  De attributis…" or "Book Two. The…"; a title that is only its label
  ("Sectio I", "Prologus") keeps it and sets `show_section_label: false`.
  The work's title leaves out the author ("Ius naturae generale", never
  "Theodor Meyer, Ius naturae generale"). Every section has a nonblank
  `title_translations[lang]` for each language staged. A title is written
  in the handbook's capitals, never the print's ("De fide", not "DE
  FIDE"), and holds words alone: italics as `*…*`, no bold, note, link or
  placeholder. Preflight's `section-label`, `work-title` and `title-form`
  refuse the rest, in every batch, edits included.
- **One job, one `create`:** a work digitized and translated in one job
  goes up with both languages. The append that completes a work may carry
  `update_work {expected, set}`.

## Revisions and order

- **A pending batch is corrected by a revision:** `<stem>-v2.json`, whose
  batch slug the builder takes from the file's version (`append_texts`
  takes it as `--batch-slug`), and `--supersedes-batch-id`. Same work slugs,
  same owner; approving the tip rejects its pending ancestors. A slug is
  spent even by a refused batch.
- **Two pending batches on one work** are approved in dependency order: a
  Latin correction before the translation built on it. A translation
  follows the corrected Latin, never a defective live one. Stage the later
  one with `--after-batch-id <the earlier batch>`; without it `submit`
  refuses a second pending batch of ours on a work (the listing shows only
  batches staged with our owner's keys), since nobody ordered the two.
  If it warns that it could not check for one (the platform's listing was
  unreachable or unreadable) and then stages, the batch is unchecked: look at the work's
  pending batches yourself before reporting.
  The platform does not hold the order: name the batch to approve first in
  the later batch's summary, where the approver reads it.
- **Each screen runs before staging:** a defect found while the batch is
  pending costs a round trip through the approver.
- **A print artifact or own-line machine note** is removed with its whole
  line, never part of it.
