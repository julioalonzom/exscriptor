# Manual translation — durable pitfalls 
Always-on rules (mechanism + one-line why; no dates, no session IDs, no quoted user text as content; quote ONLY when the quote IS the rule).

## Block-level recovery assembly — when full-file concatenation fails
When variable reset, truncation, or an abbreviation leaks (`[Block 13: ...]`), build verified per-block files (`blk13.md` ... `blk57.md`), verify each (`len > source-block-scale`, `"[Block"` false, `"... summary"` false), concatenate ONLY after all pass, then verify assembled file (`len` ≈ sum, `"[Block"` false). Mechanism: each intermediate is recoverable; a truncated concatenation corrupts irreversibly.

## Concurrent-edit partition
Run word-level adjudication and structural repair in sequence or on disjoint ranges; never same pages simultaneously. Mechanism: two rounds on same file = second writer clobbers first's structural changes silently.
