# Hard sites: one pipeline, every route

A hard site is a word whose reading the page file cannot settle by itself:
- a form the `misreadings` gate lists (seen once, one letter from a common form);
- a disagreement with a second reader of the pages (a fine-tuned page
  reader, a benchmark's re-read, another transcription).

For a one-word lexicon flag, decide in context when the alternative cannot
reasonably fit the sentence. Record a finding-specific waiver with `reason`
explaining the decision and `context` containing the exact unique Latin passage
in the manifest. If both readings are plausible, inspect the image.

When a site needs an independent reading, read it **blind**, on its own line,
without naming either form; a read that is not blind never enters a readings file.
Most rules below were set on a 1624 two-column print.

## Make the sites with the tools, never by hand

A form looked up by itself lands on its first occurrence on the page, not on
the disputed one. On that print, 5 of 8 hand-made sites read other lines.

```
S=tmp/misreadings      # or tmp/witness-<reader> for a second reader
python3 -m exscriptor.shared misreading-sites manifests/<stem>.preflight.json edition/pg-*.md --out $S/sites.jsonl --columns 2
python3 -m exscriptor.shared witness-sites diplomatic/pg-*.md --witness-dir <witness dir> --out $S/sites.jsonl --columns 2
python3 -m exscriptor.shared ocr <the sites' leaf scans> --out $S/ocr.json --lines $S/lines.json --columns 2 --engine tesseract
python3 -m exscriptor.shared crop $S/sites.jsonl --lines $S/lines.json --image '<scan dir>/{leaf}.jpg' --out-dir $S/crops
```

Use `misreading-sites` or `witness-sites` (one per run dir), then `ocr` and
`crop`. Each site gets a line crop, a 3x zoom of the word, and its whole
`page`.

## The reader

- **Free (default):** vision subagents read each crop
  blind. Ask "transcribe this line", naming neither form.
- **Digits are read against a reference glyph.** A worn print loses
  strokes, and every blind reader then reads the same wrong digit, even at
  1200 dpi. In one 18th-century print the 4 lost its diagonal and read as
  1: fourteen "Sess. 11" were Sess. 14. For a citation digit, send a second
  crop of the same page that has a certain instance of each candidate digit
  (a page number, a numbered paragraph), and ask the reader to match glyphs.
  That reader has seen the candidates, so it is not blind: its read goes in
  the ledger row as the evidence, never in a readings file, which holds
  blind reads only. Preflight cannot see it: when the blind reads still
  give the worn digit, preflight would pass their waiver, so claim none;
  take the unsettled route (below) with the glyph match as the evidence.
- **A tie-breaker reads blind too.** When two reads disagree, the third
  reader gets the crop alone: no adjudicator's note, no proposed reading,
  no earlier verdict. A tie-breaker shown the note keeps it: in one job,
  8 of 11 spot-checked tie-breaks kept notes that the blind read
  contradicted.
- **A paid vision batch**, only when the person paying has authorized it for
  this job. The model is named on the command line; there is no default:
  ```
  python3 -m exscriptor.gemini_sites --sites $S/sites.jsonl --out $S/gemini --model <model> --thinking <supported-level> --poll-wait 5400
  ```
  For Gemini 3.8 Flash, `low` is its lowest supported level; `off` and
  `minimal` are not supported. A zero legacy thinking budget can still
  return billed thinking tokens. Check each run's usage metadata and
  unfinished responses.
  - **Do not batch multiple crops into one contact sheet or multi-image request
    on Gemini 3.8 Flash:** empirical benchmarking showed multi-crop batching
    drops thinking tokens to zero and collapses blind-read accuracy to 3–4/10
    (the model guesses from context instead of visually locating the gap).
    Keep 1-site-per-request `gemini_sites --thinking low` strictly for the
    small `preflight misreadings` tail (~5–20 sites per book); route bulk
    dual-witness crop adjudication (hundreds of sites) to free in-harness
    vision subagents reading small labeled crop sheets (6–8 crops/sheet).
  It writes `word`, `printed_line`, `found` and `confidence` per site.
  - Re-running it sends only the sites without a reading.
  - A site not found in its crop is resent once with its whole page.
  - `--wide <id>` resends a named site with its page.

Keep every run under `tmp/`, with the run's `jobs.json` beside its
`readings.jsonl`. Preflight reconciles every such run.

## What a reading decides

- **It differs from the page:** fix the page, on the reader's own line.
  - A word printed twice on a page goes where the reader saw it. Preflight
    anchors each reading by its `printed_line` and checks the word there.
  - The diplomatic page copies the print's marks (*cõſtantur*, not
    *conſtantur*). `expand` resolves them.
- **It gives a printer's error:** correct it with the house style's
  editor's note (rule 4), never a waiver.
  - A form that is a word in no language (*iudiuiduum*, *teſtimomnio*) is a
    printer's error however faithfully it was read.
  - A note whose reading is the print's own form says nothing, and preflight
    refuses it.
- **It gives a genuine form** you can name and parse: waive it with
  `blind read: <the reader's form>`. Preflight holds the waiver only when two
  distinct readers have recorded that form and no recorded read of the site
  gives anything else; an OCR layer that agrees with the edition is not a
  reader, nor is a `blind read:` line no recorded read backs (Soto p4-018). One weak reader on a specked crop reads the page's
  error back: *diobus* for the print's *duobus*.
- **It settles nothing.** Re-read it, or take the unsettled route: the
  best reading, an editor's note, and a ledger row with `escalate: true`.
  These readings settle nothing:
  - not found;
  - `low` confidence;
  - read on a look-alike line (its `printed_line` falls elsewhere on the
    page than the site; preflight says so; resend with `--wide`);
  - a row you deleted.
- **The reading of a word split at a line end:** half a word decides
  nothing. A reading joined with the hyphen (*ſpirita-lis*) is the whole word.

**What counts as a recorded read.** `gemini_sites` records qualify when its
jobs and readings are retained. Any other vision reader's reads go in
`qa-reports/blind-readings.jsonl`, one row per site: `id`, `unit` (page),
`edition` (the flagged form), `word` (the blind result), `found: true`,
`reader`, `printed_line` containing the actual `word`, `confidence` (not
low), a work-relative retained `crop`, its `crop_sha256`, the source
`page_sha256`, and `prompt_sha256`. Keep the raw result, page and prompt
too, so the record can be audited: hashes alone do not prove a blind
visual read.

Write it with the tool, never by hand. Give each reader the same prompt
file (it names neither form). Have each reader answer in a TSV,
`id<TAB>word<TAB>printed line`. Then record each reader under its own name:

```
python3 -m exscriptor.shared record-reads <work> --sites $S/sites.jsonl --answers $S/reader-1.tsv --reader subagent-1 --prompt $S/prompt.txt
```

Two agreeing reads from two names settle a form. Write those waivers with
the tool too, after a build has written the preflight report:

```
python3 -m exscriptor.shared waive-settled <work> --report <work>/manifests/<stem>.preflight.json
```

It lists the forms the readers read otherwise: those are misreads, fixed in
the page file (`exscriptor.fix_words`), never waived.

Preflight refuses each of these:
- a site sent to the reader without a reading;
- a found reading that is not in the batch at its own line, or named in a
  note.
