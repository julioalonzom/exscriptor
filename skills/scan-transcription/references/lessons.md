# Reading lessons: accumulated experience

What the Vetera Novis corpus learned by shipping the mistake. Load the
section you need; the contract is `../SKILL.md`.

## The OCR-only workflow

1. **Scope and acquire** — as in `../SKILL.md`, steps 1–2: find the next
   untranscribed section in the source TOC, download the scan, map printed
   pages → PDF pages (`pdftotext` + count form feeds). Record the edition and
   source URL for provenance.
2. **Extract the structure map from the TOC FIRST (mandatory)** — pull the
   work's index out of the scan's front matter (`pdftotext -layout` the TOC
   pages) BEFORE any rendering or cleanup, and write `structure.json` as
   `reconnaissance` §3 says.
3. **Render pages**: `pdftoppm -jpeg -r 200 -f <a> -l <b>` (`../SKILL.md`,
   step 2).
4. **OCR pass** — any engine that writes `{filename: text}` JSON:
   `python3 -m exscriptor.shared ocr <pages> --out ocr.json --engine tesseract`,
   or macOS Vision (`pip install 'exscriptor[vision]'`).
   Completion: every page in the JSON; per-page word-count ratio vs the
   embedded text layer between 0.9 and 1.1 (a page under 0.85 has dropped
   text — re-render/retry it).
5. **Write the per-work cleanup instructions** — the LLM pass runs on this
   file alone, so it must be complete. It quotes the page-file contract
   (`diplomatic-transcription` §§2–6) and says the cleanup corrects
   reader and OCR errors to the PRINT and never normalizes: the output is a
   diplomatic page file, and `expand` normalizes it later. Must contain,
   at minimum: the edition/provenance block and the exact structure map from
   step 2; the footnote rules (mapping, inlining, per-page keys), and that
   inline citations and `N)` points stay inline (below); the work's `FORMATTING.md` mapping; a word-count quality bar computed
   from the ACTUAL OCR output; the required end-of-run report.
6. **LLM cleanup pass** — delegate to a subagent (or do it yourself); it
   reads the instructions + raw OCR text files ONLY. Its responsibilities,
   in priority order: **(a) section nesting**; **(b) footnotes** — extract page-end
   blocks, map mangled markers to body references, inline as `^[N. text]` at
   the reference; **(c) text cleanup**.
   **The pass is page-by-page by design** — per-page files, per-page
   numbering — so cross-page problems are NOT its job: it flags them.
   The pass-2/pass-3 contract:
   - a note block at the page's bottom whose reference marker is NOT on this
     page (reference on the next page), or a body marker with no note block
     on this page → do NOT guess; leave the note where the print set it and
     describe it in the page file's notes comment;
   - a note CONTINUING across a page break (first half ends without a
     terminal period) → `diplomatic-transcription` §2;
   - within its page: unkeyed bottom block starting with a capital that reads
     as a complete citation = dropped-key note (keep it, attach trailing
     citation lines); key line with no text = phantom, drop; unkeyed block
     starting lowercase = continuation (`diplomatic-transcription` §2), never
     emit as body text or a fresh note.
   **Output is per-page files, written immediately** (`../SKILL.md`, step
   3): never attempt one big write (a single whole-section generation
   truncates — measured twice, no output). Each page file ends with a `<!-- notes: … -->` comment recording
   Greek restorations, ambiguous footnote resolutions and uncertain readings
   — nothing about a page may exist only in the model's reply.
7. **Assemble + review (third pass, the orchestrator)** — bounded work
   regardless of book length; do NOT read whole pages:
   - run the shared assembler (`python3 -m exscriptor.assemble`).
   - two-witness diff: `exscriptor.omission`, `exscriptor.coverage`
     (`transcription-qa`, "The screens").
   - footnote checks: each note's text present in the raw OCR as a page-bottom note (no invented
     notes, and no bare citation or `N)` body point hoisted into one); **split-note
     scan**: any page whose last footnote lacks a terminal period must have
     its continuation fused on the next page; conversely every unkeyed bottom
     block must be explainable as a dropped-key note or a fused continuation.
   - read the pages the diff cannot settle (Greek sites, ambiguous footnote
     keys) against the raw OCR / embedded layer, not from plausibility.
   **Production shape: pass 3 is also delegated.** The
   orchestrator only commissions subagents and stages the manifest; the
   pass-3 subagent runs the assembler, reads seam lines and dangling flags,
   fixes cross-page notes, and reports the seam-gate result — the
   orchestrator reviews the report, not the text. Keeps orchestrator context
   bounded regardless of book length.
8. **QA** per `transcription-qa` (an independent critic, then
   adjudication on the page). Nobody reviews after it.
9. **Ingest** via `corpus-import`; facsimile pages come from the same
   renders. Staging mechanics live in `corpus-import`, not here.

## Worked method — auditing one word's italic state per occurrence

1. **Word boxes from the scan's own text layer**, so the crop is exact:
   `pdftotext -bbox -f N -l N raw/<scan>.pdf out.xml` gives each word's box in
   PDF points; scale by `rendered_width / page_width` to map onto the 300-dpi
   render. (The local OCR witness can supply boxes where the PDF has no text
   layer.)
2. **Do NOT trust an automated weight/slant measure.** Two were tried on a
   145-occurrence, eye-adjudicated sample and both were wrong in both
   directions: a centroid-slant measure reads ~0 for round words in either
   face, and an ink-density ratio (occurrence vs the other words on its line)
   inverted true italics on some pages and called italic sites roman on others
   — a neighbouring italic run drags that line's median down. Such a measure
   may propose candidates; it must never decide one.
3. **Triage semantically instead.** A learned-term edition italicizes a term by
   SENSE, not by page: in the sampled edition `esse` is italic in substantive /
   technical phrases (*in esse intelligibili, entitativo, naturali,
   repræsentativo, cognoscitivo, intellectivo*, *esse existentiæ*, *suum esse*)
   and roman as the ordinary copula — even inside an otherwise-italic
   quotation. So triage on the phrase: a technical-phrase occurrence left bare,
   or a copular occurrence marked, is a candidate. This beats the pixel
   measures by a wide margin and costs nothing.
4. **The span criterion — get this right or you will over-count 3×.** An
   occurrence counts as rendered italic when it is wrapped *or when it sits
   inside a larger `*…*` span* (a quotation rendered italic). In the sample,
   6 of 8 "dropped" flags were occurrences the file already rendered italic via
   their enclosing span. Parse span state by walking the text and toggling on
   each single asterisk (skipping `**` heading markers); never by counting
   markers or by regex-matching pairs.
5. **Confirm every candidate by eye** on a labeled montage: crop each
   occurrence with its line-neighbours, stack them, label with the index only
   — never the measurement's guess, which biases the reader. One montage per
   page = one vision call.
6. **Never edit on triage evidence.** Patch only for occurrences the print
   confirmed, and record the repair in that page's own notes trailer (what was
   wrong, how many sites, what evidence).
7. **Calibration baseline** (measured, 16 pages / 145 occurrences, two
   independent checkers, both directions counted): 3 genuine mismatches = 2.1%
   (2 dropped italics, 1 added). Use that to size a repair pass instead of
   assuming a whole-work rewrite is needed.

## Provider-route transferable lessons

- **Copyright refusal reads as fluent success.** A modern typesetting of a
  public-domain text occasionally returns an English summary in place of
  the transcription — locally fluent prose where text should be, which no
  OCR screen flags as a reading error. Gate on the way in
  (refusal-phrase check plus function-word density on any page-length
  reply) and never let it reach a file.
- **A provider-side refusal returns nothing usable.** Retried pages
  sometimes clear, but some pages refuse on every retry and geometry — the
  trigger is the *request*, not the page (a short prompt answered where
  the full page prompt was refused). **Do not grind: retry a refused page
  once, then hand it to a different provider's reader and move
  on.** A refusal is a property of the provider, not the page.
- **Token degeneration is found only by the multi-witness vote.** Junk
  tokens with plausible local shape substituted for dozens of different
  real words (plus one leak of the *task* into the text) survive any
  single-pass read — do not detect by word shape or repetition counts
  (both mislead); the vote finds it. A page that needs several attempts
  gets them; retry until one is clean rather than patch.
- **Looping** is the 8-gram / word-count-vs-OCR sweep (`../SKILL.md`, "Read").

## Pitfalls

- **`tesseract` cannot read files under /tmp on some macOS hosts** (leptonica
  "failed to open locally with tail …" / "image file not found" on a PNG that is
  provably valid; pdftoppm writes there fine). Use either
  `pdftoppm … -png "$PDF" | tesseract stdin stdout -l lat --psm 3`, or render into
  a directory under your home and point tesseract at that. `lat` traineddata is
  installed; tesseract is the THIRD witness, after our transcription and the
  scan's embedded OCR (`pdftotext`).
- **After the last Thomas block on a page, expect the commentator — never
  assume Thomas runs to the foot.** The measured failure: a page ending
  ARTICULUS + question + ST, where the print's bottom column holds the
  commentator's opening lines, mis-zoned as Thomas and omitted — leaving
  the next page opening lowercase mid-sentence. Rule: a page whose file ends in a dropped zone and
  whose next page opens lowercase is a ZONE suspect, not a seam join —
  re-examine the previous page's tail for a voice flip before joining.
  Corollary: the work's LAST page has no next page to raise the alarm, so
  its tail is always verified against the scan by hand.
- **In a commentary edition, the edition's own verdicts on the commented text
  belong to the commentator.** Lines like `Conclusio est affirmativa.` /
  `negativa.` that close an article — and any summary remark the edition attaches
  to it — sit OUTSIDE the exclusion zone and are published, while the commented
  author's article text inside it is not. State this in the brief explicitly:
  an agent that infers it is right by luck, and one that guesses the other way
  silently deletes the commentator or republishes the commented work.
- **A vision reader on a two-column print: two full-width bands per page, not a crop
  per column.** Vision subagents asked for accuracy will invent a
  band-crop-per-column workflow on their own; it reads correctly and makes each
  page several vision calls, so the session budget — not the page count — sets
  the wave size. But the opposite instruction is also wrong: a WHOLE page handed
  to the reader is downscaled ~4×, and on small-type prints the whole-page read
  comes back materially wrong (measured: a paraphrase with invented clauses,
  invisible to word-level screens because it still reads as fluent Latin).
  **Two full-width half-page bands per page (~2 vision calls) is the measured
  sweet spot** — ≈1.2 min/page/agent at 300 dpi. State the band geometry in the
  brief, add a targeted crop only where bands and the OCR witness disagree, and
  size waves by that budget. Expect early files to land out of order (agents
  read ahead, write each page as they finish).
- **A paragraph that runs across a COLUMN seam is one paragraph, judged by the
  indent.** In a two-column print the continuation stands flush left at the top
  of the next column; a genuinely new paragraph there is indented or opens with
  a numbered run-in. Transcribers split these (pp. 23, 24 of one volume), which
  the paragraph-seam gate catches as PAIR-SEAM/LOWER-START and refuses to stage
  — and which reads perfectly while being wrong. Same class as a page seam, and
  it needs the same explicit rule in the brief.
- **A vision reader's page file can end mid-column with a clean-looking report.**
  The first/last-words reply describes what the agent wrote, not what the
  page holds — one agent dropped an entire right column and reported a
  hyphen join into text it never transcribed (the word-count band:
  `../SKILL.md`, step 3). Never patch a page file before its delegation unit
  reports complete — a still-writing subagent silently reverts or
  interleaves adjudication edits.

## Pipeline rules (learned by breaking them, 2026-08)

About the code around the reading, where a batch dies quietly:

- **Read one variable from a credentials file, never source it**, and
  never print a value.
- **Probe the thinking knob in both spellings, per model, before a paid
  batch.** A `thinkingLevel: "low"` setting on one dense-17th-c.
  transcription job still billed 12–28K thought tokens/page at output
  rate ≈ 10× the cost of everything else combined; `thinkingLevel:
  "minimal"` was hard-rejected for that model (400 INVALID_ARGUMENT)
  while `thinkingBudget: 0` was accepted. Probe one real page per
  configuration and measure cost AND quality before batching — reasoning
  buys ~nothing for verbatim transcription (measured ~$0.003/page vs
  ~$0.026 with the knob ineffective).
- **Screen every page file for task/prompt leakage on the way in.** Vision
  models under instruction-heavy prompts leak the prompt or their own
  reasoning into the output (one run: 35/90 files carried prompt phrasing,
  one carried the prompt text wholesale). Gate the way in — refusal-phrase
  check plus a small set of prompt-word greps on each response before it
  becomes a file; a leaked page is re-read, not patched.
- **300 dpi is not a legibility guarantee on a scan with a varying page
  box.** Leaves whose PDF page box shrinks render via `pdftoppm` as
  25–95 px-wide thumbnails a reader refuses or paraphrases. Fix: extract
  the JPX image layer (`pdfimages -png`) and polarity-invert over the
  COLOR layer (the smask is the wrong witness) — restores ~2500×4100
  legibility. Pre-check rendered page width before submitting a batch.
- **Price a route by the scarce resource, not the invoice** — the reader
  spending session budget also starves the orchestrator; cheap API calls
  beat dead subagents. Cost dimension is per-job (credits vs session
  budget); the person paying decides, and no spend route opens at all
  unless they opened it for this job.
- **A small benchmark measures capability, not rate** — guards must live
  in the production path, not only the benchmark (a truncation-at-20%
  failure escaped because the guard tested only categorically-wrong
  responses while the quantitative check sat twenty lines away in the
  benchmark). State whether a benchmark buys structural or statistical
  coverage; different sample designs.
- **A stated property of the source is a check waiting to be written** —
  falsify README claims with one grep (a "j→i is a no-op here" claim died
  to one OCR-layer grep revealing over a thousand unmodernized tokens
  against dozens of already-published modernizations — consistent
  modernization is invisible to every witness-agreement screen).
- **When a constant moves into a module, grep for the copies it
  replaced** — extracting a computed table does not remove the hand
  copies (one file kept its own alternation below the import; articles
  past its range lost all markers in production).
- **An unreadable-reading marker in a note block usually accuses the
  transcriber, not the page** — look for the spurious marker (apparatus
  letter as asterisk, merged margin notes, margin asterisk double-read
  as body marker) before rendering a crop.
- **When you fix a parsing bug, grep its shape in every sibling parser**
  — zone parsing must carry an **ordered list of (label, body)**, never a
  dict (a dict keyed by label silently dropped a repeated zone; a later
  prompt change armed the dormant copy in a sibling file).
- **A prompt change is a change to every route that imports the prompt**
  — re-read one known page per route afterwards and diff.
- **Deterministic cleanup must be a fixed point on everything already
  promoted** (one-line whole-corpus run).
- **Diff production against a fresh assembly, every round** (same screen
  as the fifth screen — stated once there). **Where a pipeline writes to
  two places, check their difference** — back-port corrections as a
  program, by the same table, or the two part again.
- **Folding is for matching, never for writing** — splice the *original
  surface* and re-check alignment on it (a folded-key back-port wrote
  folded tokens back and corrupted case, numeral script, punctuation).
- **Do not tabulate the first N of an infinite sequence — compute it**
  (three hand ordinal tables each ran out one division early; derive
  genuine data-mappings from the source, e.g. the scan's OCR layer).
- **A cluster of one-off spellings on one page is a structural fault**
  (unjoined line-break hyphens), not misreadings — read the cluster
  before correcting any member (word-count ratio cannot see it).
- **An in-tolerance ratio is not soundness** — systematic token
  substitution preserves word count (0.956 with ~20 substitutions/page);
  only the witness arbitration found it. **Swap in the other witness for
  that page**, never patch instances one by one.
- **`1` vs `I` is unarbitrable as a reading, not as evidence** — the OCR
  layer reports letter-vs-digit reliably; combined with edition habit
  that settles it.

## Known catches

- The scan corrects the corpus: adjudication finds errors in hand-checked
  production text — report them; don't silently edit prod.
- Anti-classicizing instructions overshoot into **hyper-archaizing**
  (invented archaic forms) — state "copy what is there"; inventing
  archaic forms is the same error mirrored.
- **A division ends at a sentence, not a page** — bound sections by a
  SENTENCE from the text; running heads lie (one head read two divisions
  ahead while the text continued); confirm a division's end by checking
  the next page's opening. Later-batch truncation of a boundary removes
  the assembler's anchor (symptom: one section with two articles' words).
- **Crop anchoring: `sips -c` crops about the CENTRE**; `pdftoppm -x -y`
  takes a plain top-left origin and is safer. A mis-anchored crop yields
  plausible prose full of holes rather than failing outright.
- Glob-check before paid runs; zero-pad chunk numbers; spread-splitter
  drift (`../SKILL.md`, step 2, "Renders").

#### Pitfall — an edition can alternate a device per occurrence

Do not infer a page's formatting from its neighbours or from a count. One
edition here sets the technical *esse* ITALIC on some pages and ROMAN on
others, and within one page 7 of 8 occurrences italic and the 8th roman — so a
reader who marks none can be right on one page and wrong on the next, and no
majority/count heuristic decides it. Corollaries: (a) a "zero marks" page is
not evidence of a dropped device, it is a page to audit; (b) a page-level
"everything italic" habit is equally suspect; (c) the same test applies to any
device — quoted lemmas, Greek, letterspaced runs, bold.

## Delegation lessons (OCR-only route and subagent waves)

- **Task granularity is the root cause of the reliability gap — size
  delegated pass-2 work ATOMIC, not long.** One section per subagent = one
  bounded write is robust; 30–35-page ranges are 30+ failure points per
  subagent. **A delegation API may reserve its whole output budget up front**
  (one reserved 65 536 tokens per call): a low balance then kills the NEXT
  call with `HTTP 402`; set that API's max output to the real per-call need
  or top up credits before a big wave. Winning shape: chunk
  pass-2 on this route into ≤10–15-page delegations (the transcription
  route's batches are smaller: SKILL.md), each one contiguous range (disjoint
  ranges and per-page writes: SKILL.md), reads batched; a near-end death →
  the orchestrator hand-finishes the missing pages rather than
  re-delegating. Batching the reads keeps a delegation under the platform's
  per-run tool-call cap.
- **Within the subagent budget (SKILL.md), dispatch a wave's agents
  together**, not one after another: sequential waves took about three times
  the wall clock, and per-page writes let finished chunks be checked while the
  rest run.
- **QA concurrently with transcription** — verify and adjudicate the units
  whose delegation has reported complete while other agents still write
  theirs (never a unit still being written: see above); by the time the last
  page lands most of pass 3 is done.
- **Agent Greek reconstructions from garbled OCR are NOT reliable** — when
  BOTH witnesses garble a Greek passage, do not accept the agent's
  reconstruction as final; one cheap-vision-adjudicator call on a tight crop
  (or standard-text restoration with an explicit flag) is the gate. Hebrew
  and Syriac: the adjudicator is unreliable there too (below). Measured: four confidently-wrong restorations in one pilot.
- **The cheap vision adjudicator is unreliable for Hebrew, Syriac, and
  schema-words in scaling systems** — it hallucinated Psalm verses on scan
  crops; restore from the standard text of the quoted passage, confirm only
  the distinct words; where a word stays unsettled, take the editorial
  fallback (best reading + editor's note, ledgered) rather than looping
  adjudication calls.
- **ABBYY-first reconnaissance before rendering** — the embedded text layer
  (`pdftotext`, all pages, even undigitized ones) is the cheapest way to
  scope a region: pin heading pages, find the region's end, and DETECT
  structure the map lacks. Verify structure against the BODY headings, not
  the index (an index can flatten grouping levels).
- **An articulus can be a textless grouping node**: the builder allows
  `texts`-less articuli.
- **Fused continuation text can be TRUNCATED in the page file — verify
  against the raw OCR before fusing** (measured: a page file carried a
  710-char continuation; raw OCR had ~1,300). Re-read the RAW OCR page when
  fusing a flagged continuation.
- **Seam-gate LOWER-START/PAIR-SEAM: classify before fixing** (the indent test is above): duplicate tail,
  same-page split the print runs continuously, abbreviation/Roman-numeral
  terminal, flush-left vs indented continuation, genuine print anomaly →
  keep it, with a seam disposition (`transcription-qa`); zero unclassified
  violations.
- **latin1 raw quirk** — raw files can be Latin-1: read via `iconv`; the
  German open-quote „ renders as `â` in that decoding — don't "fix" it.
- **read_file truncation** — display can cut a page's LAST lines; before
  declaring a final note missing, verify with `tail`/`wc -l` on the raw file.
- **Transcript silence ≠ stall** — diagnose by page-file count + transcript
  mtime, not the last log line; act only when BOTH freeze for minutes.

## From the OCR-only route's mechanics

### Inline citations and numbered points stay inline

This print genre (19th-c. seminary manuals) puts short source references
INLINE in the body (`Ephes. I, 16. seq.`-shaped) and numbered body points
INLINE too (`Iam vero 1) … 2) …`). Only genuine page-bottom `(N)` notes are
footnotes. A text-pass model will happily "clean up" bare citations and
numbered points into `^[N. …]` markers — mechanically renumbering them and
often dropping the closing `]` so the marker swallows following body text
(one 19th-century manual: 439 spurious markers across 55 sections, published before anyone noticed).
RULES:
- The cleanup brief must state the distinction EXPLICITLY: short citations
  and `N)`/`N°` numbered points stay inline exactly as printed; only
  page-bottom notes become `^[N. …]`.
- A reference may be made a link only as `corpus-import` says (citation links).
- A hoist (step 7's footnote check) goes back inline. If the print has NO
  page-bottom notes in a caput, the caput has no footnote but editor's notes.

### Cleanup-brief notes from one modern-print pilot

- **Invisible-marker anchoring** — on scripture-citation-heavy pages a fully
  invisible body marker is the NORM (11 of 24 pages had ≥1). When a note's
  marker is invisible in BOTH engines but the note unambiguously annotates
  one sentence, place it there and document it. NOT a dangling flag —
  dangling is reserved for markers on ANOTHER page. Anchoring two
  marker-less notes back-to-back at one spot is acceptable.
- **Exact footnote-format brief** — state the format, not just the rule, or
  delegates emit bare superscripts with note text stranded in notes comments
  (4 of 5 first-wave pages before the brief was hardened). Quote the
  format from `diplomatic-transcription` §2 and name what it forbids.

### Scaling a pilot to a whole work

Learned extending a one-division pilot to three. **Every
failure below produced text that read perfectly and was wrong**, none
could occur in a single-division run, each fixed structurally:

- **An invented sentinel is the one the reader drops** (`PARALLELA:`-shaped
  lines go missing ~1 division in 4 — nothing on the page to copy; the
  line reads fine and silently never becomes a link). **Anchor inventions
  by POSITION**, never by the droppable sentinel.
- **A second pass invents at least as often as the first drops** — on
  count disagreements check the *direction* before promoting (here every
  count difference was the second pass hallucinating).
