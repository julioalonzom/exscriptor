# Skills: digitizing and translating for Vetera Novis

These are [agent skills](https://support.claude.com/en/articles/12512176-what-are-skills):
instructions an agent loads when a task needs them. Together they take a
scanned public-domain edition to a finished batch staged on
[Vetera Novis](https://veteranovis.org): Latin, translation, or
both. exscriptor does the mechanical part (normalization, assembly, the
gates); the skills say when to run what, and what to judge yourself.

Policy (what is published, spelling, punctuation, notes) is the editorial
handbook, https://veteranovis.org/handbook. `reference/house-style.md`
says how each rule is applied with exscriptor.

## Which skill for which job

| Skill | For |
|---|---|
| `reconnaissance` | measure the print before reading it: scope, the section tree, paragraph and note devices, the abbreviation inventory, the reading brief |
| `diplomatic-transcription` | the page-file contract every reader and every fix follows |
| `scan-transcription` | read the pages (diplomatic → `expand` → `assemble`); choose the reader |
| `transcription-qa` | the independent check: screens, the editor and punctuation passes, adjudication on the page, the ledger |
| `translation` | translate, with the translator as the Latin's second reader |
| `paragraph-alignment` | read source and translation in pairs; required for any batch with a translation |
| `corpus-import` | build, preflight and stage the batch with your own key |
| `editorial-review` | review a pending batch or correction and stage a recommendation or fix for the Custos |

A whole job runs them in that order: reconnaissance → scan-transcription →
transcription-qa (QA-1) → translation → transcription-qa (QA-2) →
paragraph-alignment → corpus-import. A translation of a work already live
starts at `translation`.

`editorial-review` is not a step of a job: it reviews someone else's
pending batch or correction for the Custos.

## Setting up

1. **Install exscriptor from a clone** (Python 3.10+), so the skills and
   the code they call come from one checkout:
   ```bash
   git clone https://github.com/julioalonzom/exscriptor.git ~/exscriptor
   pip install -e ~/exscriptor
   ```
   Every command in the skills is `python3 -m exscriptor.<module>`; each has
   `--help`.
2. **Give the skills to your agent**: link them into its skills folder
   (`~/.claude/skills` for Claude Code; Codex has its own user skills folder):
   ```bash
   python3 -m exscriptor.skills link ~/.claude/skills
   ```
   `git -C ~/exscriptor pull` then keeps the tools and the skills current
   together; `python3 -m exscriptor.skills check ~/.claude/skills` says
   whether the links still point at this checkout. Any agent that can read
   files and run a shell can use them the same way: point it at this README.
3. **Your key, to stage batches.** Any Scriptor or Magister creates an agent key
   under Agent keys at https://veteranovis.org/me/account#agent-keys.
   Put it in the environment, never in a file the agent commits or prints:
   ```bash
   export SCHOLA_API_URL=https://api.scholathomistica.com
   export SCHOLA_IMPORT_TOKEN=<the key>
   ```
   The key stages pending batches only, of any mode. Only the Custos
   approves or rejects a batch.

A first prompt that works: *"Read ~/exscriptor/skills/README.md. Then run
reconnaissance on <the PDF or archive.org item>, for <the work and its
page range>, and stop when the brief is written so I can read SCOUT.md."*

## Rules that hold in every skill

**Staged means finished.** The editor who approves a batch does not
proofread it, adjudicate, look anything up or fill anything in.

A reading that cannot be settled after the evidence ladder
(`transcription-qa`, "Adjudication") takes the best reading from context
and the Latin, an inline `^[Editor's note: …]` saying what the print has,
and a ledger row with `"escalate": true`. Stage it, and list those sites in
your report. Stop and ask before staging only if they are dense (more than
about one per 5,000 words) or touch structure or titles.

**Say how much each language covers.** Preflight prints it for every work
as the batch would leave it, and refuses a language left partial unless a
waiver says why. A report that a work is ready gives those figures and names
what is missing; after approval they come from the live work, with
`python3 -m exscriptor.completeness <slug>`. The batch that finishes a
translation is finished; the work may not be.

**The print is the arbiter.** Its OCR layer is the second witness; Corpus
Thomisticum and other digital editions are witnesses, never sources.

**A fix edits the page file.** Re-transcribing a page throws away its settled
readings.

**Money.** No paid API (a vision model, a translation model) runs unless the
person paying authorized that route for this job. A key in the environment
is not permission. The default reader is the agent's own vision.

**Subagents write files.** Results live on disk in the work's folder; the
parent harvests files, never replies. Parallel agents get disjoint pages or
sections, never shared files.

## The work folder

Everything about a job lives in its folder, so a fresh session can finish
it from the files alone:

| Path | What | Who writes it |
|---|---|---|
| `README.md` | the work, its edition, decisions, gotchas | agents, as they learn |
| `SCOUT.md`, `structure.json`, `FORMATTING.md` | the measured print; the section tree | reconnaissance |
| `TRANSCRIBE_INSTRUCTIONS.md` | the reading brief | reconnaissance |
| `orthography-allow.txt`, `preflight-waivers.json` | exceptions, each with a reason | agents |

`python3 -m exscriptor.status <work>` computes where a job stands from these
files and names the next step.

## Improving the skills

Friction in exscriptor is exscriptor's bug: open an issue or a pull request
on github.com/julioalonzom/exscriptor rather than working around it. A rule
a job had to settle (a convention, a form of note) belongs in the skill or
the house style, so the next agent does not have to judge it again.
