"""merge.py: text/grc.txt (as extracted) and Tesseract's reading of the pages -> text/grc.txt with what the two settle by themselves, once.
Rules: a word no Greek file has gives way to the other witness's word, if that is known; a word only the scan has goes in, if known; an
acute inside a clause becomes a grave (the accent law) unless the scan too has the acute. The rest is left for the eye: tmp/flags.tsv.
Every change is in merge-log.tsv (page, line, was, is, why)."""
import itertools, json, re, sys, unicodedata
from difflib import SequenceMatcher
from exscriptor.greek_pages.forms import *
from exscriptor.greek_pages import before_reading, witness as W
LEX = json.load(open('tmp/lexicon.json')); fr = lambda w: LEX.get(norm(w), 0)
CORE = re.compile(r"^([^\w]*)(.*?)([^\w]*)$", re.S)

# what Tesseract makes of these words again and again
NOISE = {('δὲ', 'ὃὲ'), ('δὲ', 'ὃς'), ('δὲ', 'ὃξ'), ('δὲ', 'ὃ'), ('ὁ', 'ὃ'), ('ὁ', 'ὅ'), ('αἱ', 'αἵ'), ('οἱ', 'οἵ'), ('ἡ', 'ἥ'), ('ἡ', 'ἣ'), ('ἢ', 'ἣ'), ('τὰς', 'τὸς'), ('γὰρ', 'τὰρ'), ('ὂν', 'ὃν'), ('ἦν', 'ἣν'), ('ὢν', 'ὧν')}


def core(w): return CORE.match(w).groups()


def known(w):
    """an OCR word in the library's letters: ϑ is θ, and χ is κ or χ, whichever makes a known word"""
    w = nfc(re.sub('[᾿’](?=[ΑΕΗΙΟΥΩ])', '', w.replace('ϑ', 'θ').replace('Ϊ', 'ἵ')) if not re.match('[᾿’][ΑΕΗΙΟΥΩ]', w) else w[1] + '\u0313' + w[2:].replace('ϑ', 'θ')); k = [i for i, c in enumerate(w) if c == 'χ']
    if not k or len(k) > 5: return w
    best = (fr(core(w)[1]), w)
    for pick in itertools.product('κχ', repeat=len(k)):
        v = list(w)
        for i, c in zip(k, pick): v[i] = c
        v = ''.join(v); best = max(best, (fr(core(v)[1]) + .5 * (pick == ('κ',) * len(k)), v))
    return best[1]


def grave(w):
    d = nfd(w); i = d.rfind(A); return nfc(d[:i] + G + d[i + 1:])


def main():
    src = open('text/grc.txt').read().split('\n'); log, flags = [], []; page = n = 0; where = {}
    for i, l in enumerate(src):
        if m := re.fullmatch(r'\{\{(\d+)\}\}', l): page, n = int(m[1]), 0
        elif l and not l.startswith('== '): n += 1; where[page, n] = i
    P = W.pages()
    for p, lines in P.items():
        toks = [[[w] for w in l.split()] for l in lines]                       # each token: [text]; insertions go into the list after
        B = [(li, wi) for li, t in enumerate(toks) for wi, w in enumerate(t) if re.search(r'\w', w[0])]
        # a word divided at our line's end stays two tokens: join for comparison
        Bw, idx = [], []
        for li, wi in B:
            w = toks[li][wi][0]
            if Bw and re.search(r'\w-$', Bw[-1]) and idx[-1][0] == li - 1: Bw[-1] = Bw[-1][:-1] + w; continue
            Bw.append(w); idx.append((li, wi))
        O = [known(w) for w, _ in W.ocr_words(p)]
        a, o = [W.fold(w) for w in Bw], [W.fold(w) for w in O]; ins = []
        def put(k, new, why):
            li, wi = idx[k]; old = toks[li][wi][0]
            if old.endswith('-') or Bw[k] != old: flags.append((p, li + 1, Bw[k], new, 'divided')); return
            toks[li][wi][0] = new; log.append((p, li + 1, old, new, why))
        for t, i, j, k, l in SequenceMatcher(None, a, o, autojunk=False).get_opcodes():
            if t == 'equal': continue
            if t == 'insert':
                ws = [core(w)[1] for w in O[k:l]]
                li, wi = idx[max(i - 1, 0)]
                if all(fr(w) >= 20 and (len(w) > 1 or w in 'ὁἡὃἢᾧὦᾖὅ') for w in ws) and (len(ws) > 1 or len(ws[0]) > 1): ins.append((li, wi if i else -1, ' '.join(O[k:l])))
                else: flags.append((p, li + 1, '', ' '.join(O[k:l]), 'only in the scan'))
                continue
            if t == 'delete': flags.append((p, idx[i][0] + 1, ' '.join(Bw[i:j]), '', 'not in the scan reading')); continue
            if j - i == l - k:
                for q in range(j - i):
                    x, y = Bw[i + q], O[k + q]; li = idx[i + q][0] + 1
                    if a[i + q] == o[k + q]: continue
                    (xa, xc, xb), (ya, yc, yb) = core(x), core(y)
                    if W.fold(xc) != W.fold(yc) and norm(xc) != norm(yc):
                        fx, fy = fr(xc), fr(yc)
                        near = SequenceMatcher(None, plain(xc), plain(yc)).ratio() > .5
                        if fx < 2 and fy >= 3 and near and len(plain(yc)) >= len(plain(xc)) - 1 and not xc.endswith('ʼ') and 'ʼ' not in xb and not (xc[0] in 'ΑΕΗΙΟΥΩ' and yc[0].islower()): put(i + q, xa + yc + xb, 'not a word: the scan has one')
                        elif fx >= 2 and fy < 2: pass
                        elif (xc, yc) in NOISE or fy < 2 and fx < 2 and plain(xc) == plain(yc): pass
                        else: flags.append((p, li, x, y, 'word'))
                    pa, pb = W.fold(xb).replace('.', ','), W.fold(yb).replace('.', ',')
                    if bool(pa) != bool(pb): flags.append((p, li, x, y, 'stop'))
                continue
            x, y = Bw[i:j], O[k:l]
            if W.fold(''.join(x)) == W.fold(''.join(y)): flags.append((p, idx[i][0] + 1, ' '.join(x), ' '.join(y), 'word division')); continue
            if sum(fr(core(w)[1]) >= 2 for w in x) == len(x) and any(fr(core(w)[1]) < 2 for w in y) and len(y) <= len(x): flags.append((p, idx[i][0] + 1, ' '.join(x), ' '.join(y), 'words')); continue
            flags.append((p, idx[i][0] + 1, ' '.join(x), ' '.join(y), 'words'))
        for li, wi, s in sorted(ins, reverse=True):
            toks[li].insert(wi + 1, [s]); log.append((p, li + 1, '', s, 'only in the scan: put in'))
        for li, t in enumerate(toks):
            i = where[p, li + 1]; v = '> ' if src[i].startswith('> ') else ''
            src[i] = v + ' '.join(w[0] for w in t)
    # the accent law
    page = n = 0
    for i, l in enumerate(src):
        if m := re.fullmatch(r'\{\{(\d+)\}\}', l): page, n = int(m[1]), 0; continue
        if not l or l.startswith('== '): continue
        n += 1; nxt = next((x for x in src[i + 1:i + 4] if x and not x.startswith(('{{', '== '))), '')
        if l.endswith('-'): continue
        two = l + ' ' + (nxt.split()[0] if nxt and src[i + 1] else '')
        for w, what in law(two):
            if what == 'acute inside the clause':
                l2 = re.sub(rf'(?<!\w){re.escape(w)}(?!\w)(?=[ ]|$)', grave(w), l, count=1)
                if l2 != l: log.append((page, n, w, grave(w), 'accent law')); l = l2
        src[i] = l
    open('text/grc.txt', 'w').write('\n'.join(src))
    for f, rows in (('merge-log.tsv', log), ('tmp/flags.tsv', flags)): open(f, 'w').write('\n'.join('\t'.join(map(str, r)) for r in rows) + '\n')
    import collections
    print(collections.Counter(r[4] for r in log), collections.Counter(r[4] for r in flags))


if __name__ == '__main__':
    before_reading('merge')
    main()
