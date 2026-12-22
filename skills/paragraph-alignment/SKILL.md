---
name: paragraph-alignment
description: Read a translation against its source pair by pair, and record a disposition for every flagged pair in the alignment report. Use before staging any batch with a translation (preflight requires the report), and after imports, paragraph merges or count warnings.
---

# Paragraph alignment

Purpose: every translated paragraph renders the same passage as its paired
source paragraph. Equal paragraph counts are necessary and never proof: an
omitted block and a duplicate cancel each other, and a sustained one-block
offset keeps every count equal while every pair after it is wrong.

The mechanics live in `exscriptor.alignment` (`--help`: `screen`, `show`,
`dispose`, `check`, `rekey`); this skill is the reading method.

## Workflow

1. **Work from the exact text that will be staged.** For a translate-only
   batch, save a fresh snapshot of the live source and pass it with
   `--source`: imports may have changed paragraph boundaries since the
   translation was made. Done when the manifest and source are the bytes
   that will be staged. A pair the batch only links (citations given their
   targets, no word changed) is the published pair and is not read again:
   with the live snapshot passed, `screen` and preflight leave it out.
2. **Read every flagged pair**, with its neighbours, as `show` prints it.

   On a long work, give each reader its own sections with `--section`:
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
   modern reference, a reading from the apparatus, a lapse). His lapse
   stays, and goes in the list for the translator.
   Footnote numbers must correspond 1:1 in order, not just in count: a new
   numbered note in the source shifts every later number, and the
   translation is renumbered to match before staging.
3. **Record a disposition** for each flagged pair: `aligned`, `outlier-ok`
   for a legitimate ratio extreme (a heading, a long Greek quotation) with
   the reason, or `mismatch` for a pair that is wrong (`check` names it and
   fails until the text is fixed).

   The note names what you compared in THAT pair: its numeral, argument,
   example or citation, the first and the last idea. Each disposition is
   your own reading of the pair; one written by a program is not. A wording
   defect you notice on the way (a typo, a garbled phrase) is fixed, then
   re-screened. Done when every flagged pair has a disposition.
4. **Repair real defects**, then re-run `screen`.
   - **The target moves, the source stays.** Correct the target text and its
     paragraph boundaries. Only an explicitly authorized format-only repair
     moves a source paragraph break, with both wordings verbatim. A
     target-only rubric stays its own aligned block, with an editorial
     source-language equivalent where needed.
   - **After an edit that changes no word** (the spelling map, punctuation,
     capitals, spacing, quote marks, links) just re-run `screen`: the readings
     carry. A report screened by an older exscriptor holds no words to carry
     by: run `screen` once BEFORE the pass, or use
     `python3 -m exscriptor.alignment rekey OLD.json NEW.json --report <old report> --out carried.json`
     (`--help`).

   Done when `screen` flags nothing without a current disposition.
5. If the source reading itself is uncertain, it is no longer an alignment
   question: take it to `transcription-qa`. Which target block translates
   clear Latin is decided from the texts alone.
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

After fixing a defect, run `sample-translation` again: unchanged pairs keep
their reviews; review only the new ids (the repaired pair and a fresh one).

A published translation is given as printed, its mistakes included. The critic
still reports what it finds; then look at the translation's own print. Where our
copy departs from it, fix the copy. Where the print reads so, the defect stands:
add `"as_printed": "<edition, page>"` to that review row, and list it for the
translator or the editor. The field counts only for a text whose source names a
translator and is not our own contribution.

`exscriptor.preflight` requires it (`spot-check-translation`, never waived) of
every translation a batch brings, `append_texts` included; only edit batches
are exempt. For a work whose original is not Latin, pass `--source-language`
to `sample-translation` (and `grade-translation`).

## Limits

Ratios and samples locate the pairs worth reading; they prove nothing either
way. Never even out lengths, translate a quotation twice, or split blocks to
make ratios uniform. Paragraph-count parity and the server's
parallel-alignment validation are structural gates only; the reading above
is the semantic one.
