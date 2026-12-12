---
name: paragraph-alignment
description: Read a translation against its source pair by pair, and record a disposition for every flagged pair in the alignment report. Use before staging any batch with a translation (preflight requires the report), and after imports, paragraph merges or count warnings.
---

# Paragraph alignment

Purpose: every translated paragraph renders the same passage as its paired
source paragraph. Equal paragraph counts are necessary and never proof: an
omitted block and a duplicate cancel each other, and a sustained one-block
offset keeps every count equal while every pair after it is wrong.

The mechanics live in `exscriptor.alignment`; this skill is the reading
method. `python3 -m exscriptor.preflight` refuses a batch with a translation
unless the alignment report covers its current text.

## Workflow

1. **Work from the exact text that will be staged.** For a translate-only
   batch, save a fresh snapshot of the live source and pass it with
   `--source`: imports may have changed paragraph boundaries since the
   translation was made. Done when the manifest and source are the bytes
   that will be staged. A pair the batch only links (citations given their
   targets, no word changed) is the published pair and is not read again:
   with the live snapshot passed, `screen` and preflight leave it out.
2. **Screen.**

   ```bash
   python3 -m exscriptor.alignment screen <work>/manifests/<stem>.json \
       --target en --report <work>/alignment/<stem>.json [--source live.json]
   ```

   It flags, per section, ratio outliers (target/source length outside
   0.5–2.0), the last pair of every section, and a seeded random sample of
   internal pairs (`--rate`, at least one per section), and every pair
   whose cited numerals disagree (`citation`: « q. 16 » or « Matth. XXV »
   in one text and not in the other; `show` prints which). A section whose block
   counts differ is an error: fix the structure first. The seed is stored in
   the report, so the sample is reproducible. Done when `screen` reports no
   count error.
3. **Read every flagged pair**, with its neighbours:

   ```bash
   python3 -m exscriptor.alignment show <work>/manifests/<stem>.json --report <work>/alignment/<stem>.json [--section KEY …]
   ```

   On a long work, give each reader its own sections with `--section`
   (repeatable; the report's keys, `<work>/<section>` in a two-work batch):
   a whole book's output overflows a reader's context. Each reader writes
   its own dispositions file, and the parent runs `dispose` on them one at a
   time: `dispose` rewrites the one report.

   Read each pair whole, as `show` prints it: an omission or a duplicated
   sentence sits in the middle. To save context, give each reader fewer
   pairs, each read whole. Compare the argument, not shared names or
   opening words. Look for omitted
   or duplicated content, split or merged paragraphs, headings paired with
   prose, repeated quotations, and a displacement that continues past the
   flagged block. When an offset appears, trace consecutive blocks until the
   mapping demonstrably returns, and repair it pair by pair.
   A `citation` flag is settled on the print: open the page and see which
   numeral it has. A translation that changed or dropped it is fixed in the
   translation; a Latin misreading the translator silently corrected
   (« Matth. II » where the print has 11) is fixed in the page file and
   rebuilt; a print's own error stays, with the translator's note. Only a
   numeral the other language legitimately writes in words (« Conc. VIII »,
   "the Eighth Council") is `aligned` as it stands. In a scholar's published
   translation (`translation`, "A scholar's published translation") the
   wording is his: check the Latin on the print, and where it stands the pair
   is `aligned`, the note naming what the print has and what he wrote (his
   modern reference, a reading from the apparatus, a lapse). Only a slip of
   the pen is corrected.
   Footnote numbers must correspond 1:1 in order, not just in count: a new
   numbered note in the source shifts every later number, and the
   translation is renumbered to match before staging.
4. **Record a disposition** for each flagged pair in a file of your own,
   `{"<key>": {"verdict": "aligned", "note": "..."}}`, the key exactly as
   `show` prints it after `===` (`q12-a2#20@e88c2490c5`: section, block, and a
   hash of the pair's text, so a reading of a pair edited since is refused),
   or `"outlier-ok"` for a
   legitimate ratio extreme (a heading, a long Greek quotation) with the
   reason. Merge it with

   ```bash
   python3 -m exscriptor.alignment dispose <work>/manifests/<stem>.json \
       --dispositions <your file>.json [--drop-stale]
   ```

   The note names what you compared in THAT pair: its numeral, argument,
   example or citation, the first and the last idea. `dispose` and `check`
   refuse a note under six words or the same note on two pairs. Pass
   `--drop-stale` to ignore keys whose pair text changed since `show` while
   merging the valid readings immediately. Each disposition is your own
   reading of the pair; one written by a program is not. A misaligned pair
   is repaired (step 5), never disposed. A wording defect you notice on the
   way (a typo, a garbled phrase) is fixed too, then re-screened. Done when
   every flagged pair has a disposition.
5. **Repair real defects**, then re-run `screen`. Unchanged pairs keep their
   dispositions by `(index, pair_hash)` when block counts do not shift; only
   the edited pairs drop and are read again.
   - **The target moves, the source stays.** Correct the target text and its
     paragraph boundaries. Only an explicitly authorized format-only repair
     moves a source paragraph break, with both wordings verbatim. A
     target-only rubric stays its own aligned block, with an editorial
     source-language equivalent where needed.
   - **A `show` snapshot goes stale** on edited pairs: merge valid readings
     with `dispose --drop-stale` before re-running `screen` and `show` so
     only the changed pairs are read again.
   - **After a house pass** (the spelling map, stop spacing, `house
     quotes`) every key moves though no reading changed:
     `python3 -m exscriptor.alignment rekey OLD.json NEW.json --report <old report> --out carried.json`
     proves per pair that only those rules changed it; then `screen` the new
     manifest, `dispose --dispositions carried.json`, and read again only
     the pairs it lists.

   Done when `screen` flags nothing without a current disposition.
6. If the source reading itself is uncertain, it is no longer an alignment
   question: take it to `transcription-qa`. Which target block translates
   clear Latin is decided from the texts alone.
7. **Check**, then run preflight:

   ```bash
   python3 -m exscriptor.alignment check <work>/manifests/<stem>.json --report <work>/alignment/<stem>.json
   ```

   Done when it exits 0.

## Semantic translation spot-check

Structural alignment checks paragraph mapping, not whether a fluent
translation flipped a negation (`non`), dropped a premise, or mistranslated a
technical scholastic distinction. For an empirical semantic check:

```bash
python3 -m exscriptor.spotcheck sample-translation <work>/manifests/<stem>.json --target en [--source live.json]
# Have an independent critic (never the translator) review spotcheck/translation-en.tasks.jsonl
# and write verdicts to spotcheck/translation-en.reviews.jsonl.
python3 -m exscriptor.spotcheck grade-translation <work> --target en --manifest <work>/manifests/<stem>.json [--source live.json]
```

`exscriptor.preflight` enforces `spot-check-translation` automatically
whenever `spotcheck/translation-<lang>.manifest.json` exists (or
`--require-spot-check` / `work.json` `"spot_check": true` is set).

## Limits

Ratios and samples locate the pairs worth reading; they prove nothing either
way. Never even out lengths, translate a quotation twice, or split blocks to
make ratios uniform. Paragraph-count parity and the server's
parallel-alignment validation are structural gates only; the reading above
is the semantic one.
