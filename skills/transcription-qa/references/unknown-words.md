# Unknown words: one verdict each, before staging

Preflight's `unknown` gate fails a batch until every Latin word in it is
vouched for:
- by the corpus (attested in `SCREEN_SPREAD` independent units);
- by a paradigm list (the lexicon's `--known`);
- or by a verdict, either the corpus's (the lexicon's `--verdicts`) or the
  work's own `lexicon-verdicts.tsv`.

A form judged `misread` anywhere fails wherever it appears. It passes only
with this work's own verdict, read on the scan.

## The judging list

```
python3 -m exscriptor.lexicon unknown '<work>/assembled/*.md' \
  --lexicon <lexicon built without this work> --out <work>/tmp/unknown.tsv
```

The columns are form, count, hint and context. Split the list into parts of
about 300 forms, one reader per part. A model judges from context; the scan
decides only the rows named below.

## The verdict file

`<work>/lexicon-verdicts.tsv`: `form<TAB>verdict<TAB>correction<TAB>note`,
one row per form. Verdicts, exactly these words:

| Verdict | When | correction |
|---|---|---|
| `misread` | the context makes the reading wrong: grammar, sense, a set phrase, a citation | the right form |
| `seam` | a fragment of a word cut at a line end or a note (`ficat`, `catur`) | the joined word |
| `leak` | a modern-language word that does not belong in the Latin (translation text, a note to the editor) | - |
| `genuine` | real Latin: a rare inflection, a coinage, an abbreviation with its stop | - |
| `name` | a proper name, as printed | - |
| `foreign` | a vernacular or Greek word the print itself has (a title, a quotation) | - |
| `orthography` | a spelling the house map normalizes (a row of `spelling-map.tsv`) | the house form |
| `unsure` | context cannot decide: say in the note what would | - |

Rules:
- **A print confusion is not a variant spelling.** These read as a misread:
  - æ as a (`agrotare`, `praordinavit`)
  - œ as o (`ponitentem`)
  - ct as et (`coaretatur`)
  - long s as f (`infinuans`), or f as long s
  - sc as se (`inseribatur`)
  - rn as m, c as e, n as u, cl as d, li as h

  When the hint says `'x' is a word`, the form stands only if the scan prints
  it so. The note then starts `scan:` (`scan: pg-212 prints agrotare`). The
  gate refuses an accepting verdict without that note, and the note alone is
  not enough: a recorded blind read must give the form (`hard-sites.md`,
  `qa-reports/blind-readings.jsonl`), or the leaf OCR
  (`tmp/facsimile-ocr.json`, written by `exscriptor.shared ocr`) must have it.
- **Unsure** rows are read on the scan, one adjudication each
  (`hard-sites.md`). The verdict becomes the reading, with
  `scan:` in the note.
- **Readers drop rows.** Check every part's verdict count against its input
  by script, and re-judge what is missing. Never take a reader's own count.
- A `misread`, `seam` or `leak` is fixed in the page files. The gate then
  stops seeing it. The row stays: it teaches the corpus lexicon.

The corpus lexicon reads every work's `lexicon-verdicts.tsv`
(`lexicon build --verdicts`). A form is judged once, ever. A later verdict on
the same form overrides an earlier one.
