"""An open Greek file of a printed edition, corrected against the page images: Tesseract as second witness, then a reader's eye.

Run in a work directory with `text/grc.txt` (`{{17}}` a page, `== 16a3` a lemma, `*…*` spaced type; `exscriptor.cag extract` writes it) and the page
images `pages/pg-NNN.jpg`, in this order, each as `python3 -m exscriptor.greek_pages.<name>`:

    forms            the lexicon tmp/lexicon.json, from open Greek files put in tmp/lex
    ocr FIRST LAST   the page bodies and Tesseract's reading of them (needs the tesseract program and its grc_best model)
    merge            what the two witnesses settle by themselves; once
    spaced mark      the print's spaced type, as *…*; once
    look PAGE ...    a page's image beside its text, with two errors planted to measure the reader
    fix < FILE       the reader's corrections, logged, the planted errors taken out and counted
    zoom PAGE:LINE   printed lines enlarged
    witness PAGE ... the text against Tesseract's, word by word
    screens          the whole text: brackets, stars, accents, breathings, unknown words

merge and spaced mark refuse to run once the reading has begun: they would undo it. Needs `pip install 'exscriptor[greek]'`.
"""
import os


def before_reading(name):
    """Stops a step that rewrites the text from the machine's witnesses when a reader has already corrected it."""
    if os.path.exists('reading-log.tsv') and os.path.getsize('reading-log.tsv'):
        raise SystemExit(f'{name}: reading-log.tsv holds a reader\'s corrections, and this step would undo them; correct with fix.py')
