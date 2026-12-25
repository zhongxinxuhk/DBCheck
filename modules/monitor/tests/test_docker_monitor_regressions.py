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


def test_postgres_replay_lag_only_allows_builtin_signature():
    assert_inspection_sql(
        "SELECT EXTRACT(EPOCH FROM (now() - pg_last_xact_replay_timestamp()))::float"
    )
    for call in ('pg_last_wal_replay_lsn(1)', 'app.pg_last_wal_replay_lsn()',
                 'pg_last_xact_replay_timestamp(1)', 'app.pg_last_xact_replay_timestamp()'):
        with pytest.raises(ValueError):
            assert_inspection_sql('SELECT ' + call)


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


def test_distributed_and_gbase_monitor_templates():
    from modules.monitor import queries as q
    from modules.monitor.screen_metrics import screen_sqls

    for kind in ('tidb', 'oceanbase', 'gbase'):
        for sql in (q.SLOW_QUERY_TEMPLATES[kind], q.CONNECTION_TEMPLATES[kind]):
            assert_inspection_sql(sql)
    for kind in ('tidb', 'oceanbase'):
        assert not {'repl', 'repl8'}.intersection(screen_sqls(kind))
    assert 'DIGEST_TEXT' in q.TIDB_SLOW_QUERY_SQL
    assert 'AVG_LATENCY / 1000000000' in q.TIDB_SLOW_QUERY_SQL.upper()
    assert '::text' not in q.TIDB_SLOW_QUERY_FALLBACK_SQL
    assert 'PROCESSLIST' in q.SLOW_QUERY_TEMPLATES['oceanbase'].upper()
    for sql in (q.GBASE_CONNECTION_SQL, q.GBASE_SLOW_QUERY_SQL):
        assert 'SELECT FIRST' in sql and 'odb_iscurrent' in sql
        assert 'sysseswait' not in sql and 'LIMIT' not in sql


def test_packaged_jdbc_tree_after_empty_legacy_directory(monkeypatch, tmp_path):
    from modules import jdbc_connector as jdbc
    monkeypatch.setattr(jdbc, 'resolve_jdbc_driver_jars', lambda *_: [])
    for kind in ('ivorysql', 'halodb', 'gbase'):
        jars = jdbc.resolve_driver_jars(kind, fallback_dirs=[str(tmp_path)])
        assert jars and jars[0].endswith('.jar')
        assert not jdbc.resolve_driver_jars(kind, 'missing-version', fallback_dirs=[str(tmp_path)])


def test_tikv_usage_converts_units_and_rejects_missing_data():
    from modules.pro.rule_engine import _tikv_usage
    assert _tikv_usage([{'CAPACITY': '1 TiB', 'AVAILABLE': '256 GiB'},
                        {'capacity': '500GB', 'available': '400GB'}]) == 75
    assert _tikv_usage([{'capacity': '0B', 'available': 'unknown'}]) is None


def test_yashandb_uses_packaged_driver_and_monitor_sql():
    from modules.db_types.connection_profile import monitor_jdbc_driver
    from modules.jdbc_connector import build_jdbc_url
    from modules.monitor import queries as q
    from modules.monitor.engine import _probe_sql
    assert build_jdbc_url('yashandb', 'db', 1688) == 'jdbc:yasdb://db:1688/yashandb'
    assert monitor_jdbc_driver({'db_type': 'yashandb'}, 'yashandb') == 'yashandb'
    assert _probe_sql('yashandb') == 'SELECT 1 FROM DUAL'
    for sql in (q.YASHAN_CONNECTION_SQL, q.YASHAN_SLOW_QUERY_SQL):
        assert_inspection_sql(sql)


@pytest.mark.parametrize('sessions,limit,alerts', [
    (90, 100, 1), (5, 100, 0),
    ([{'TOTAL_SESSIONS': '92'}], [{'NAME': 'processes', 'VALUE': '100'}], 1),
    ([{}], [{'NAME': 'processes', 'VALUE': '100'}], 0),
])
def test_session_risk_accepts_scalar_and_legacy_rows(sessions, limit, alerts):
    from modules.inspection.engine import BaseInspectionEngine
    engine = object.__new__(BaseInspectionEngine)
    engine.context = dict(sessions=sessions, session_limit=limit, auto_analyze=[])
    engine._basic_risk_check()
    assert len(engine.context['auto_analyze']) == alerts


def test_mysql_digest_duration_in_seconds_and_long_sample():
    import sqlite3
    from contextlib import closing
    from modules.monitor.queries import MYSQL_SLOW_QUERY_SQL

    # Execute the actual projection against synthetic Performance Schema counters.
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute("ATTACH ':memory:' AS performance_schema")
        db.execute("""CREATE TABLE performance_schema.events_statements_summary_by_digest
                      (digest_text, avg_timer_wait, max_timer_wait, count_star,
                       sum_timer_wait, schema_name, digest)""")
        for size in (350, 4200):
            sample = 'SELECT ' + '测' * size
            db.execute("DELETE FROM performance_schema.events_statements_summary_by_digest")
            db.execute("""INSERT INTO performance_schema.events_statements_summary_by_digest
                          VALUES (?, 1250000000000, 2000000000000, 2, 2500000000000, 'qa', 'id')""",
                       (sample,))
            row = db.execute(MYSQL_SLOW_QUERY_SQL).fetchone()
            assert row[:5] == (sample[:4000], 1.25, 2.0, 2, 2.5)


def test_oracle_editor_isolated_read_only_rows_and_cleanup(monkeypatch):
    from modules.monitor import jdbc_collect_cli as worker
    from modules.inspection.sql_safety import _BoundedJDBC

    conn = Mock()
    raw = Mock()
    raw.getMetaData.return_value.getDatabaseMajorVersion.return_value = 23
    conn.jconn = _BoundedJDBC(raw, 1000, 15)
    cur = conn.cursor.return_value
    cur.description = [('NAME',), ('NAME',)]
    cur.fetchmany.side_effect = [[('中文', 1)], [], []]
    cur.fetchone.side_effect = [('中文', 1), None]
    monkeypatch.setattr(worker, 'open_monitor_jdbc', lambda *args: (conn, {}))
    payload = dict(db_type='oracle_jdbc', editor=True, queries=["SELECT '中文' AS name, 1 AS name FROM dual"])
    output = worker._query_batch(payload, {})
    assert cur.execute.call_args.args[0].endswith('FETCH FIRST 1001 ROWS ONLY')
    assert output['q0'] == {'columns': ['NAME', 'NAME'], 'rows': [['中文', 1]]}
    conn.close.assert_called_once()
    cur.close.assert_called()
    conn.reset_mock()
    payload['queries'] = ['DELETE FROM demo']
    assert worker._query_batch(payload, {})['q0']['error']
    cur.execute.assert_not_called()
    conn.close.assert_called_once()


@pytest.mark.parametrize('age,streaming,caught_up,expected', [
    (None, False, None, None), (65, True, True, 0), (12, True, False, 12),
    (65, False, True, 65), (5, True, None, 5), (-2, True, False, 0),
])
def test_postgres_streaming_lag(age, streaming, caught_up, expected):
    from modules.pro.metrics_collector import MetricsCollector

    conn = Mock(server_version=170000)
    cur = conn.cursor.return_value
    cur.execute.side_effect = assert_inspection_sql
    cur.fetchone.side_effect = [None, (age,), (streaming, caught_up)]
    result = MetricsCollector._collect_postgres(None, conn)
    assert result.get('replay_lag_sec') == expected
    assert cur.execute.call_count == (2 if age is None else 3)
    cur.close.assert_called_once()


def test_postgres_lag_missing_receiver_view_preserves_age():
    from modules.pro.metrics_collector import MetricsCollector

    conn = Mock(server_version=170000)
    cur = conn.cursor.return_value
    cur.execute.side_effect = [None, None, PermissionError()]
    cur.fetchone.side_effect = [None, (8,)]
    assert MetricsCollector._collect_postgres(None, conn)['replay_lag_sec'] == 8
    cur.close.assert_called_once()
