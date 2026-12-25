"""ocr.py FIRST LAST [crop]: the body of each page image (pages/pg-NNN.jpg), without the running head and the apparatus,
as tmp/body/NNN.png, and Tesseract's Greek reading of it, word by word with its boxes, as tmp/ocr/NNN.tsv.

Tesseract reads a copy of the body at SCALE: archive.org's full-size scans are larger than its model reads best (Dexippus, 71 pages: 0.82 of the
letters agree with the open text at 3/4, 0.73 at full size). The boxes are written in the body's own pixels."""
import json, os, subprocess, sys
from multiprocessing import Pool
from PIL import Image


_C = json.loads(open('crop.json').read()) if os.path.exists('crop.json') else {}   # what the image does not show plainly, read off the page:
CUT = {int(k): v for k, v in _C.get('cut', {}).items()}      # page: the row where the text ends, its rule being too faint to find
UP = set(_C.get('up', []))                                   # pages where the running head's foot was taken for the first line's

SCALE = _C.get('scale', .75)


def head(band):
    """The row where the running head begins, in the ink of a page's middle band. Above row 100 only what is as tall as a line of type counts, not a
    speck or the scan's edge: Asclepius's head stands at row 60 to 90, and on 36 pages the first line of the text was cut off as the head."""
    return next((y for y in range(40, 700) if band[y:y + 18].min() > 3 or y >= 100 and band[y:y + 6].min() > 3), 150)


def body(p):
    import numpy as np
    im = Image.open(f'pages/pg-{p:03d}.jpg').convert('L'); a = np.asarray(im)[:, 60:-60]; H, W = a.shape
    bg = np.median(a, axis=1, keepdims=True); ink = (a < bg - 40)
    band = ink[:, int(W * .30):int(W * .5)].sum(1)                                      # a narrow band: a slanted scan still shows its line gaps
    # the rule over the apparatus: a thin, slightly slanted line, unbroken for 350 px or more, white above and below it
    cut = H
    for th, y in ((t, y) for t in (18, 9) for y in range(int(H * .3), H - 40)):
        faint = a[y - 4:y + 5, :W // 2] < bg[y - 4:y + 5] - th
        if faint[4].sum() < 40: continue
        r = faint.any(0)
        d = np.flatnonzero(np.diff(np.r_[0, r.astype(int), 0])); runs = d[1::2] - d[::2]
        if len(runs) and runs.max() > 350:
            i = int(runs.argmax()); x0, x1 = d[2 * i], d[2 * i + 1]
            if ink[y - 26:y - 10, x0:x1].sum() < 900 and ink[y + 12:y + 26, x0:x1].sum() < 900: cut = y - 10; break
    cut = CUT.get(p, cut)
    y = head(band)
    while band[y:y + 14].max() > 3: y += 1
    if y > 300: y = 150
    if p in UP: y -= 55
    im.crop((60, y + 6, W + 60, cut)).save(f'tmp/body/{p:03d}.png')
    return p, y, cut


def unscale(tsv, k):
    """Tesseract's table read on a copy k times the size, its boxes in the pixels of the original"""
    head, *rows = tsv.split('\n')
    rows = [r.split('\t') for r in rows]
    return '\n'.join([head] + ['\t'.join(r[:6] + [str(round(int(v) / k)) for v in r[6:10]] + r[10:]) for r in rows])


def one(p):
    r = body(p); im = Image.open(f'tmp/body/{p:03d}.png'); small = f'tmp/ocr/{p:03d}.png'
    im.resize((round(im.width * SCALE), round(im.height * SCALE)), Image.LANCZOS).save(small)
    subprocess.run(['tesseract', small, f'tmp/ocr/{p:03d}', '-l', 'grc_best', '--psm', '6', 'tsv'],
                   stderr=subprocess.DEVNULL, env=dict(os.environ, OMP_THREAD_LIMIT='1'))
    os.remove(small)
    with open(f'tmp/ocr/{p:03d}.tsv') as f: tsv = f.read()
    with open(f'tmp/ocr/{p:03d}.tsv', 'w') as f: f.write(unscale(tsv, SCALE))
    return r


if __name__ == '__main__':
    os.makedirs('tmp/body', exist_ok=True); os.makedirs('tmp/ocr', exist_ok=True)
    with Pool(int(os.environ.get('JOBS', 5))) as pool:                                 # JOBS=2 on a machine others are using
        for r in pool.imap(body if 'crop' in sys.argv else one, range(int(sys.argv[1]), int(sys.argv[2]) + 1)): print(*r, flush=True)
