"""Greek word forms with their accents: norm(), the lexicon (tmp/lexicon.json, built from the open Greek files in tmp/lex) and the accent law."""
import collections, glob, json, re, sys, unicodedata
WORD = re.compile('[\u0386\u0388-\u03ff\u1f00-\u1fff\u0300-\u036f]+')
G, A, C = '\u0300', '\u0301', '\u0342'
nfd = lambda s: unicodedata.normalize('NFD', s)
nfc = lambda s: unicodedata.normalize('NFC', s)
plain = lambda w: ''.join(c for c in nfd(w.lower()) if not unicodedata.combining(c)).replace('ς', 'σ')


def norm(w):
    """the dictionary form: a grave becomes an acute, the second accent an enclitic throws back is dropped"""
    d = nfd(w.lower()).replace(G, A); n = sum(d.count(x) for x in (A, C))
    if n > 1: i = d.rfind(A); d = d[:i] + d[i + 1:]
    return nfc(d)


def build():
    """{form: count}: the carefully typed Perseus files (Plato, Aristotle, Plutarch ...) count ten times; the First1K files are OCR, so a
    form that is under a twelfth of its commonest accentuation (« τοὐ », « ἀπλῶς », « κτὰ ») is a misreading, not a form"""
    n, best = collections.Counter(), collections.Counter()
    for f in glob.glob('tmp/lex/*.xml'):
        t = open(f).read(); t = re.sub(r'<note.*?</note>|<teiHeader.*?</teiHeader>|<[^>]+>', ' ', t, flags=re.S)
        for w in WORD.findall(nfc(t)): n[norm(w)] += 10 if 'perseus' in f else 1
    for w, c in n.items(): best[plain(w)] = max(best[plain(w)], c)
    L = {w: c for w, c in n.items() if c > 2 and c * 12 >= best[plain(w)] or c >= 200}
    for w in ('τοὐ', 'κτὰ', 'κτά', 'πλατῶν', 'ἀπλῶς'): L.pop(w, 0)
    json.dump(L, open('tmp/lexicon.json', 'w'), ensure_ascii=False); print(len(n), 'forms', len(L), 'kept')

ENCLITIC = {'τισ', 'τι', 'τινοσ', 'του', 'τινι', 'τω', 'τινα', 'τινεσ', 'τινων', 'τισι', 'τισιν', 'τινασ', 'τινε', 'που', 'ποθι', 'πη', 'ποι', 'ποθεν', 'ποτε', 'πω', 'πωσ', 'γε', 'τε', 'τοι', 'νυν', 'περ',
            'μου', 'μοι', 'με', 'σου', 'σοι', 'σε', 'οι', 'ε', 'σφισι', 'ειμι', 'εστι', 'εστιν', 'εσμεν', 'εστε', 'εισι', 'εισιν', 'φημι', 'φησι', 'φησιν', 'φαμεν', 'φατε', 'φασι', 'φασιν'}
ATONIC = {'ὁ', 'ἡ', 'οἱ', 'αἱ', 'ἐν', 'εἰς', 'ἐς', 'ἐκ', 'ἐξ', 'εἰ', 'ὡς', 'οὐ', 'οὐκ', 'οὐχ'}
VOW = 'αεηιουω'


def law(line):
    """[(word, what)] of the words of a line that break the rules of accent, seen from the word that follows"""
    out = []; ms = list(WORD.finditer(line))
    for i, m in enumerate(ms):
        w = m[0]; d = nfd(w); low = nfc(d.lower()); nx = ms[i + 1] if i + 1 < len(ms) else None
        gap = line[m.end():nx.start() if nx else len(line)]
        if re.match('[ʼʹ]', gap) or not plain(w):
            continue
        acc = [c for c in d if c in (G, A, C)]; p = plain(w); encl_next = nx is not None and not re.search('[,.;·:]', gap) and plain(nx[0]) in ENCLITIC and not (C in nfd(nx[0]))
        nb = sum(c in '\u0313\u0314' for c in d)
        if p[:1] in VOW + 'ρ' and nb == 0 and p[0] != 'ρ' or p[:1] == 'ρ' and nb == 0 or p[:1] not in VOW + 'ρ' and nb: out.append((w, 'breathing'))
        if nb > 1 and 'ρρ' not in p: out.append((w, 'breathing'))
        if not acc:
            if low not in ATONIC and p not in ENCLITIC and len(p) > 1: out.append((w, 'no accent'))
            continue
        # accent on the last syllable?
        i0 = max(d.rfind(x) for x in (G, A, C)); tail = d[i0 + 1:]
        last = not any(c.lower() in VOW for c in tail)
        stop = bool(re.match(r"\s*['’”)]*\s*[,.;·:]", gap)) or nx is None
        if len(acc) == 1 and last:
            if acc[0] == G and re.match(r"[’”)]*[.;·:,]", gap): out.append((w, 'grave before a stop'))
            if acc[0] == G and encl_next and plain(nx[0]) not in ('του', 'τω', 'οι', 'ε'): out.append((w, 'grave before an enclitic'))
            if acc[0] == A and nx is not None and not encl_next and not re.search("[,.;·:’”)(—]", gap) and p not in ('τισ', 'τι', 'τιν'): out.append((w, 'acute inside the clause'))
        if G in acc and not last: out.append((w, 'grave inside the word'))
        if len(acc) > 1 and not encl_next: out.append((w, 'two accents'))
    return out


if __name__ == '__main__': build()
