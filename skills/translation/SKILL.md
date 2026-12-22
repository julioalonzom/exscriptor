---
name: translation
description: Translate scholastic Latin into a faithful, paragraph-aligned text (English by default), from a verified local assembly or from the live text, with the translator as the Latin's second reader. Use when a work or a live work's sections need a translation, or an existing draft must be brought up to rebuilt Latin.
---

# Translation

Produce the best scholarly translation you can: precise, faithful to the
argument and to the register of the source, with full prose in every block. A
summary, a "concise rendering" or a `[Block N: …]` placeholder is a failed
block, whatever the size of the run. Nobody retranslates after you: the
editor who approves does not proofread (`../README.md`, "Staged means
finished").

## Before you start

- Read the work's README and `corpus-import`.
- **The Latin is fixed while you translate.** A doubt about it goes to the
  ledger (step 4). If the live Latin diverges from the print, its correction
  goes first (step 8; `corpus-import`, "Revisions and order").
- **Existing translations are comparators**, not ground truth. A
  translation's rights are verified on their own, apart from the source
  edition's.
- **The translators are subagents on your own harness's model.** An API
  route runs only when the person paying authorized it for this job.

## A scholar's published translation

When the editor attaches a scholar's own published translation to a work (its
rights settled in `reconnaissance`), the translation keeps its paragraphs and
the Latin is set in them: the translator's paragraph breaks, paragraph numbers
and subheadings. Do not re-cut it to the print's paragraphs, and do not
publish it as a separate work.

- The page files stay as printed. The translator's structure is applied at
  assembly by the work's `edition_rules.py` (`"edition_rules"` in
  `work.json`), from a file listing, per section, each paragraph's opening
  words and each subheading in the source language.
- Subheadings are `### ` blocks in both languages, paragraph numbers lead the
  block in both. An editor's note on the first numbered paragraph says they
  are the translator's and not in the print; the translation mirrors it.
- **Never reword it, not even where it is wrong**: the translation is the
  translator's own work, given as printed, its mistakes included. Parse it from
  its published file by script. Only the copy is set right against the print
  (a word split at a line end, a page header in the text). What seems wrong
  goes in a list for the translator, never into the text.
- Where the translator breaks a paragraph inside a Latin sentence, break the
  Latin there and waive the two `seams` findings with that reason.
- Preflight refuses a translation until an independent critic has passed its
  sample (`paragraph-alignment`, "Semantic translation spot-check").
- `paragraph-alignment` and preflight then run as for any translation. A
  reference the translator added (« text 18 », a year) is waived as his.

## Which Latin

- **From scratch** (nothing live): the verified local assembly in
  `<work>/assembled/`.
- **Translate-only** (the Latin is live): snapshot it,
  `python3 -m exscriptor.snapshot <slug> --out <work>/live.json`, because
  imports may have re-split blocks. Translate from the snapshot, one
  `<section_id>.md` per section, and take a fresh snapshot right before
  building; re-translate any section whose Latin changed. The batch is
  `python3 -m exscriptor.append_texts` (`--help`).
- **Correcting a live translation** is an `edit` batch (`corpus-import`,
  "The modes"). Read its source record first: only a translation made for this
  library is corrected. One published elsewhere, or shown by its translator's
  permission, is never reworded (above).

## Workflow

1. **Glossary.** Extract the work's terminology pairs, the ones a translator
   will collapse (immanence vs passage verbs, for instance; the printed
   index helps). For a new author, pilot one ordinary section and one hard
   section first, complete blocks only. Done when the glossary is a file the
   briefs quote.

2. **Partition** into units for independent subagents: ≤80 blocks / ≤50k
   characters per unit, file writes ≤10KB per task. `inflight.json` lists
   assigned units, each to one worker, and every wave has a unique tag.
   Where a stale draft of the same text exists, run a fix-pass instead:
   workers see the Latin and the draft and edit the draft in place, gated
   identically; a block whose count no longer matches is translated fresh.
   Done when every unit is assigned once.

3. **Brief.** Children know only the brief, so it carries the whole
   contract, verbatim:
   - count the Latin blocks first, translate one for one, and check the
     counts match before writing;
   - `^[…]` stays at its exact position, its prose translated, its leading
     number and citation abbreviations kept; `[[display|target]]` is carried
     verbatim with only the display text translated; every Scripture
     citation kept with its chapter and verse (« Rom. 5:12 »), since the
     builder links it only where both languages print it;
   - Greek stays; argument markers are translated (*Prob.*→*Proof*,
     *Resp.*→*I answer*, *nego*→*I deny*) with the source's italics;
   - the glossary's terms; the source's breaks, headings, bold, italics,
     lists and numbering exactly; grammatically needed words supplied
     without brackets;
   - a Latin gloss `[*…*]` only where the Latin matters for following the
     argument, never merely because a term is technical, never for ordinary
     words (house style, "Latin glosses");
   - skip a unit whose output file exists, reporting its counts; write the
     file in one go, then report the source and target counts.

4. **Second reader of the Latin.** The translator reads every word and
   ledgers what looks wrong, leaving the Latin as it is: a garbled word,
   missing text, a printer's error, impossible grammar, a dittography, a
   spelling needing normalization, a passage hard to translate. Each worker
   writes a ledger fragment in the `exscriptor.ledger` schema (`unit`,
   `block`, `quoted`, `issue`, `proposed`, `raised_by`, and `category`:
   misreading / omission / addition / transposition for the Latin
   (printer-error when the print itself is wrong, with the note in `final`),
   normalization for spelling (context-dependent u/v, vowel-V, ligatures,
   `&`), translation for a hard passage). Where the Latin looks wrong,
   translate for sense, without brackets. Done when
   the orchestrator has merged every fragment into `<work>/ledger.jsonl`
   and checked that the row counts add up.

5. **Gates on every landed file**, after each wave:
   `python3 -m exscriptor.status <work>` checks block, footnote and link
   parity of every translation against its Latin. Also check: no empty
   block, no embedded block break, exact section coverage. Re-read the
   files and recompute the counts yourself: a "completed" report is not
   evidence. Re-dispatch a truncated unit with full overwrite. Done when
   every landed unit passes, before the next wave starts.

6. **Fidelity check.** After each wave, read a few blocks against their
   Latin for omission, paraphrase and lost emphasis. A wave that loses
   fidelity halves the next wave's units: unit-for-unit discipline degrades
   before the prose does. Done when the sample reads faithfully.

7. **Revision, always.** A second translator, a different agent from the
   drafter and as strong as the strongest available, revises every block
   against its Latin per `references/revise-brief.md`, logging each change
   in `translation-<lang>/revision-log.md`. Drafts that read well still
   misparse hard Latin: on one commentary the revision changed 298 places
   in 19 articles, some reversing the sense. A cheap draft is fine; an
   unrevised draft is not finished.

   One reading finds about three defects in four: two readers given the same
   497 pairs of a manual of moral theology marked 50 and 38, 28 of them the
   same. So a third agent then reads a random sample of 100 revised pairs.
   Where it finds more than two real defects (a changed sense, a lost clause,
   a sentence nobody can parse), every block is read again. Parallel readers
   each work in a folder of their own: two that shared a scratch file name
   read the wrong text. Done when every block has been revised and the sample
   passes.

8. **Adjudication**: `transcription-qa`, QA-2. Collect every confirmed
   Latin correction for a work into one `edit` batch, never one by one,
   each operation traceable to its section, block, scan page and QA
   verdict. Once it is approved, rebuild the affected Latin, revise the
   dependent blocks, and run QA and alignment again before staging the
   translation. Done when every row is closed and every block whose Latin
   changed is re-translated.

9. **Titles.** Translate each section's fixed Latin title, slug-aligned and
   checked by count (An→Whether, Utrum→Whether, Quid sit→What … is,
   De→On; the print's key terms keep their capitals). `De simplicitate Dei` →
   `On the simplicity of God`, in sentence case (`corpus-import`, "Checking
   a manifest"). Done when every included section and parent has a title.

10. **Alignment**, for every batch with a translation:

    ```bash
    python3 -m exscriptor.alignment screen <manifest> --target en --report <work>/alignment/<stem>.json [--source live.json]
    python3 -m exscriptor.alignment show <manifest> --report <work>/alignment/<stem>.json [--source live.json]
    python3 -m exscriptor.alignment dispose <manifest> --report <work>/alignment/<stem>.json --dispositions <read>.json [--source live.json]
    ```

    Method: `paragraph-alignment`. Done when every flagged pair has a
    disposition.

11. **Stage** through `corpus-import`.

## Footnotes, citations, quotation marks

The house style's "Rules that replace judgement"
(`../reference/house-style.md`) hold for translations too: capital numerals
in citations, a block ending on a note keeps the Latin's stop, an editor's
conjecture as the target-language word with « ? », a term under discussion
in italics ("the term *X*").

- **Quotation marks are the target language's** (house style rule 9).
- **Every target `^[…]` matches a source footnote at the same anchor**;
  count `^[` starts, since inner brackets break naive patterns. The one
  extra allowed is a note that begins `Editor's note`.
- **Notes never nest.** A source footnote's closing « [Editor's note: …] »
  is translated in place as the same bracketed tail, and an editor's note
  you add about a footnote goes there too.
- **Only page-bottom notes are footnotes.** A citation hoisted into `^[…]`
  is a Latin defect: it goes to the ledger, and the translation follows the
  corrected Latin.
- **Links are made in the Latin first; translations inherit them.** Latin
  without links gets its citations of live works linked before translating
  (`corpus-import`, "Checking a manifest").

## Subagent budget

Start with 3 subagents; drop to 2, then 1 with backoff, when one dies or
throttles; raise again only after a wave survives (up to about 6, with
larger units) and only while the gates and the fidelity check pass. A worker
can take ~90k Latin characters / ~140 blocks; bundle small units so no slot
goes to a 35-character unit. A large run takes more waves, not an API.

If the subagents fail entirely, the parent translates under the same
contract.

## Pitfalls

- **A brief is fixed once a child reads it.** Re-planning that rewrites
  `briefs/batchNN.md` silently changes a running child's assignment: each
  wave writes new files under its own tag.
- **The Latin file is the count.** Where a brief's count disagrees with the
  Latin file, translate the file as it stands and ledger the discrepancy as
  a structure row.

## References

- `references/revise-brief.md`: the revision pass.
- `references/rubric.md`: what a good translation is.
- `references/manual-translation-pitfalls.md`: when the parent translates.
