# Long s: both directions

For a print with long s. `long-s.tsv` (from `expand`) lists an `f` that may
be a long s: `fed`/*sed* misreads, `fit`/*sit* questions. It looks one way
only, and both directions fail: also run

```bash
python3 -m exscriptor.longs screen diplomatic --lexicon <lexicon without this work> --out tmp/fs-sites.tsv
```

**First the glyph classifier, where it runs** (`lector.fs`, github.com/julioalonzom/lector: free, macOS on Apple
silicon). It looks at the printed letter and is never told which one the page file has, so it finds the pairs both of
whose words are Latin (*ſit*/*fit*, *ſine*/*fine*, *aſſerit*/*afferit*), which no word list, reader or corrector does:

```bash
cd <lector> && uv run --extra mlx --extra macos python -m lector.fs check <page images> <work>/diplomatic --words sit,sine,assert > fs.tsv   # absolute paths; pg-NNN.jpg beside pg-NNN.md
```

Run it once the pages are read, before anybody looks at a crop. Read the sentence of every row marked `flag`; look at the
page where the flag makes no sense. On Soto 1550, 56 of 58 flags from *ſit* to *fit* were right, and a search by grammar had
found a third of them. From *f* to *ſ* it fails when the word stands at the end of a line. Rows marked `unsure` or
`unlocated` are still open: they, and prints it cannot run on, go down the rungs below.

Settle each remaining site on the
cheapest rung that decides it:

- **One reading is no Latin word** (`oov`: *Reſutatio*, *conſingunt*,
  *refipifcentiam*, *differere*): the word and its sentence decide. Rung
  `context`, evidence naming the sense. No crop needed.
- **Both are words, and the sentence admits only one** (*diſſerendum* "to be
  discussed" in *quod de humana voluntate … superest*, against *differendum*
  "to be deferred"; *partem ſortis ſanctorum*, Col 1:12): the sense decides.
  Rung `context`. This also settles an `ff`/`ſſ` ligature the crop cannot
  separate.
- **Both are words and both fit** (*fit*/*ſit*, *fine*/*ſine*,
  *adferant*/*adſerant*): only the glyph decides. Crop it (`exscriptor.longs
  sheets`) or send it to the hard-case vision route
  (`hard-sites.md`). The crossbar runs through the stem on f and stops at the
  left on ſ. Rung `scan`.

A word the lexicon lacks may still be good Latin (*diſſerebam*, *referatis*,
*adferamus*): read the sentence before changing it. A genuine form stays with a ledger row on its
page:

```
python3 -m exscriptor.ledger add <work>/ledger.jsonl --unit pg-123 --quoted diſſerebam \
    --issue "long-s-swap: no word" --category misreading --verdict retained \
    --rung scan --evidence "the scan sets diſſerebam, the verb differre"
```

A contextual f/ſ question is decided per page and occurrence: a decision for
one word establishes no other occurrence.

**A reader that writes long s as s** (some fine-tuned page readers) hands
the corrector one image decision per s, about 200 a page. The corrector's
ſ/f changes against the draft are a site list of their own: its errors
cluster there.
