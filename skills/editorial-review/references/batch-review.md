# Review a batch

A batch is reviewed by a distributed sample, widened wherever a defect
appears, plus targeted checks where defects are likely. Done when every
validation message and every sampled passage, scan and seam has a
recorded verdict, and each defect's reach is known or stated as unknown.

```bash
python3 -m exscriptor.editorial get-item batch 123 --output "$review_dir/item.json"
python3 -m exscriptor.editorial sample-batch "$review_dir/item.json" --output "$review_dir/sample.json"
```

`payload` is the staged manifest (its contract: `../../reference/api.md`);
`evidence.validation_report` is what the platform found on staging. A
contributor's website submission arrives as a batch like any other: one
source, sections and their texts, staged under the contributor's account.

## The sample

`sample-batch` draws from each third of the sections and each third of the
distinct scans, seeded by the content hash, so the same batch always draws
the same passages and a wider draw (`--per-band 2`) keeps the earlier ones.
Each sampled scan lists every section it serves (`section_links`: printed
label, path, sequence, offset). `scan_order` is `print_label` when the
printed labels settle the order, else `manifest`: then verify the supplied
order and add the printed beginning and end as targeted checks.

Before reading, record each work's `missing_text_offset_count` against
`facsimile_page_count`. An offset of zero is present; without continuation
offsets, page turns work by hand but the scan does not follow the text.

## Read

1. **Validation.** Read every error and warning. Check the source and
   edition identity, rights (`rubric.md`), structure, the seams with
   existing text, and any changed metadata or destructive `edit` operation.
   Add targeted passages at seams, reported alignment problems, unusual
   formatting and suspected omissions, and at least one passage in every
   staged language.
2. **Passages.** In each sampled section read a complete passage with enough
   context for clauses, headings and notes; for a long section draw a
   paragraph or run by index and record it. Compare it with the print for
   fidelity, omissions, misreadings, notes and section boundaries, and with
   house style. A translation added to live text is read against the live
   original, pair by pair: fidelity, omissions, additions, terminology,
   alignment.
3. **Scans.** For each sampled held scan, fetch it by its hash and open it:
   `get-page 123 <sha256> --output "$review_dir/page.webp"`. For every
   `section_links` entry, match the printed label and section, and compare
   the first text of that section on the page with the staged offset. A
   shared scan can begin partway through one section and at offset zero in
   the next; follow the adjacent scan when the first word crosses a seam.
   When the held scan is unavailable, another accessible image of the same
   edition supports the transcription check; record the gap in the
   alignment check.
4. **Widen.** When a defect repeats or a material one appears, redraw with
   `--per-band 2` or more and read the neighbouring passages, until the
   defect's reach is clear.

## Fixes

An edit names an existing field of the staged manifest: a text's content,
`{"path":["works",0,"sections",4,"texts",0,"content"],"value":"<complete field>"}`,
or a page boundary, `{"path":["works",0,"facsimile",3,"text_offset"],"value":182}`.
The candidate keeps the batch's edition, scans and targets. `diff --review`
shows text edits only: check each page offset you set in `preview
--proposal-id`, on the scan. A defect an edit
cannot reach (a missing section, a wrong attachment point, a work that
belongs inside an existing one) is a return, with the repair spelled out.
For a source the batch names by key, `source <key>` fetches the library's
complete record to check it against.
