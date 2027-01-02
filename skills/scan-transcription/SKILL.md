---
name: scan-transcription
description: Transcribe page scans into diplomatic page files, then derive the normalized edition with exscriptor (diplomatic → expand → assemble). Use when pages must be read, a partial reading continued, or a reader chosen.
---

# Scan transcription

This skill reads pages. `transcription-qa` checks them afterwards, run by a
different agent.

## Workflow

Start when `reconnaissance` is finished: `SCOUT.md`, `work.json`,
`structure.json`, `FORMATTING.md`, the mark inventory (a print with marks)
and `TRANSCRIBE_INSTRUCTIONS.md` exist, and `work.json` names the reader.

1. **Scope.** For a live work, read where its text stops
   (`../reference/api.md`, the outline) and find the next section in
   `structure.json`. Read the page after the boundary: a division ends at a
   sentence, not at a page. Done when the first and last page of the range
   are named and the range joins the approved text seamlessly.
2. **Renders.** `pdftoppm -jpeg -r 200` with zero-padded names, so
   `pg-010` sorts after `pg-009`. Split a two-page spread at its detected
   gutter (it drifts between ~45% and ~55% of the width). Keep the renders
   (`reconnaissance` §1). Done when `ls pages/` lists exactly the range, checked
   before any run, above all a paid one.
3. **Read.** Dispatch the reader (below) with the brief, one page per read
   request. Every reader writes each page file the moment the page is
   finished and skips a page file that already exists, so a dead batch is
   re-dispatched, not rebuilt; the brief states both halves of that rule.

   **Check each wave before dispatching the next:**
   - every page within a word-count band of its OCR layer (`page_gate`
     checks it only when `work.json` has `source_pdf`; a short page
     has lost text: re-render and re-read it);
   - no loops (an 8-gram repeated far above the page's own count);
   - the wave assembled into scratch:

     ```bash
     python3 -m exscriptor.assemble --pages '<work>/diplomatic/pg-{n:03d}.md' \
         --range <first>-<last read> --structure <work>/structure.json --out-dir <work>/tmp/wave
     ```

   A batch API run lands in `runs/read/`, not in the page files:
   `python3 -m exscriptor.page_gate check <work> --pages <first>-<last> --promote --lexicon <corpus lexicon>`
   promotes each passing page, and lists the
   refused ones with the reason. A refused page is fixed on its scan, in
   `runs/read/`, and the command run again.
   A page the gate reports as withheld twice is read from its scan by a different
   reader than the agent running the job, and the spot-check samples it.

   A slip one reader makes twice goes into the brief for the next wave.
   Done when every page of the range has a page file and the scratch
   assembly reports only `⟦…?⟧` residue, the reader's own flags, which QA
   settles.
4. **Expand.** Derive the edition:

   ```bash
   python3 -m exscriptor.expand run --pages '<work>/diplomatic/*.md' \
       --out-dir <work>/edition --record <work>/expansions.tsv \
       --lexicon <lexicon>.json --decisions <work>/decisions.tsv \
       --allow-file <work>/orthography-allow.txt \
       [--table <work>/abbreviations.tsv] [--keep-uv] [--paragraphs <work>/paragraphs.json]
   ```

   - `--table` when `work.json` `page_files.print` is `old` (the print has
     abbreviation marks).
   - The lexicon: `python3 -m exscriptor.lexicon build '<texts>' --out
     <lexicon>.json` over adjudicated Latin, best the published corpus
     (`../reference/api.md`), always **without the work being read**, whose
     misreads would otherwise become vocabulary.

   The editor pass answers `pending.tsv` and `long-s.tsv` in `decisions.tsv`
   (`transcription-qa`, "The editor pass"), and `expand` runs again.
   The order the run applies its rules in, and why:
   `../reference/house-style.md`, "Normalization". Done when both files are
   empty; `python3 -m exscriptor.status <work>` refuses to go further
   before.
5. **QA-1**: `transcription-qa`, by a different agent.
6. **Assemble** the edition with the shared assembler:

   ```bash
   python3 -m exscriptor.assemble --pages '<work>/edition/pg-{n:03d}.md' \
       --range 17-85 --structure <work>/structure.json --out-dir <work>/assembled \
       [--drop-layer THOMAS] [--seam-duplets]
   ```

   It refuses on any seam, note-continuation,
   structure or residue defect; the fix for each is in the page file, then
   `expand`. Done when it exits 0.

   From here on, one command rebuilds everything forward:
   `python3 -m exscriptor.build <work> [--screen "<platform screen command>"]`
   (it takes the dropped layers from `work.json` `drop_layers`, and passes
   neither `--seam-duplets` nor `--keep`); after any fix to a page file, run
   it again.
7. Hand over to `translation`, or to `corpus-import` for a Latin-only batch.

## The reader

`work.json` (`"reader"`) names it; reconnaissance chose it on two or three
hand-adjudicated sample pages. The run keeps that reader to the end; a
stall is fixed with fewer agents, backoff and skip-if-exists.

- **Vision subagents in your own harness**, the default: batches of ~8
  pages per subagent against `TRANSCRIBE_INSTRUCTIONS.md`. Keep each vision
  prompt to one short question: on one scouting run every failure was a
  timeout that tracked prompt *length*, not image size (seven words
  answered in 4 s where twelve words, the same minute, timed out).
- **A page-reading model you run yourself** (a fine-tuned small vision
  model, such as the house's public `julioalonzom/lector-4b-v2` on Hugging
  Face): its errors are fluent rather than garbled, and it can skip a passage
  at a heading or a column foot. **Always ask it for token
  log-probabilities** (vLLM: `"logprobs": true`, at no cost in time) and keep
  each word's lowest: the corrector looks at the least certain words on the
  page first, about 5% of the body's and 20% of the notes'. On 496 pages of a
  1916 print the least certain 5% of body words held 76% of the body's errors,
  and 10% of the notes' words 47% of theirs. The rest are confident (a
  spelling silently normalized, one real word for another, lookalike figures)
  or have no score at all (a skipped line, note or marginal number). So also
  collate the draft against the scan's text layer for omissions and check
  that note and section numbers run in sequence. Corrections go *to the
  print*, normalizing nothing. A page it flags as looped or truncated goes to
  another reader.
- **A paid batch vision API**, when the person paying has authorized that
  route for this job after reconnaissance quoted pages × price
  (`../README.md`, "Money"). A key in the environment is not
  authorization, and neither is a funded balance or the size of the run.
  If credits run out mid-run, stop and report.
### One read per page; the OCR layer is not a witness by default

Measured, not assumed (the end-to-end benchmark of 2026-11-23: five
scan-verified slices, 14,153 words, old print, modern print and the
two-zone Leonine). Against one high-resolution vision read of each page
followed by the deterministic screens:

- full-text OCR collation with vision reads of its sites cost 2.7-3.7x
  more and matched or lost accuracy (95% of its sites escalated anyway);
- a second full read, adjudicating the disagreements, was the most
  expensive arm and the least accurate (two diplomatic reads disagree
  constantly on trivia);
- a reader asked to normalize directly made 57-66 u/v errors where
  diplomatic + `expand` made 1;
- `medium` resolution saved ~5% and lost accuracy everywhere.

So the route is: one diplomatic read per page at high resolution, then
`page_gate`, `expand` (`pending.tsv`, `long-s.tsv`), `lexicon oov`,
`seams` and `preflight`. A page that fails several screens is read again
whole, not patched. On 2026-12-05 the OCR omission screen was run on two
vision-read works: its flags were nearly all OCR noise.

The OCR layer earns a place in three cases only:

- on a modern print with a clean layer it may be **the reader**, with a
  text-only cleanup (`references/lessons.md`, "The OCR-only workflow");
- a reader that can skip a column (a fine-tuned small model such as
  lector) is checked for omissions against it (`exscriptor.omission`);
- a **free, zero-noise witness** (a hand-keyed text of the same edition,
  such as Corpus Thomisticum for the Leonine St Thomas) is collated.

Reopen this only with a new benchmark run, never on intuition. Where a
page does get a second reader, the two must be independent (different
vendors or architectures): two readers of one family, or a run guided by
its own earlier draft, share their errors. On a hard old print (Madrid
1639), two readings by one model agreed on wrong words; a stronger model's
reading differed from them with another real word in 100 places, and the
page proved it right in about half. Such places are settled on the page,
never by majority.

Before dispatching a vision reader, run `pdffonts` (`reconnaissance` §1).
A layer can be exact on typography and corrupt on the words.

## Why witnesses, and why two layers

The dangerous failures are fluent, and structure beats instruction:
`transcription-qa`, "Why it works this way". For reading in particular:

- **A five-page benchmark does not predict sixty pages.** It measures
  per-word accuracy; the failures above are per-page events. Benchmark to
  choose a reader, then screen every page.
- **Readers copy; `expand` normalizes.** Asked to transcribe and normalize
  at once, a reader makes more mistakes (stating "j → i" in the prompt
  measurably lowered accuracy), and a normalized reading is unverifiable:
  with the print's record gone, nothing can tell a house rule from a
  misreading. So normalization lives in `expand` and `decisions.tsv` only.

## Formatting fidelity

Italics mark lemmas, terms and titles; bold marks headings. A transcription
with the right words and the wrong devices is unfinished.

1. The work's `FORMATTING.md` defines the mapping; the reader applies it.
2. The page's notes record the device decisions taken on that page.
3. QA audits formatting per occurrence before staging. An edition can
   alternate a device from one occurrence to the next, so neither a
   neighbouring page nor a count settles it (`references/lessons.md`,
   "Worked method").

## Text the edition prints but you do not publish

A commentary edition usually prints the commented text too; publish only
the commentator (with a `commented_locus`). The failure republishes someone
else's text under this author's name, and no spelling screen flags it.
Exclude **structurally**: find the edition's layout invariant (for
instance, everything above the anchor heading is the commented text),
transcribe that zone inside a layer (`diplomatic-transcription` §1), and
let `assemble --drop-layer` drop it. A marker
the reader emits is no evidence: one page emitted the omission marker and
then transcribed the excluded text anyway. A leading span one reading has
and the other lacks is the signature. The edition's own words inside a
dropped zone (its verdict line on an article) are kept with `--keep REGEX`.

## Subagent budget

Start with 3 subagents; when one dies or throttles, drop to 2, then 1 with
backoff, and raise again only after a batch survives. Within a usage
window, dispatch the next wave at about half the last successful width.
Parallel agents get disjoint page ranges. A subagent's background jobs die
with its session, so bulk mechanical work (rendering, OCR) runs in the
parent.

## References

- `references/lessons.md`: the OCR-only workflow, the formatting-audit
  worked method, provider lessons, known catches, delegation lessons,
  scaling a pilot to a whole work. Load the section you need.
- The work's README: read it before starting or resuming; record what you
  learn there.
