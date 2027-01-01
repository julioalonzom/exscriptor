# Contributing

Exscriptor is Apache-2.0. Issues and pull requests are welcome on anything:
a gate that let an error through, a check that cries wolf, a step of the
workflow that should be code instead of judgment, documentation that misled
you. Open an issue if you are not sure; a pull request if you are.

The rest of this file is about the most common contribution: a row in the
spelling list.

## The spelling list

[`src/exscriptor/spelling-map.tsv`](src/exscriptor/spelling-map.tsv) is the
Latin orthography of the Vetera Novis corpus, applied by code to every
work alike. Three columns, tab-separated: `form`, `edition`, `reason`. The
file's header says exactly how a row is read.

### What a row may do

| Kind | Example | When |
|---|---|---|
| change | `appraeh  appreh  tier 1: false ae …` | a printer's spelling, classicized (below) |
| keep | `humor  humor  keep, tier 2: …` | a scholastic or ecclesiastical spelling a change row would otherwise touch, or a different real word that looks like a misspelling (`precis$`, the genitive of *prex*) |
| pair | `a\|b  majority  both legitimate …` | two spellings both legitimate in this literature; each work writes its own majority. None is on the list today (*quatuor* was, until 2027-01-01) |

A **change** row classicizes a printer's spelling, by these classes (the
standard is Lewis & Short, the first spelling of the headword, at
[Logeion](https://logeion.uchicago.edu)):

1. a false *ae*, *oe* or *ę* where the word has *e* (*caeterum*, *faetus*,
   *appraehensio*), and *oe* for *ae* or the reverse (*coelum*);
2. a false *h*, *ph* or *y* (*authoritas*, *Peripathetici*, *sylva*), or a
   missing one (*stomacus*, *fantasma*);
3. *e* where the word has *ae* (*presertim*, *sepe*, *adequate*), often an
   unread *ę* in the print;
4. a false *quu* (*quum*, which Lewis & Short calls incorrect);
5. a medieval spelling the corpus classicizes (*litera*, *nuncius*,
   *diffinitio*, *saltim*);
6. a spelling of the period that carries no sense of its own (*tanquam*,
   *nunquam*, *quicunque*, *loquutus*, *enuncio*). A form `-x` with edition
   `-y` changes an ending (`-cunque  -cumque`).

A form outside these classes is not changed, however odd it looks. The
standard is the headword's spelling: a variant Lewis & Short prints beside it
is not exempt by that alone (it prints *cēterus (caet-)* and *caelum
(coelum)* without comment). A **pair** is for a variant
that carries a real difference of usage between prints; no row is one now.
Scholastic and ecclesiastical spellings are kept even where
classical Latin differs (*intelligere*, *conditio*, *poenitentia*,
*obedientia*, *humidus*): they are the authors' own, not their printers'.

### Before you propose a row

- **Search for collisions.** A form is the *beginning* of a word unless it
  ends in `$`. `precis` also begins *precis*, the genitive of *prex*;
  `sepe` also begins *sepes* (hedge) and *sepelio*. Use `$` (whole word),
  a longer form, or a keep row beside the change row. Real forms that look
  like errors catch everyone: *allii* (*allium*, garlic) is not *alii*;
  *ipsammet* is an accusative, not a misspelling of *ipsamet*; *obicem*
  is from *obex*, not *obiicere*.
- **Give the evidence in the reason**: the class, and counts where you have
  them (`corpus presertim 2`, `Mastrius 1757, d. 1: tamquam 24 / tanquam 7`).
- **Other languages are left alone.** Latin works quote French, Italian, German,
  Spanish and English. The code finds such a passage by its function words and
  applies no row in it. A short title without one (*Études philosophiques*) is not
  seen: add a keep row for a form that is only foreign (*autorité*).
- **Record what you leave out.** A proposal not taken gets a `# not taken:` line
  with its reason at the end of the list, so that no one has to guess later.
- **Add a test and run them**: `python3 -m pytest tests/test_house.py`. The
  list must parse (a malformed row refuses the whole list), and
  `test_shipped_list_parses_and_guards_the_known_traps` holds the traps
  above. Add to it a word each new row must change and one it must leave
  alone: the `proof` check asks every pull request for a test that fails
  without its change.

`python3 -m exscriptor.house candidates --lexicon <your lexicon>` lists
variant pairs a text has both of that the list does not decide yet: a good
place to start (see the README).

### Opening the pull request

Fork the repository, put the rows and their test on a branch, and open a
pull request. An agent (Claude Code, Codex) can do all of it from a
spreadsheet or a list of your decisions: point it at this file.

Three checks run: `pytest`, `proof`, and `guardrail`. `guardrail` stays red
on purpose. The spelling list is editorial policy that no test can judge,
and a pull request from a fork is never merged automatically: the maintainer
reads every row and merges it.

### What happens after a merge

The list is versioned with the code: every `preflight` report names the sha
of the list it used. Vetera Novis re-checks its
published works against a new list and stages the corrections; a row you
add fixes every work that has the form, not only yours.
