# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

from unittest.mock import Mock

import pytest

from modules.core.data_security import assert_readonly_sql
from modules.inspection.init_db import POSTGRESQL_DEFAULT_CHAPTERS
from modules.inspection.postgresql_compat import adapt_postgresql_sql
from modules.inspection.sql_safety import assert_inspection_sql
from modules.monitor import native_collect
from modules.monitor.queries import PG_CONNECTION_SQL, PG_SLOW_QUERY_FALLBACK_SQL


def test_postgres_session_templates_pass_readonly_guards():
    for query in (PG_CONNECTION_SQL, PG_SLOW_QUERY_FALLBACK_SQL):
        assert_inspection_sql(query)
    for call in ('pg_backend_pid(1)', 'app.pg_backend_pid()', 'pg_sleep(1)',
                 "pg_ls_archive_statusdir('/tmp')", 'pg_terminate_backend(1)'):
        with pytest.raises(ValueError):
            assert_readonly_sql('SELECT ' + call)


def test_archive_count_preserves_custom_sql_and_older_servers():
    key = 'pg_archive_ready'
    sql = next(q['sql'] for chapter in POSTGRESQL_DEFAULT_CHAPTERS
               for q in chapter['queries'] if q['key'] == key)
    for version in ('16.6', '17.2'):
        adapted = adapt_postgresql_sql(sql, version, key)
        assert 'pg_ls_archive_statusdir()' in adapted
        assert "name LIKE '%.ready'" in adapted
        assert_readonly_sql(adapted)
        assert adapt_postgresql_sql('SELECT 42', version, key) == 'SELECT 42'
    assert 'pg_ls_dir' in adapt_postgresql_sql(sql, '11.1', key)


def test_flat_redis_info_and_nested_database_statistics(monkeypatch):
    client = Mock()
    client.info.return_value = dict(connected_clients=4, maxclients=100, blocked_clients=1,
                                    total_commands_processed=71, used_memory=512, maxmemory=1024,
                                    role='master', slave0={'lag': 3}, db0={'keys': 45})
    monkeypatch.setattr(native_collect, '_redis_client', lambda inst: client)
    result = native_collect._collect_redis({})
    assert result['conn']['total'] == 4
    assert result['conn']['usage_pct'] == 4
    assert result['counters']['questions'] == 71
    assert result['tbs'][0]['free_pct'] == 50
    assert result['repl_lag_s'] == 3
    client.close.assert_called_once()


def test_redis_cluster_sections_and_incomplete_info(monkeypatch):
    client = Mock()
    monkeypatch.setattr(native_collect, '_redis_client', lambda inst: client)
    client.info.return_value = {
        'a': {'connected_clients': 3, 'total_commands_processed': 10},
        'b': {'clients': {'connected_clients': 4}, 'stats': {'total_commands_processed': 20}},
    }
    result = native_collect._collect_redis({})
    assert result['conn']['total'] == 7
    assert result['counters']['questions'] == 30
    client.info.return_value = {'db0': {'keys': 2}}
    with pytest.raises(ValueError, match='INFO'):
        native_collect._collect_redis({})
    assert client.close.call_count == 2


def test_cluster_info_requests_every_primary(monkeypatch):
    client = Mock(PRIMARIES='primaries')
    client.info.return_value = {
        str(i): dict(connected_clients=i, maxclients=100, total_commands_processed=i * 10)
        for i in (1, 2, 3)
    }
    monkeypatch.setattr(native_collect, '_redis_client', lambda inst: client)
    result = native_collect._collect_redis({'db_type': 'redis-cluster'})
    client.info.assert_called_once_with(target_nodes='primaries')
    assert result['conn']['total'] == 6
    assert result['conn']['max_conn'] == 300
    assert result['conn']['usage_pct'] == 2
    assert result['counters']['questions'] == 60
    client.close.assert_called_once()


@pytest.mark.parametrize('source', ['available', 'enabled'])
def test_cluster_inspection_uses_redis_py_node_mapping(source):
    from pathlib import Path
    import runpy

    plugin = Path(__file__).resolve().parents[3] / 'plugins' / source / 'redis' / 'redis_common.py'
    inspector = runpy.run_path(str(plugin))['RedisCommonMixin']()
    inspector.context = {}
    inspector.client = Mock(spec=['cluster_info', 'cluster_nodes'])
    inspector.client.cluster_info.return_value = {'cluster_slots_ok': '16384', 'cluster_state': 'ok'}
    inspector.client.cluster_nodes.return_value = {
        'example:6379': dict(node_id='abcd1234abcdef', flags='master', connected=True)
    }
    inspector._collect_cluster()
    assert inspector.context['redis_cluster_info'][0]['CLUSTER_SLOTS_OK'] == '16384'
    node, = inspector.context['redis_cluster_nodes']
    assert node['NODE_ID'] == 'abcd1234...'
    assert node['ADDR'] == 'example:6379'
    assert node['LINK'] == 'connected'


def test_all_monitor_templates_pass_metadata_guard():
    from modules.monitor import queries

    for catalog in (queries.CONNECTION_TEMPLATES, queries.SLOW_QUERY_TEMPLATES,
                    queries.SLOW_QUERY_FALLBACK_TEMPLATES, queries.MAX_CONN_QUERY_SQL):
        for sql in catalog.values():
            if sql:
                assert_inspection_sql(sql)


@pytest.mark.parametrize('call', ['connection_id(1)', 'db.connection_id()', 'currentDatabase(1)',
                                  'toString(password)', 'toUInt32(secret)', 'toString(query_id, 1)'])
def test_monitor_calls_reject_unexpected_arguments_or_schema(call):
    with pytest.raises(ValueError):
        assert_readonly_sql('SELECT ' + call)
