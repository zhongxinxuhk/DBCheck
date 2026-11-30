# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""GBase 8a large catalog scope and session reuse regression checks."""

from decimal import Decimal
from unittest.mock import Mock, patch

import pytest

from modules.entrypoints.main_gbase8a import GBase8aInspector
from modules.inspection.business_templates import GBASE8A
from modules.inspection.sql_safety import gbase8a_catalog_scope_error, scope_gbase8a_catalog_query


@pytest.mark.parametrize('template', ['W05', 'W06', 'W10', 'W11', 'W12'])
def test_default_capacity_checks_skip_unbounded_catalog(template):
    key, _, sql = GBASE8A[template]
    cursor = Mock()
    inspector = GBase8aInspector('127.0.0.1', 5258, 'fixture', 'fixture', 'vc1')
    result = inspector._execute_query_safe(cursor, sql, item_name=key)

    assert '限定一个业务库' in result['_unavailable']
    assert inspector.context['_query_status'][key]['status'] == 'not_applicable'
    assert inspector.context.get('gbase8a_max_table_mb') is None
    cursor.execute.assert_not_called()


def test_scoped_capacity_uses_the_existing_session_and_keeps_metric_scope():
    inspector = GBase8aInspector(
        '127.0.0.1', 5258, 'fixture', 'fixture', 'vc1', ssh_info={'schema': 'business'})
    cursor = Mock()
    cursor.description = [('data_mb',)]
    cursor.fetchmany.side_effect = [[(Decimal('12.5'),), (Decimal('3.5'),)], []]

    key, _, sql = GBASE8A['W05']
    with patch('modules.entrypoints.main_gbase8a.connect_gbase8a') as connect:
        result = inspector._execute_query_safe(cursor, sql, item_name=key)
        connect.assert_not_called()

    assert [row['data_mb'] for row in result['data']] == [Decimal('12.5'), Decimal('3.5')]
    assert "WHERE TABLE_SCHEMA = 'business' AND TABLE_SCHEMA NOT IN" in ' '.join(cursor.execute.call_args.args[0].split())
    assert inspector.context['gbase8a_max_table_mb'] == 12.5
    assert 'gbase8a_total_data_mb' not in inspector.context


@pytest.mark.parametrize('sql', [
    'SELECT * FROM information_schema.TABLES LIMIT 20',
    "SELECT * FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'business' OR 1=1",
    "SELECT * FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'business' AND TRUE XOR TRUE",
    "SELECT * FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'information_schema'",
    "SELECT (SELECT COUNT(*) FROM information_schema.TABLES) FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'business'",
    "SELECT 'WHERE TABLE_SCHEMA = business' FROM information_schema.TABLES /* WHERE TABLE_SCHEMA = 'business' */",
])
def test_limit_or_cosmetic_filters_do_not_authorize_catalog_scan(sql):
    assert gbase8a_catalog_scope_error(sql)


def test_existing_simple_scope_is_accepted_without_rewriting():
    sql = "SELECT COUNT(*) FROM `information_schema`.`TABLES` t WHERE t.TABLE_SCHEMA = 'biz' AND t.TABLE_TYPE = 'BASE TABLE'"
    assert gbase8a_catalog_scope_error(sql) is None
    assert scope_gbase8a_catalog_query(sql, 'other') == sql


def test_capacity_chapters_are_moved_after_ordinary_checks():
    inspector = GBase8aInspector('127.0.0.1', 5258, 'fixture', 'fixture', 'vc1')
    sql_dict = {'W05_table_size_top': 'SELECT 5', 'W06_schema_space': 'SELECT 6',
                'W07_backup_param': 'SELECT 7'}
    inspector._customize_queries(sql_dict)
    assert list(sql_dict) == ['W07_backup_param', 'W05_table_size_top', 'W06_schema_space']
