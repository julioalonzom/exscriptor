"""screens.py: the whole-text screens on text/grc.txt; prints what is left to look at. Each hit: page, line in the file, what, the line."""
import collections, json, re, sys
from exscriptor.greek_pages.forms import law, norm, plain, WORD, nfd, C
T = open('text/grc.txt').read().split('\n'); L = json.load(open('tmp/lexicon.json')); page = 0; H = collections.defaultdict(list); paras = []; cur = []
RX = {'latin or digit': r'[A-Za-z0-9#;](?<!;)', 'space before a stop': r' [,.·;:’”)]', 'space after an opening': r'[‘“(] ', 'odd mark': r'[^\w\s,.;·’‘“”ʼ()—⟨⟩\[\]*|\-\u0300-\u036f]', 'doubled word': r'(?<![\w*])([\w]{2,}) \1(?![\w])',
      'epsilon/omicron with a tilde': '[εοΕΟ]\u0342', 'stops together': r'[,.·;]{2}|[,.·;] ?[,.·;]', 'no space after a stop': r'[,.·;:][\w‘“(]', 'one-word italics': r'\*[\w]+\*', 'star with space': r'\* \*|(?<=\s)\*(?=\s)', 'crasis': r'\bκἀν\b', 'elision mark ’ after a letter inside a word': r'\w’\w', 'hyphen inside': r'\w-\w'}
for i, l in enumerate(T, 1):
    if m := re.fullmatch(r'\{\{(\d+)\}\}', l): page = int(m[1]); continue
    if l.startswith('== '): cur and paras.append(cur); cur = []; continue
    if not l: cur and paras.append(cur); cur = []; continue
    if l.startswith('|'): continue
    s = l.removeprefix('> '); cur.append((page, i, s))
    for k, r in RX.items():
        for m in re.finditer(r, s): H[k].append((page, i, m[0], s))
cur and paras.append(cur)
join = lambda P: re.sub(r'(\w)- ', r'\1', ' '.join(s for _, _, s in P))
for P in paras:
    s = join(P); at = P[0][:2]
    for a, b in ('()', '⟨⟩', '[]', '“”'):
        d = 0
        for m in re.finditer(re.escape(a) + '|' + re.escape(b), s):
            d += 1 if m[0] == a else -1
            if d not in (0, 1): H['unpaired ' + a + b].append((*at, m[0], s[max(0, m.start() - 60):m.end() + 40])); d = max(0, min(1, d))
        if d: k = s.rfind(a); H['unpaired ' + a + b].append((*at, 'open', s[max(0, k - 40):k + 60]))
    if s.count('*') % 2: H['odd stars'].append((*at, '*', s[:80]))
    for w, why in law(s.replace('*', '')): 
        k = s.find(w); 
        if not re.match('[A-Z]', w): H['law: ' + why].append((*at, w, s[max(0, k - 30):k + 50]))
    for m in WORD.finditer(s):
        w = m[0]
        if s[m.end():m.end() + 1] in ('ʼ', '’') or norm(w) in L: continue
        H['unknown'].append((*at, w, s[max(0, m.start() - 25):m.end() + 25]))
want = sys.argv[1:]
for k, v in H.items():
    print(f'### {k}: {len(v)}')
    if want and any(x in k for x in want): print('\n'.join(f'{p} {i} «{w}» {s}' for p, i, w, s in v))
