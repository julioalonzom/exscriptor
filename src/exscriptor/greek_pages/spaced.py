"""spaced.py: which words the print sets in spaced type, from the width of Tesseract's word boxes: each letter's own width is fitted by least
squares over the book, and what a word has over the sum, per gap, says spaced or not; a two-state chain smooths it along the text.
words(p) -> [(ocr word joined at line ends, spaced)] in the order of witness.ocr_words."""
import json, sys, numpy as np, unicodedata
from exscriptor.greek_pages import before_reading, witness as W
STOP = ',.;:·"\'’᾽“‘”-'
base = lambda w: [c for c in unicodedata.normalize('NFD', w.replace('ϑ', 'θ').replace('χ', 'κ')) if c.isalpha() or c in STOP]


def fit():
    rows, y = [], []; idx = {}
    for p in sorted(W.pages())[::3]:
        for w, b in W.ocr_words(p):
            L = base(w)
            if 3 <= len(L) <= 14: rows.append(L); y.append(b[2])
    for L in rows:
        for c in L: idx.setdefault(c, len(idx))
    A = np.zeros((len(rows), len(idx) + 1)); y = np.array(y, float)
    for i, L in enumerate(rows):
        for c in L: A[i, idx[c]] += 1
        A[i, -1] = 1
    keep = np.ones(len(y), bool)
    for _ in range(12):
        x = np.linalg.lstsq(A[keep], y[keep], rcond=1e-3)[0]; r = y - A @ x; keep = (r < 14) & (r > -25)
    return idx, x


def gaps(p, m):
    idx, x = m; out = []
    for w, b in W.ocr_words(p):
        L = base(w); n = sum(c.isalpha() for c in L)
        out.append(None if n < 2 or any(c not in idx for c in L) else ((b[2] - sum(x[idx[c]] for c in L) - x[-1]) / (n - 1), n - 1))
    return out


def chain(g, mu=(-.5, 6), sd=2.6, stay=(.985, .9)):
    S = np.array([0., -3.]); B = []
    T = np.log([[stay[0], 1 - stay[0]], [1 - stay[1], stay[1]]])
    for v in g:
        q = S[:, None] + T; B.append(q.argmax(0)); S = q.max(0)
        if v: S = S + [-min(((v[0] - m) * v[1] ** .5 / sd) ** 2 / 2, 9) for m in mu]
    s = int(S.argmax()); out = []
    for b in reversed(B): out.append(s); s = int(b[s])
    return out[::-1]


def words(p, m):
    return list(zip([w for w, _ in W.ocr_words(p)], chain(gaps(p, m))))


def mark(path='text/grc.txt'):
    """put *...* round the spaced runs in the commentary (a lemma is spaced whole, and is not marked); once"""
    import re
    from difflib import SequenceMatcher
    m = fit(); src = open(path).read().split('\n'); page = 0; T = {}; lemma = False; skip = set()
    for i, l in enumerate(src):
        if q := re.fullmatch(r'\{\{(\d+)\}\}', l): page = int(q[1]); continue
        if l.startswith('== '): lemma = True; seen = False; continue
        if not l:
            if lemma and seen: lemma = False
            continue
        if lemma: seen = True; skip.add(i)
        T.setdefault(page, []).append(i)
    runs = 0
    for p, ii in T.items():
        tok = []                                                     # (line, index in line, text joined at the line end)
        L = {i: src[i].split(' ') for i in ii}
        for i in ii:
            for k, w in enumerate(L[i]):
                if not re.search(r'\w', w): continue
                if tok and re.search(r'\w-$', tok[-1][2]) and tok[-1][0] == i - 1: tok[-1] = (*tok[-1][:2], tok[-1][2][:-1] + w, (i, k)); continue
                tok.append((i, k, w, (i, k)))
        O = words(p, m); z = [None] * len(tok)
        for a, b, n in SequenceMatcher(None, [W.fold(t[2]).strip(',.;') for t in tok], [W.fold(w).strip(',.;') for w, _ in O], autojunk=False).get_matching_blocks():
            for q in range(n): z[a + q] = O[b + q][1]
        for q in range(len(z)):
            if z[q] is None:
                nx = next((v for v in z[q:] if v is not None), 0); z[q] = int(bool(z[q - 1] and nx)) if q else 0
        z = [0 if t[0] in skip else v for t, v in zip(tok, z)]
        q = 0
        while q < len(z):
            if not z[q]: q += 1; continue
            e = q
            while e + 1 < len(z) and z[e + 1] and tok[e + 1][0] - tok[e][3][0] < 2: e += 1
            w = re.sub(r'\W', '', tok[q][2])
            if e == q and (len(w) < 5 or not w.islower()): q += 1; continue       # one short or capital word: the measure is not sure, the eye decides
            i, k = tok[q][:2]; j, h = tok[e][3]; runs += 1
            L[j][h] = re.sub(r'([,.;·)’”]*)$', r'*\1', L[j][h], count=1); L[i][k] = re.sub(r'^([(‘“]*)', r'\1*', L[i][k], count=1); q = e + 1
        for i in ii: src[i] = ' '.join(L[i])
    open(path, 'w').write('\n'.join(src)); print(runs, 'runs')


if __name__ == '__main__':
    m = fit(); g = [v[0] for p in sorted(W.pages())[::9] for v in gaps(p, m) if v and v[1] > 4]
    if sys.argv[1:] == ['mark']: before_reading('spaced mark'); sys.exit(mark())
    print(np.histogram(g, bins=np.arange(-8, 20, 1)))
    for p in map(int, sys.argv[1:]):
        o = ''; s = 0
        for w, z in words(p, m): o += (' *' if z and not s else '* ' if s and not z else ' ') + w; s = z
        print(p, o, '\n')
