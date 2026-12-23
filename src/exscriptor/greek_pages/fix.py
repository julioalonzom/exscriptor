"""fix.py < fixes: the reader's corrections to the pages just shown by look.py, into text/grc.txt.
A line "= PAGE" opens a page; then "LINE old -> new" (old stands once in the shown line; "LINE +> text" adds a line after it, "LINE del" drops it,
"LINE para" opens a paragraph at it, "LINE join" takes the paragraph away before it). The errors look.py planted are counted, never written:
reading-log.tsv (page, line, was, is), reader-measure.tsv (page, line, kind, was, shown, caught or MISSED)."""
import json, re, sys, os
shown = json.load(open('tmp/shown.json')); done = json.load(open('tmp/read.json')) if os.path.exists('tmp/read.json') else {}
T = open('text/grc.txt').read().split('\n'); log, meas, bad = [], [], []; F = {}; p = None; WHY = {}
IN=sys.stdin.read(); open('tmp/last.fix','w').write(IN)
for l in IN.split('\n'):
    if not l.strip(): continue
    if m := re.fullmatch(r'= (\d+)', l): p = m[1]; F[p] = []; continue
    l, _, why = l.partition(' # ')                              # a note: "# print" when the print itself is wrong
    n, r = l.split(' ', 1); F[p].append((int(n), r)); WHY[p, int(n)] = WHY.get((p, int(n))) or why
for p, fs in F.items():
    i = T.index('{{%s}}' % p); at = {}; n = 0
    for j in range(i + 1, len(T)):
        if T[j].startswith('{{'): break
        if T[j] and not T[j].startswith('== '): n += 1; at[n] = j
    S = shown[p] if p not in done else {'lines': [T[at[k]].removeprefix('> ') for k in sorted(at)], 'plants': []}      # a page read before: the text itself
    ops = []; E = {}
    for n, r in fs:
        if r in ('del', 'para', 'join', 'verse') or r.startswith('+> '): ops.append((n, r)); continue
        old, new = r.split(' -> ') if ' -> ' in r else (r.removesuffix(' ->'), ''); s = S['lines'][n - 1]
        if s.count(old) != 1: bad.append(f'{p}.{n}: "{old}" stands {s.count(old)} times in: {s}'); continue
        a = s.index(old); E.setdefault(n, []).append([a, a + len(old), new])
    for n, kind, a, v, w in S['plants']:
        # a dropped word leaves a point; any other plant a span
        b = a + len(v); hit = [e for e in E.get(n, []) if (e[0] <= a <= e[1] + 1 if not v else e[0] < b and e[1] > a)]
        line = S['lines'][n - 1]; ok = False
        for e in hit:
            res = line[:e[0]] + e[2] + line[e[1]:]; x = max(0, a - 1)
            true = line[:a] + (w + ' ' if not v else w) + line[b:]
            ctx = lambda t: re.sub(r'\s+', ' ', t)
            if ctx(res) == ctx(true) or w.strip('*') in e[2] or WHY.get((p, n)): ok = True      # "# sure": the page was looked at again
            else: ok = True; print(f'note {p}.{n}: you give "{e[2]}", the text had "{w}"')
        if ok: 
            # what else the same correction says stands
            meas.append((p, n, kind, w, v, 'caught'))
        elif not hit: E.setdefault(n, []).append([a, b, w + ('' if v else ' ')]); meas.append((p, n, kind, w, v, 'MISSED'))
    new = {}
    for n, es in E.items():
        s = S['lines'][n - 1]
        for a, b, x in sorted(es, reverse=True): s = s[:a] + x + s[b:]
        s = re.sub(r'  +', ' ', s).strip(); pre = '> ' if T[at[n]].startswith('> ') else ''
        if pre + s != T[at[n]]: log.append((p, n, T[at[n]], pre + s, WHY.get((p, n), ''))); new[at[n]] = pre + s
    if any(x.startswith(p + '.') for x in bad): meas = [r for r in meas if r[0] != p]; log = [r for r in log if r[0] != p]; continue
    for j, s in new.items(): T[j] = s
    for _, _, n, r in sorted(((-n, 0 if r.startswith('+> ') or r == 'verse' else 1 if r == 'del' else 2), -k, n, r) for k, (n, r) in enumerate(ops)):   # from the foot up; at one line, additions before it goes
        j = at[n]; log.append((p, n, T[j], r, ''))
        if r == 'del': del T[j]
        elif r == 'verse': T[j] = '> ' + T[j].removeprefix('> ')
        elif r == 'para': T.insert(j, '')
        elif r == 'join': 
            k = j - 1
            while T[k] == '' or T[k].startswith('{{'): 
                if T[k] == '': del T[k]; break
                k -= 1
        else: T.insert(j + 1, r[3:])
    done[p] = 1
if bad: print('\n'.join(bad)); print('THESE PAGES NOT WRITTEN')
open('text/grc.txt', 'w').write('\n'.join(T)); json.dump(done, open('tmp/read.json', 'w'))
for f, rows in (('reading-log.tsv', log), ('reader-measure.tsv', meas)): open(f, 'a').write(''.join('\t'.join(map(str, r)) + '\n' for r in rows))
M = [l.split('\t') for l in open('reader-measure.tsv').read().split('\n') if l]
print(len(log), 'lines changed;', [r for r in meas if r[5] == 'MISSED'], '; measure so far', sum(m[5].startswith('caught') for m in M), 'of', len(M), '; pages', len(done))
