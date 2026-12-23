"""zoom.py PAGE:N[:M] ... : the N-th (to M-th) line of the page's text as printed, enlarged, stacked in tmp/zoom.png. The line is found on
the image as the one Tesseract read most like ours, so a heading, a gap or a slanted scan does not shift it."""
import sys
from difflib import SequenceMatcher
from exscriptor.greek_pages import witness as W


def box(p, line):
    """(top, bottom) of the printed line in the body crop"""
    f = lambda s: ''.join(W.fold(w) for w in s.split())
    k, ws = max(W.ocr(p), key=lambda l: SequenceMatcher(None, f(line), f(' '.join(w for w, _ in l[1])), autojunk=False).ratio())
    return min(b[1] for _, b in ws), max(b[1] + b[3] for _, b in ws)


def main(args):
    from PIL import Image
    P = W.pages(); out = []
    for a in args:
        p, n, m = (lambda f: (f[0], f[1], f[-1]))([int(x) for x in a.split(':')]); im = Image.open(f'tmp/body/{p:03d}.png').convert('L')
        B = [box(p, P[p][i - 1]) for i in range(n, m + 1)]
        out.append(im.crop((0, max(0, min(t for t, _ in B) - 16), im.size[0], max(b for _, b in B) + 16)))
    s = Image.new('L', (max(i.size[0] for i in out), sum(i.size[1] + 8 for i in out)), 0); y = 0
    for i in out: s.paste(i, (0, y)); y += i.size[1] + 8
    s.save('tmp/zoom.png'); print(s.size)


if __name__ == '__main__': main(sys.argv[1:])
