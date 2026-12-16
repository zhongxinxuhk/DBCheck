# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import io
import sqlite3

from docx import Document
from openpyxl import load_workbook

from modules.inspection import dal
from modules.service_management.delivery_render import xlsx
from modules.web.pdf_export import _pdf_table_blocks, convert_docx_to_pdf


def test_wide_snapshots_include_every_row_and_field(tmp_path):
    from reportlab.lib.styles import getSampleStyleSheet
    rows = [[f'field_{i}' for i in range(47)]]
    rows.extend([[f'{i}-{j}' for j in range(47)] for i in range(7)])
    blocks = list(_pdf_table_blocks(rows, [], getSampleStyleSheet()['Normal']))
    assert len(blocks) == 2
    for field in range(47):
        assert [value for block, _ in blocks for value in block[field + 1][1:]] == [
            row[field] for row in rows[1:]]
    document = Document()
    table = document.add_table(rows=0, cols=47)
    for row in rows:
        for cell, value in zip(table.add_row().cells, row):
            cell.text = value + '（快照时间戳）' * 3
    path = tmp_path / 'snapshot.docx'
    document.save(path)
    ok, detail = convert_docx_to_pdf(str(path))
    assert ok, detail
    assert path.with_suffix('.pdf').read_bytes().startswith(b'%PDF')


def test_excel_controls_removed_before_append_and_long_text_preserved():
    long_text = 'a' * 30000 + '=test' * 1000
    data = xlsx('标题', {'明细': [{'诊断': '\x00=1+1\x01', '数值': 42, '详情': long_text}]}, {})
    workbook = load_workbook(io.BytesIO(data))
    sheet = workbook['明细']
    assert sheet['A3'].value == '=1+1' and sheet['A3'].data_type == 's'
    assert sheet['B3'].value == 42
    assert '明细!C3' in sheet['C3'].value
    fragments = workbook['长文本明细']['C'][1:]
    assert all(cell.data_type == 's' for cell in fragments)
    assert ''.join(cell.value for cell in fragments) == long_text


def test_db2_legacy_baseline_preserves_custom_sql(tmp_path, monkeypatch):
    path = str(tmp_path / 'baseline.db')
    monkeypatch.setattr(dal, '_db_initialized', True)
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE inspection_baseline (id INTEGER, db_type TEXT, param_name TEXT, query_sql TEXT, enabled INTEGER)')
        db.execute("INSERT INTO inspection_baseline VALUES (1, 'db2', 'MON_ACT_METRICS', ?, 1)",
                   ("SELECT value FROM SYSIBMADM.DBMCFG WHERE name='mon_act_metrics'",))
        db.commit()
        assert 'SYSIBMADM.DBCFG' in dal.get_baselines_by_db_type('db2', db_path=path)[0]['query_sql']
        db.execute("UPDATE inspection_baseline SET query_sql='SELECT 42'")
        db.commit()
        assert dal.get_baselines_by_db_type('db2', db_path=path)[0]['query_sql'] == 'SELECT 42'
