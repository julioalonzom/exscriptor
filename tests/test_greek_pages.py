"""greek_pages: the steps that write text/grc.txt, on a two-page text."""
import json, subprocess, sys
from exscriptor.greek_pages.forms import law, norm
from exscriptor.greek_pages import ocr, witness, zoom

TEXT = '{{1}}\n\n== 16a1\nΠρῶτον δεῖ θέσθαι\nτί ὄνομα\n\nκαὶ τί ῥῆμα\n{{2}}\nἔπειτα τί ἐστιν\n'
HEAD = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'


def run(tmp_path, module, stdin='', *args):
    return subprocess.run([sys.executable, '-m', f'exscriptor.greek_pages.{module}', *args], cwd=tmp_path, input=stdin, capture_output=True, text=True)


def work(tmp_path, plants=()):
    (tmp_path / 'text').mkdir(); (tmp_path / 'tmp').mkdir(); (tmp_path / 'text/grc.txt').write_text(TEXT)
    lines = ['Πρῶτον δεῖ θέσθαι', 'τί ὄνομα', 'καὶ τί ῥῆμα']
    for n, _, a, v, w in plants: lines[n - 1] = lines[n - 1][:a] + v + lines[n - 1][a + len(w):]
    (tmp_path / 'tmp/shown.json').write_text(json.dumps({'1': {'lines': lines, 'plants': list(plants)}, '2': {'lines': ['ἔπειτα τί ἐστιν'], 'plants': []}}))
    return lambda: (tmp_path / 'text/grc.txt').read_text()


def test_lines_added_where_a_line_goes_take_its_place_in_order(tmp_path):
    text = work(tmp_path)
    r = run(tmp_path, 'fix', '= 1\n2 +> αʹ\n2 +> βʹ\n2 del\n'); assert r.returncode == 0, r.stderr
    assert text() == TEXT.replace('τί ὄνομα\n', 'αʹ\nβʹ\n')


def test_planted_errors_are_counted_and_never_written(tmp_path):
    text = work(tmp_path, [(1, 'accent', 7, 'δεὶ', 'δεῖ'), (3, 'accent', 0, 'καί', 'καὶ')])
    r = run(tmp_path, 'fix', '= 1\n1 δεὶ -> δεῖ\n'); assert r.returncode == 0, r.stderr
    assert text() == TEXT
    assert [l.split('\t')[-1] for l in (tmp_path / 'reader-measure.tsv').read_text().split('\n') if l] == ['caught', 'MISSED']


def test_a_correction_that_fits_two_places_leaves_the_page_alone(tmp_path):
    text = work(tmp_path)
    assert 'NOT WRITTEN' in run(tmp_path, 'fix', '= 1\n1 θ -> τ\n').stdout and text() == TEXT


def test_machine_steps_refuse_after_the_reading(tmp_path, monkeypatch):
    from exscriptor.greek_pages import before_reading
    import pytest
    monkeypatch.chdir(tmp_path); before_reading('merge')
    (tmp_path / 'reading-log.tsv').write_text('1\t1\ta\tb\n')
    with pytest.raises(SystemExit): before_reading('merge')


def test_zoom_finds_the_line_under_a_heading(tmp_path, monkeypatch):
    (tmp_path / 'tmp/ocr').mkdir(parents=True); monkeypatch.chdir(tmp_path)
    rows = [(1, 40, 'ΒΙΒΛΙΟΝ ΔΕΥΤΕΡΟΝ'), (2, 200, 'Πρῶτον δεὶ ϑέσϑαι'), (3, 270, 'χαὶ τί ῥῆμα')]
    (tmp_path / 'tmp/ocr/001.tsv').write_text(HEAD + ''.join(f'5\t1\t1\t1\t{n}\t{k}\t{100 * k}\t{y}\t90\t50\t90\t{w}\n' for n, y, l in rows for k, w in enumerate(l.split(), 1)))
    assert zoom.box(1, 'Πρῶτον δεῖ θέσθαι') == (200, 250)
    assert zoom.box(1, 'καὶ τί ῥῆμα') == (270, 320)
    assert witness.fold('χαὶ') == witness.fold('καὶ')


def test_accents():
    assert norm('Τὸ') == 'τό' and norm('ἄνθρωπόν') == 'ἄνθρωπον'
    assert law('καί τοῦτο') == [('καί', 'acute inside the clause')] and law('καὶ τοῦτο') == []
    assert [w for _, w in law('ανθρωπος')] == ['breathing', 'no accent']


def test_boxes_read_on_a_smaller_copy_come_back_in_the_page_s_pixels():
    head = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext'
    row = '5\t1\t1\t1\t1\t1\t75\t30\t150\t45\t96.1\tκαὶ'
    out = ocr.unscale(f'{head}\n{row}\n', .75)
    assert out == f'{head}\n' + row.replace('75\t30\t150\t45', '100\t40\t200\t60') + '\n'


def test_running_head_near_the_top_edge():
    import pytest
    np = pytest.importorskip("numpy")
    from exscriptor.greek_pages.ocr import head
    band = np.zeros(900, int); band[195:225] = 40                      # the first line of the text
    high = band.copy(); high[65:90] = 40                               # a head above row 100
    speck = band.copy(); speck[50:58] = 40; speck[130:155] = 40        # a speck above the head
    assert head(high) == 65
    assert head(speck) == 130
    assert head(np.zeros(900, int)) == 150
