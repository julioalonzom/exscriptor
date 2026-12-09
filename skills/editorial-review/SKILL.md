---
name: editorial-review
description: Review a pending batch or correction on Vetera Novis with an editorial-review key, and stage a recommendation or proposed fix for the Custos. Use when asked to review a staged batch, a contributor's website submission, or a local correction.
---

# Editorial review

You read a pending item the way its editor must, against the print, and
stage what you found for the Custos, who alone publishes, returns or
rejects. A review publishes nothing and tells the contributor nothing; the
Custos's decision does both.

Two kinds of item reach review:

- **batch**: anything staged through the corpus import, an agent's batch
  or a contributor's website-form submission alike (the form stages a batch).
  Its playbook is [batch-review.md](references/batch-review.md).
- **correction**: a local edit to live text, reviewed word by word. Its
  playbook is [correction-review.md](references/correction-review.md).

Policy is the editorial handbook, https://veteranovis.org/handbook;
`../reference/house-style.md` applies it to Latin, and every text you
review or correct follows it. [rubric.md](references/rubric.md) holds the
rights and quality gates and the severity scale every review uses.

## The key

Your key is an agent key with the editorial-review scope, created under
Agent keys at https://veteranovis.org/me/account#agent-keys. It sees what
its owner may review. Keep it in `SCHOLA_EDITORIAL_REVIEW_TOKEN` (the
environment, or the `.env` file `DIGITIZATION_ENV` names); the commands
never print it.

What a review can carry depends on whose key it is. **The Custos's key
proposes fixes** (`propose_revision` with edits). **Every other key
recommends**: `approve`, `reject` or `request_revision`, with the fix it
would make written out in `findings`, where the Custos can make it.

## Steps

All evidence is unpublished. Keep it in a private scratch directory; each
`--output` is a new file only you can read.

```bash
review_dir=$(mktemp -d)
python3 -m exscriptor.editorial queue batch --output "$review_dir/queue.json"
python3 -m exscriptor.editorial get-item batch 123 --output "$review_dir/item.json"
```

1. **Fetch** the item. Its `content_hash` goes into the review as
   `original_content_hash`; `screen` lists the platform's own mechanical
   findings, the ones the editor sees.
2. **Read** it by its playbook until that playbook's completion criterion
   holds. Settle every claim about the print on the page image.
3. **Repair** what has one right answer. In a batch, `clean` writes the
   screen's repairs as review edits and prints each as a word diff: read
   every hunk, and start the review's `edits` from its file. A correction is
   repaired by hand, inside its own hunks. Every other evidence-backed fix
   is an edit of the same shape: a path to an existing field of `payload`
   (indices from zero) and its complete new value.
4. **Choose one recommendation** (below) and write the review.
5. **Check** the candidate: `screen --review` reports only what you read on
   the page and kept on purpose, and `diff --review` shows only the text
   changes you meant. `diff` reads texts alone: check every other edit (a
   page offset) in the preview. The review's checks do not run the corpus
   spelling list, and the batch that publishes the fix must pass it: write
   each corrected Latin field to a scratch `.md` file, run
   `python3 -m exscriptor.house apply` on that file (it rewrites it in
   place), and put the result back as the edit's value.
6. **Stage** it, then preview a proposed fix as the reader will show it:

```bash
python3 -m exscriptor.editorial validate-review "$review_dir/review.json"
python3 -m exscriptor.editorial stage-review batch 123 "$review_dir/review.json" \
  --idempotency-key batch-123-<first 12 of content_hash>-v1 --output "$review_dir/staged.json"
python3 -m exscriptor.editorial preview batch 123 --proposal-id <review id> \
  --output "$review_dir/preview.json"
```

The idempotency key is bound to the content hash, so an interrupted run
returns the same review. A `409` means the item changed since you fetched it
(or the key was reused for another review): fetch it again and review the
new version. `401` is the key, `403` its scope, `404` an item that is no
longer pending or that your key may not see; after a `429`, wait.

7. **Report** to the Custos: kind, id, full content hash, review id,
   recommendation, the decisive evidence with its printed locators, what you
   checked and what you could not.

## The review

```json
{
  "original_content_hash": "<content_hash from get-item>",
  "recommendation": "propose_revision",
  "summary": "What you checked, what you found, what you recommend and why.",
  "findings": [{"severity": "major", "where": "works[0] s14 la ¶3, p. 212",
                "evidence": "…", "remedy": "…"}],
  "edits": [{"path": ["works", 0, "sections", 14, "texts", 0, "content"],
             "value": "<the complete corrected field>"}]
}
```

`edits` is non-empty exactly when the recommendation is `propose_revision`.
The summary is for the Custos; when the item goes back, the Custos writes
the contributor's note from it.

## Choose one recommendation

Bias toward fixing and keeping the contributor. A long tail of mechanical
findings is a cleaning job; send back only what the contributor alone can
supply.

- `approve`: no material defect and no rights doubt remain.
- `propose_revision` (Custos key): the item is sound and a focused,
  evidence-backed repair makes it publishable. It stays the same
  contribution: if the fix would retranslate, reconstruct long passages or
  rest on disputed readings, recommend a return instead.
- `request_revision`: the contributor must supply evidence or substantial
  work. Name the defect with its locator, the repair you tried, and exactly
  what they must send. Ask only for what the contributor's form or manifest
  can carry; structured sources and page locators are the reviewer's work.
  The contributor revises by staging a replacement batch.
- `reject`: wrong work, fabricated or unusable text, out of scope, a
  protected text, or a repair that would amount to replacement.

House-style deviations (ampersands, unexpanded ligatures, medieval j, stray
diacritics) are repairs, never grounds for a return.
