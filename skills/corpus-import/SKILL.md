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
`../reference/manifest-schema.json`, with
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

Each operation is guarded as `../reference/api.md`, "Work modes", says, and
the batch summary carries the evidence.

A `put_text` that mends an ORIGINAL text (the open Greek of Aristotle beside its Latin, a transcription) says `"role": "transcription"`: without a role the alignment gate takes the language for a translation and asks for a disposition of every pair.

**Staging is a full dry run.** The server applies the batch to production
inside a transaction and rolls it back, so every error approval would raise
comes back now and the batch is refused. A staged batch passes approval
unless production changes in between.

## What may be staged

- **Public-domain or clearly open-licensed text**, with its provenance.
  Licences: `../reference/api.md`, "Licences".
- **Finished text only** (`../README.md`, "Staged means finished"): no
  generated filler or guessed missing passage. Report unresolved readings
  and agent involvement honestly. A printed conjecture is the edition's
  apparatus and stays as its note, `^[word?]`.

## Workflow

1. **Read production**, for a batch on a live work:

   ```bash
   python3 -m exscriptor.snapshot <slug> --out <work>/live.json
   ```

   Stored sources come from
   `GET /api/corpus-imports/works/{slug}/guard-context`. Ids change when
   other batches are approved, so read right before building. Done when
   the snapshot is from today and the new sections match its
   `section_type` and titling.

2. **Build** with `python3 -m exscriptor.build <work>`. An `edit` has no
   builder: write its operations from the snapshot's ids per
   `../reference/api.md`, "Work modes", and preflight checks it.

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

   Done when every facsimile row has a `sha256`.

5. **Preflight** the exact file (`python3 -m exscriptor.preflight`). Any
   batch but an edit needs its independent readings first: the scan spot-check
   or the digital source's collation for original text (`transcription-qa`),
   the critic's sample for every translation (`paragraph-alignment`). A
   genuinely acceptable finding is waived per finding, with its reason, in
   `<work>/preflight-waivers.json`. The `completeness` gate counts every
   language on the live work plus the batch: a section added in one
   language only leaves the others partial, so bring its translation in the
   same batch, or name the companion batch with `--with`. Done when the
   report says passed and the file is unchanged since.

6. **Submit:**

   ```bash
   python3 -m exscriptor.submit <work>/manifests/<stem>.json [--supersedes-batch-id <id>] [--after-batch-id <id>]
   ```

   Done when the batch is pending without a warning.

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
- **The hierarchy is the printed contents'.**
- **A reference to any work in the library is a link**, in every batch,
  unasked: `[[display|canonical-key:locus]]`. Before building, list the
  works the text cites, look each up in the library's catalogue, read the
  target's `canonical_key` and outline, and link every citation whose locus
  resolves, in the original and in each translation. This covers the commented or answered text, the author's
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
  preflight names the command for any other manifest.
  `python3 -m exscriptor.citations find "<a sentence>"` shows what it links.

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
- **Translations** have passed `paragraph-alignment`.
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
  goes up with both languages.

## Revisions and order

- **A pass over many works goes up in a few waves**, not a batch per work: each work's
  manifest passes its own preflight, then `python3 -m exscriptor.wave join` makes the waves
  under the platform's limits (100 s a request, 300 report lines a work, one slug per root
  section) and `python3 -m exscriptor.wave stage` stages them in order. See its docstring.
- **A pending batch is corrected by a revision:** `<stem>-v2.json` and
  `--supersedes-batch-id`. Approving the tip rejects its pending ancestors.
  A slug is spent even by a refused batch.
- **Correcting live Latin sends its translation back to be read, in the same
  batch.** Read the whole sentence of every translation beside each corrected
  word, and correct it where the misreading was translated: of 1,148 places
  corrected in 73 works, about one translation in nine said something else than
  its Latin, several the opposite.
- **Two pending batches on one work** are approved in dependency order: a
  Latin correction before the translation built on it. A translation
  follows the corrected Latin, never a defective live one. Stage the later
  one with `--after-batch-id <the earlier batch>`.
  If it warns that it could not check for one (the platform's listing was
  unreachable or unreadable) and then stages, the batch is unchecked: look at the work's
  pending batches yourself before reporting.
  The platform does not hold the order: name the batch to approve first in
  the later batch's summary, where the approver reads it.
- **A print artifact or own-line machine note** is removed with its whole
  line, never part of it.
