"""look.py: what a reader of the pages needs: tmp/look-N.png (the pages side by side) and the text, line by line, each with
its differences from the scan's OCR (ours|scan). Errors planted in what is shown measure the reader: fix.py counts them."""
import json, os, random, re, sys, unicodedata
from PIL import Image
from exscriptor.greek_pages import merge as M, witness as W
from exscriptor.greek_pages.forms import *
SMALL = {'δὲ', 'τε', 'μὲν', 'καὶ', 'γὰρ', 'τὸ', 'τῆς', 'τῶν', 'μὴ', 'οὖν', 'οὐ'}


def plant(p, lines, rnd, n):
    """(the lines with n errors put in, [(line, kind, character offset in the shown line, shown, was)])"""
    out = []; lines = list(lines); used = set()
    for kind in rnd.sample(['accent', 'accent', 'breathing', 'stop', 'stop', 'letter', 'letter', 'small', 'subscript', 'accent'], n):
        for _ in range(400):
            n = rnd.randrange(len(lines)); ws = lines[n].split(' '); i = rnd.randrange(len(ws)); w = ws[i]; d = nfd(w); v = None
            if n in used or not d.strip('*'): continue
            if kind == 'accent':
                for a, b in ((C, A), (A, C), (G, A), (A, G)):
                    if a in d and rnd.random() < .5: v = nfc(d.replace(a, b, 1)); break
            elif kind == 'breathing' and ('\u0313' in d or '\u0314' in d): v = nfc(d.translate({0x313: 0x314, 0x314: 0x313}))
            elif kind == 'stop' and w[-1] in ',.·': v = w[:-1] + rnd.choice([c for c in ('', ',', '.', '·') if c != w[-1]])
            elif kind == 'letter' and len(w) > 4:
                for a, b in rnd.sample([('ειν', 'ει'), ('ων', 'ον'), ('ον', 'ων'), ('αι', 'ας'), ('ου', 'ων'), ('τα', 'το'), ('ην', 'η'), ('οι', 'αι'), ('ει', 'οι')], 9):
                    if a in d[2:]: v = nfc(d[:2] + d[2:].replace(a, b, 1)); break
            elif kind == 'small' and w in SMALL: v = ''
            elif kind == 'subscript' and '\u0345' in d: v = nfc(d.replace('\u0345', ''))
            if v is None or v == w or i == len(ws) - 1 and not v: continue
            at = len(' '.join(ws[:i])) + bool(i); ws[i] = v; lines[n] = ' '.join(x for x in ws if x); used.add(n); out.append((n + 1, kind, at, v, w)); break
    return lines, out


def opens(p):
    """the lines of the page that open a paragraph (¶), a lemma (L) or are verse (>)"""
    out, q, n, gap = {}, None, 0, ''
    for l in open('text/grc.txt').read().split('\n'):
        if l.startswith('{{'): q = l[2:-2]; n = 0; continue
        if not l: gap = gap or '¶'; continue
        if l.startswith('== '): gap = 'L ' + l[3:]; continue
        if q == str(p): n += 1; out[n] = gap + ('>' if l[0] == '>' else '')
        gap = ''
    return out


def show(p, lines):
    print(f'=== {p}'); O = opens(p)
    F = {}
    for n, x, y in W.compare(p, lines):
        y = ' '.join(M.known(w) for w in y.split()); cx, cy = [' '.join(M.core(w)[1] for w in s.split()) for s in (x, y)]
        if (cx, cy) in M.NOISE or (cx, cy) in {('ἡ', 'ἢ'), ('Στωικοὶ', 'Στωϊκοὶ')}: continue
        if x and y and cx == cy:
            lo, hi, no = x[-1] in ',.', x[-1] == '·', x[-1] not in ',.;·'
            if lo and y[-1] in ',.' or hi and y[-1] in '\":·΄’᾽\';' or no and y[-1] not in ',.;:·"' or x[-1] == ';' and y[-1] in ':;': continue
        if len(cy) > 60 or (not x and not re.search(r'\w\w', y)): y = y[:60] if len(cy) > 60 and x == '' else y[:40]
        if not x and not re.search(r'\w\w', y): continue
        if x and y and len(x.split()) == len(y.split()) and all(M.fr(a) >= 20 and M.fr(b) < 3 for a, b in zip(cx.split(), cy.split())) : continue
        F.setdefault(n, []).append(f'{x}|{y}')
    for n, l in enumerate(lines, 1): print(str(n) + O.get(n, ''), l + ('   ## ' + ' ; '.join(F[n]) if n in F else ''))


def main():
    """look.py PAGE...: an image for each two pages; two errors are planted in each page as shown; fix.py knows them"""
    P = W.pages(); a = list(map(int, sys.argv[1:])); seen = json.load(open('tmp/shown.json')) if os.path.exists('tmp/shown.json') else {}
    for two in (a[i:i + 2] for i in range(0, len(a), 2)):
        ims = []
        for p in two:
            L, rows = plant(p, P[p], random.Random(f'{os.path.basename(os.getcwd())}-{p}'), 2); seen[str(p)] = {'lines': L, 'plants': rows}
            show(p, L); im = Image.open(f'tmp/body/{p:03d}.png'); w = 1150; ims.append(im.resize((w, int(w * im.size[1] / im.size[0])), Image.LANCZOS))
        s = Image.new('L', (1160 * len(ims), max(i.size[1] for i in ims)), 255)
        for k, i in enumerate(ims): s.paste(i, (1160 * k, 0))
        s.save(f'tmp/look-{two[0]}.png')
    json.dump(seen, open('tmp/shown.json', 'w'), ensure_ascii=False)


if __name__ == '__main__': main()
