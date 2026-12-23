"""witness.py [PAGE ...]: text/grc.txt against Tesseract's reading of the page images (tmp/ocr, from ocr.py), word by word, accents and
punctuation included. Tesseract reads κ as χ and ϑ for θ: the pairs count as one letter. Prints the differences, line by line."""
import csv, re, sys, unicodedata
from difflib import SequenceMatcher
T = 'text/grc.txt'
MARKS = '‘’“”ʼ᾿῾᾽\'"`´΄'


def pages(path=T):
    P, p = {}, None
    for l in open(path):
        l = l.rstrip('\n')
        if m := re.fullmatch(r'\{\{(\d+)\}\}', l): p = int(m[1]); P[p] = []
        elif l and not l.startswith('== '): P[p].append(l.removeprefix('> '))
    return P


def fold(w):
    w = unicodedata.normalize('NFC', w).replace('ϑ', 'θ').replace('χ', 'κ').replace('ς', 'σ')
    w = w.translate(str.maketrans('', '', MARKS + '*[]⟨⟩<>|'))
    return w.replace('·', ';').replace('\u0387', ';').replace(':', ';')


def ocr(p):
    """[(line key, word, (x, y, w, h))], only lines with letters enough to be text"""
    L = {}
    for r in csv.DictReader(open(f'tmp/ocr/{p:03d}.tsv'), delimiter='\t', quoting=csv.QUOTE_NONE):
        if r['level'] == '5' and r['text'].strip(): L.setdefault((int(r['block_num']), int(r['par_num']), int(r['line_num'])), []).append((r['text'], tuple(int(r[k]) for k in ('left', 'top', 'width', 'height'))))
    out = []
    for k, ws in L.items():
        g = sum(c.isalpha() and c > 'Ͱ' for w, _ in ws for c in w)
        if g < 6 or g / max(1, len(ws)) < 1.9: continue
        out.append((k, ws))
    return out


def ocr_words(p):
    W = []; carry = None; L = ocr(p)
    # the numbers of the two line counts stand outside the lines
    R = sorted(b[0] + b[2] for _, ws in L for w, b in ws[-1:]); X = sorted(b[0] for _, ws in L for w, b in ws[:1])
    ends = sorted(b[0] + b[2] for _, ws in L for w, b in ws if len(w) > 3); right = ends[-len(L) // 3] if ends else 9999
    left = X[len(X) // 2] if X else 0
    for k, ws in L:
        ws = [(w, b) for w, b in ws if b[0] < right + 12 and (b[0] + b[2] > left - 25)]
        ws = [(w, b) for w, b in ws if not re.fullmatch(r'[\W\d]*\d+[\Wrνv]*|\W+', w)]
        for i, (w, b) in enumerate(ws):
            w = w.lstrip('|')
            if not i and carry: W[-1] = (W[-1][0] + w, W[-1][1]); carry = None; continue
            if i == len(ws) - 1 and re.search(r'\w-$', w): carry = True; w = w[:-1]
            W.append((w, b))
    return W


def compare(p, lines):
    A = [(w, n) for n, l in enumerate(lines, 1) for w in l.split()]
    # join a word divided at our line's end
    B = []
    for w, n in A:
        if B and re.search(r'\w-$', B[-1][0]) and n == B[-1][1] + 1: B[-1] = (B[-1][0][:-1] + w, B[-1][1])
        elif re.search(r'\w', w): B.append((w, n))
    O = ocr_words(p); a = [fold(w) for w, _ in B]; o = [fold(w) for w, _ in O]
    out = []
    for t, i, j, k, l in SequenceMatcher(None, a, o, autojunk=False).get_opcodes():
        if t == 'equal': continue
        out.append((B[min(i, len(B) - 1)][1], ' '.join(w for w, _ in B[i:j]), ' '.join(w for w, _ in O[k:l])))
    return out


if __name__ == '__main__':
    P = pages()
    for p in map(int, sys.argv[1:]):
        D = compare(p, P[p]); print(f'== {p}: {len(D)} differences')
        for n, x, y in D: print(f'{n}\t{x}\t| {y}')
