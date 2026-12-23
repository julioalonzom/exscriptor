# Exscriptor

Python library + CLI for digitizing scanned scholarly texts — getting a
printed edition off the page and into clean, structured, verifiable text,
with AI agents doing the reading.

The stable interface is plain Python imports and CLI commands, so it works
with any agent harness (or a human at a terminal).

**Agent skills.** [`skills/`](skills/README.md) holds the instructions an
agent (Claude Code, or any agent with a shell) follows to take a scanned
edition to a finished batch on [Vetera Novis](https://veteranovis.org):
reconnaissance, reading, QA, translation, alignment and staging, each
running these tools. Start at [skills/README.md](skills/README.md).

If you already have a transcription and want its spelling made consistent,
start with [Normalize a finished transcription](#normalize-a-finished-transcription-no-api-key).
If you want to improve the spelling list or anything else here, see
[CONTRIBUTING.md](CONTRIBUTING.md).

## How a job runs

A page file is the unit of work: one Markdown file per scanned page, as
printed. Everything after it is derived, and a fix goes in the page file.

1. **Read.** An agent (or a paid model, `gemini_batch_run`) transcribes each
   page image. `page_gate` and `ledger` record what is doubtful.
2. **Expand.** `expand` derives the normalized text: abbreviations, long s,
   u/v, and the corpus spelling list (`house`). What it cannot decide waits in
   `pending.tsv` for an answer, and every change is recorded.
3. **Assemble.** `assemble` joins the pages into sections and refuses what
   does not fit.
4. **Translate and align.** `alignment` names the source/translation pairs
   that must be read, and records the reading.
5. **Preflight and submit.** `manifest` builds the batch, `preflight` runs
   every gate on it, `submit` stages it. `status` names the next step at any
   point.

The scanned page is the only source. An OCR layer or a digital edition is a
witness: it says where to look again, and nothing is copied from it.

## Install

```
pip install git+https://github.com/julioalonzom/exscriptor.git
```

Every tool is `python3 -m exscriptor.<module>`, and `--help` says what it
does. `pip install 'exscriptor[vision]'` adds macOS Vision, for `shared ocr`.
Beside the job above: `iiif` turns a library's scan into a source PDF, and
`cag` and `greek_pages` work on open Greek editions. The first lines of each
file in `src/exscriptor/` say what it is for.

Keys are read when a command needs them, from the environment or from the
`.env` file `DIGITIZATION_ENV` names: `GEMINI_API_KEY` for the paid readers,
`SCHOLA_IMPORT_TOKEN` to stage a batch ([skills/README.md](skills/README.md)).

## Normalize a finished transcription (no API key)

For a transcription you already have (yours, or one an AI made for you),
in plain text or Markdown. A Word file converts first:
`pandoc mastrius.docx -t markdown -o text/mastrius.md`. Split a long work
into several files if you like; all the files you name together count as
one work.

```bash
pip install git+https://github.com/julioalonzom/exscriptor.git

# 1. What would change (writes nothing; exits 1 if anything would)
python3 -m exscriptor.house screen 'text/*.md'

# 2. Apply it, with a record of every change and its reason
python3 -m exscriptor.house apply 'text/*.md' --record changes.tsv
```

`apply` rewrites the files in place (keep them under git, or work on a
copy), and does two things: the spelling list, and no space before a stop
(`est :` → `est:`). Words in an editor's note (`^[Editor's note: …]`) or an
HTML comment are left alone. Two outputs to read:

- the `pairs` line, which says which spelling of each pair your work
  writes (`quatuor 24 / quattuor 7`: the print's majority wins);
- `changes.tsv`, one row per form changed, with the list's reason.

**Proper names.** The list keeps the names it lists (*Sylvius*), but a name
it does not list could be changed with the word it looks like. Put any such
token, one per line (`Sylvanus  # a name`), in a file and pass
`--allow-file names.txt`; it is left as printed.

**Finding forms the list does not cover yet.** Build a frequency list of
your own text and ask which spelling variants it has both of that the list
does not decide:

```bash
python3 -m exscriptor.lexicon build 'text/*.md' --out lexicon.json
python3 -m exscriptor.house candidates --lexicon lexicon.json --floor 2
```

Each line is a pair of forms and their counts (`inherentia 3 inhaerentia
12`). Some are real variants worth a row; some are different words
(*allii*, garlic, beside *alii*). Check each against Lewis & Short before
proposing it ([CONTRIBUTING.md](CONTRIBUTING.md)).

**Using it from Claude (or another agent).** For a whole digitization
job, give the agent the skills ([skills/README.md](skills/README.md)). For
the spelling alone, point it at this README and at `house` (`python3 -m
exscriptor.house --help`). A brief that
works: "Install exscriptor. Run `house screen` on my text and show me the
counts. Then run `house apply --record changes.tsv`, commit, and summarize
the pairs line and the changes by reason. Do not change the spelling by
hand: if a form looks wrong and is not on the list, list it for me as a
candidate row instead." Spelling changes made by hand, outside the list,
are exactly what this tool exists to avoid: they differ from file to file
and from session to session.

**Your own policy.** The list is the Vetera Novis corpus's. A project
with a different policy passes its own file with `--spelling-map` (same
format, documented in the file's header).

## Status

Beta. The API may still move; early adopters' friction is welcome input:
open an issue, or a pull request ([CONTRIBUTING.md](CONTRIBUTING.md)).

## License

Apache-2.0
