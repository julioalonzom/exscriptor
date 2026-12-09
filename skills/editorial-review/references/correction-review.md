# Review a correction

A correction is reviewed in full: every changed word, against the print or
the source, in its paragraph. Done when every hunk has a decision and
`screen` is clean or each remaining finding is read and kept on purpose.

```bash
python3 -m exscriptor.editorial get-item correction 77 --output "$review_dir/item.json"
python3 -m exscriptor.editorial diff "$review_dir/item.json"
```

`evidence` holds the text at submission (`before_snapshot`), the context
(section, edited language, the source-language text) and any scans. `diff`
lists every changed paragraph with its words marked `[-old-]{+new+}`, and
for a translation the source paragraph beside it.

1. For each hunk decide: an error the edit fixes (keep), a choice house
   style settles (keep or restore by `../../reference/house-style.md`), or
   a change the source does not support (restore). Settle claims about the
   print on the scan.
2. `screen` the item: for a correction it shows the platform's screen,
   which reports only what the edit adds, and each finding is part of the
   edit to fix. Defects the text already had are not the contributor's.
3. When either side's paragraph count changed, check it against the source
   language: the reader pairs paragraphs one for one.
4. If the live text changed since submission, check that the edit does not
   overlap the newer version.

A fix is one edit, `{"path":["content"],"value":"<complete corrected field>"}`,
written by hand, keeping everything outside the repairs exactly (`clean`
repairs batches, never a correction); `diff --review` confirms it changes
only what you meant. An author-profile correction has no text to
diff: check each changed field against its source.
