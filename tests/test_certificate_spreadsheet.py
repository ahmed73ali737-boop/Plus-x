"""Check the actual streaming writers without a browser or a live database."""
import csv
from xml.etree import ElementTree
from zipfile import ZipFile

from app.application import self_certificate_exports as exports


ROWS = [
    ['1', 'أحمد & علي', '0770123456', 'شهادة', 'ملتقى <تجريبي>', '2026-10-20', 'صادر'],
    ['2', '=1+1', '+967771234567', 'مشاركة', 'الملتقى', '2026-10-21', 'مسجل'],
    ['3', '  @example', '00123', 'اختبار', 'المؤتمر', '2026-10-22', 'مسجل'],
]


def test_workbook_text_layout_filters_and_split(tmp_path, monkeypatch):
    monkeypatch.setattr(exports, 'MAX_SHEET_ROWS', 2)
    path = tmp_path / 'requests.xlsx'
    assert exports.write_xlsx(path, iter(ROWS), lambda: None) == 3
    with ZipFile(path) as book:
        assert book.testzip() is None
        styles = ElementTree.fromstring(book.read('xl/styles.xml'))
        assert len(styles.find('{*}cellXfs')) == 4
        rels = ElementTree.fromstring(book.read('xl/_rels/workbook.xml.rels'))
        assert any(rel.get('Target') == 'styles.xml' for rel in rels)
        for index, expected in enumerate((ROWS[:2], ROWS[2:]), 1):
            sheet = ElementTree.fromstring(book.read(f'xl/worksheets/sheet{index}.xml'))
            assert sheet.find('.//{*}sheetView').get('rightToLeft') == '1'
            assert sheet.find('.//{*}pane').get('state') == 'frozen'
            assert sheet.find('{*}autoFilter').get('ref') == f'A1:G{len(expected)+1}'
            assert sheet.find('.//{*}f') is None
            rows = sheet.findall('.//{*}row')
            assert all(c.get('s') == '1' for c in rows[0])
            assert all(c.get('t') == 'inlineStr' for row in rows for c in row)
            assert [[c.find('.//{*}t').text for c in row] for row in rows] == [exports.HEADERS, *expected]


def test_csv_keeps_phones_and_formula_like_names_as_text(tmp_path):
    path = tmp_path / 'requests.csv'
    assert exports._write_csv(path, iter(ROWS), lambda: None) == 3
    assert path.read_bytes().startswith(b'\xef\xbb\xbf')
    with path.open(encoding='utf-8-sig', newline='') as stream:
        header, first, second, third = csv.reader(stream)
    assert header == exports.HEADERS
    assert first[1:3] == ['أحمد & علي', "'0770123456"]
    assert second[1:3] == ["'=1+1", "'+967771234567"]
    assert third[1:3] == ["'  @example", "'00123"]
