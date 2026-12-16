# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Oracle / SQL Server 监控大屏接入回归测试（纯映射/解析/分派）。"""

import sys
import types
from unittest.mock import Mock

import pytest

import modules.monitor.queries as queries
from modules.monitor import screen_metrics
from modules.monitor.engine import MonitorEngine


class FakeEngine:
    def __init__(self, mapping):
        self.mapping = mapping
        self.sqls = []

    def run_query(self, instance_id, sql):
        self.sqls.append(sql)
        return self.mapping.get(sql, [])


def test_oracle_sqlserver_templates_registered():
    assert queries.normalize_db_type('oracle_jdbc') == 'oracle'
    assert queries.normalize_db_type('sqlserver_jdbc') == 'sqlserver'

    for key in ('oracle', 'sqlserver'):
        assert key in queries.SLOW_QUERY_TEMPLATES
        assert key in queries.CONNECTION_TEMPLATES
        assert key in queries.MAX_CONN_QUERY_SQL
        assert key in queries.MAX_CONNECTION_DEFAULTS

    assert "NAME = 'sessions'" in queries.MAX_CONN_QUERY_SQL['oracle']
    assert "'blocked'" in queries.ORACLE_CONNECTION_SQL
    assert "'blocked'" in queries.SQLSERVER_CONNECTION_SQL

    assert screen_metrics.db_family('oracle') == 'oracle'
    assert screen_metrics.db_family('oracle_jdbc') == 'oracle'
    assert screen_metrics.db_family('sqlserver') == 'sqlserver'
    assert screen_metrics.db_family('sqlserver_jdbc') == 'sqlserver'


def test_oracle_screen_metrics_parse():
    engine = FakeEngine({
        screen_metrics.ORACLE_STAT_SQL: [
            {'name': 'execute count', 'value': '120'},
            {'name': 'user commits', 'value': '30'},
            {'name': 'user rollbacks', 'value': '2'},
            {'name': 'consistent gets', 'value': '1000'},
            {'name': 'db block gets', 'value': '200'},
            {'name': 'physical reads', 'value': '40'},
        ],
        screen_metrics.ORACLE_TBS_SQL: [
            {'name': 'USERS', 'total_mb': '100', 'max_mb': '200', 'free_mb': '50'},
        ],
        screen_metrics.ORACLE_REPL_SQL: [
            {'name': 'transport lag', 'value': '+00 00:00:02'},
            {'name': 'apply lag', 'value': '+00 00:00:07'},
        ],
        screen_metrics.ORACLE_LOCKS_SQL: [{'n': 4}],
        screen_metrics.ORACLE_IDENTITY_SQL: [{
            'database_role': 'PRIMARY', 'db_unique_name': 'ORCL_SITE1',
            'name': 'ORCL', 'open_mode': 'READ WRITE',
        }],
        screen_metrics.ORACLE_INSTANCE_SQL: [{
            'instance_name': 'orcl1', 'instance_number': 1, 'host_name': 'db1',
        }],
        screen_metrics.ORACLE_DEST_SQL: [{
            'db_unique_name': 'ORCL_SITE2', 'status': 'VALID',
        }],
    })

    counters, extras = screen_metrics.collect_extra(engine, 'ora-1', 'oracle')

    assert counters['exec_count'] == 120
    assert counters['commits'] == 30
    assert counters['rollbacks'] == 2
    assert counters['buf_reads'] == 1200
    assert counters['buf_disk'] == 40
    assert extras['tbs'][0]['name'] == 'USERS'
    assert extras['tbs'][0]['free_pct'] == 75.0
    assert extras['transport_lag_s'] == 2
    assert extras['apply_lag_s'] == 7
    assert extras['repl_lag_s'] == 7
    assert extras['lock_waits'] == 4
    assert extras['role'] == 'PRIMARY'
    assert extras['db_unique_name'] == 'ORCL_SITE1'
    assert extras['dests'] == ['ORCL_SITE2']


def test_sqlserver_screen_metrics_parse():
    engine = FakeEngine({
        screen_metrics.SQLSERVER_STAT_SQL: [
            {'counter_name': 'Batch Requests/sec', 'cntr_value': 100},
            {'counter_name': 'Transactions/sec', 'cntr_value': 20},
            {'counter_name': 'Transactions/sec', 'cntr_value': 5},
        ],
        screen_metrics.SQLSERVER_TBS_SQL: [
            {'name': 'master/data', 'total_mb': '200', 'free_mb': '50', 'max_mb': '300'},
            {'name': 'master/log', 'total_mb': '20'},
        ],
        screen_metrics.SQLSERVER_LOCKS_SQL: [{'n': 3}],
    })

    counters, extras = screen_metrics.collect_extra(engine, 'mssql-1', 'sqlserver')

    assert counters['batch_req'] == 100
    assert counters['trans'] == 25
    assert extras['tbs'][0]['name'] == 'master/data'
    assert extras['tbs'][0]['total_mb'] == 200
    assert extras['tbs'][0]['free_mb'] == 50
    assert extras['tbs'][0]['free_pct'] == 50
    assert extras['tbs'][1]['free_pct'] is None
    assert extras['lock_waits'] == 3


def test_oracle_connection_dispatch(monkeypatch):
    calls = {}

    def makedsn(**kwargs):
        calls['dsn'] = kwargs
        return 'dsn-1'

    def connect(**kwargs):
        calls['conn'] = kwargs
        return types.SimpleNamespace()

    fake = types.SimpleNamespace(
        SYSDBA=2, AUTH_MODE_DEFAULT=0, makedsn=makedsn, connect=connect,
    )
    monkeypatch.setitem(sys.modules, 'oracledb', fake)

    engine = MonitorEngine()
    engine._create_connection(
        {'host': 'ora-db', 'port': 1521, 'user': 'scott', 'service_name': 'ORCLPDB'},
        'tiger', 'oracle', 15,
    )

    assert calls['dsn'] == {'host': 'ora-db', 'port': 1521, 'service_name': 'ORCLPDB'}
    assert calls['conn']['dsn'] == 'dsn-1'
    assert calls['conn']['mode'] == 0
    assert calls['conn']['tcp_connect_timeout'] == 15

    engine._create_connection(
        {'host': 'ora-db', 'port': 1521, 'user': 'scott',
         'service_name': 'ORCL', 'use_sid': True},
        'tiger', 'oracle', 15,
    )
    assert calls['dsn'] == {'host': 'ora-db', 'port': 1521, 'sid': 'ORCL'}


@pytest.fixture
def oracle_lease_db(tmp_path, monkeypatch):
    """Keep simulated Oracle sessions separate from the running desktop monitor."""
    from modules.inspection import sql_safety

    monkeypatch.setattr(sql_safety, '_lease_db', lambda: tmp_path / 'inspection_leases.db')


def test_oracle_monitor_forwards_sysdba_to_dbapi_driver(oracle_lease_db, monkeypatch):
    from modules import jdbc_connector
    from modules.monitor.jdbc_collect_cli import _collect

    captured = {}

    def connect(driver, url, properties, jars):
        captured.update(properties)
        return types.SimpleNamespace(close=lambda: None)

    monkeypatch.setitem(sys.modules, 'jaydebeapi', types.SimpleNamespace(connect=connect))
    monkeypatch.setattr(jdbc_connector, 'resolve_driver_jars', lambda *a, **kw: ['fixture.jar'])
    monkeypatch.setattr(jdbc_connector, '_start_jvm', lambda *_: None)
    monkeypatch.setattr(jdbc_connector, '_is_jvm_started', lambda: True)
    assert _collect(dict(db_type='oracle_jdbc', host='localhost', port=1521, user='sys',
                         service_name='ORCL', password='fixture', sysdba=True)) == {}
    assert captured['internal_logon'] == 'sysdba'
    assert captured['user'] == 'sys'


@pytest.mark.parametrize(('fields', 'connect_target'), [
    ({}, '//ora-db:1521/ORCL'),
    ({'use_sid': True}, 'ora-db:1521:ORCL'),
    ({'service_name': '  ', 'database': 'LEGACY'}, '//ora-db:1521/LEGACY'),
    ({'sid': 'LEGACY', 'use_sid': True}, 'ora-db:1521:LEGACY'),
    ({'sid': 'LEGACY', 'database': 'OLD_DB'}, '//ora-db:1521/LEGACY'),
    ({'service_name': 'PDB1', 'sid': 'LEGACY', 'database': 'OLD_DB'}, '//ora-db:1521/PDB1'),
    ({'jdbc_url': 'jdbc:oracle:thin:@//other-db:1521/ORCLCDB'}, '//other-db:1521/ORCLCDB'),
])
def test_oracle_monitor_uses_inspection_connect_target(oracle_lease_db, monkeypatch, fields, connect_target):
    from modules import jdbc_connector
    from modules.monitor.jdbc_collect_cli import _collect

    urls = []

    def connect(driver, url, properties, jars):
        urls.append(url)
        return types.SimpleNamespace(close=lambda: None)

    monkeypatch.setitem(sys.modules, 'jaydebeapi', types.SimpleNamespace(connect=connect))
    monkeypatch.setattr(jdbc_connector, 'resolve_driver_jars', lambda *a, **kw: ['fixture.jar'])
    monkeypatch.setattr(jdbc_connector, '_start_jvm', lambda *_: None)
    monkeypatch.setattr(jdbc_connector, '_is_jvm_started', lambda: True)

    assert _collect(dict(db_type='oracle_jdbc', host='ora-db', port=1521, **fields)) == {}
    assert urls == ['jdbc:oracle:thin:@' + connect_target]


def test_oracle_monitor_retries_unsupported_timezone_and_collects_sessions(oracle_lease_db, monkeypatch):
    from modules import jdbc_connector
    from modules.monitor.jdbc_collect_cli import _collect

    attempts = []
    queries_by_sql = {
        queries.CONNECTION_TEMPLATES['oracle']: (
            [('STATE',), ('TOTAL_CONNECTIONS',)], [('active', 1)],
        ),
        'SELECT 1 FROM DUAL': ([('VALUE',)], [(1,)]),
    }

    class Cursor:
        def execute(self, sql):
            self.description, self.rows = queries_by_sql[sql]

        def fetchmany(self, limit):
            return self.rows[:limit]

        def close(self):
            pass

    def connect(driver, url, properties, jars):
        attempts.append((url, properties))
        if properties.get('oracle.jdbc.timezoneAsRegion') != 'false':
            raise RuntimeError('ORA-01882: timezone region not found')
        return types.SimpleNamespace(cursor=Cursor, close=lambda: None)

    monkeypatch.setitem(sys.modules, 'jaydebeapi', types.SimpleNamespace(connect=connect))
    monkeypatch.setattr(jdbc_connector, 'resolve_driver_jars', lambda *a, **kw: ['fixture.jar'])
    monkeypatch.setattr(jdbc_connector, '_start_jvm', lambda *_: None)
    monkeypatch.setattr(jdbc_connector, '_is_jvm_started', lambda: True)

    result = _collect(dict(db_type='oracle_jdbc', host='localhost', port=1521, user='sys',
                           service_name='ORCL', password='fixture', sysdba=True,
                           queries=list(queries_by_sql)))
    assert result['q0'] == {
        'rows': [{'state': 'active', 'total_connections': 1}], 'error': None,
    }
    assert result['q1'] == {'rows': [{'value': 1}], 'error': None}
    url = 'jdbc:oracle:thin:@//localhost:1521/ORCL'
    login = {'user': 'sys', 'password': 'fixture', 'internal_logon': 'sysdba'}
    assert attempts == [(url, login), (url, {**login, 'oracle.jdbc.timezoneAsRegion': 'false'})]


def test_sqlserver_connection_dispatch(monkeypatch):
    captured = {}

    def connect(conn_str, timeout, **_):
        captured['conn_str'] = conn_str
        captured['timeout'] = timeout
        return types.SimpleNamespace()

    fake = types.SimpleNamespace(
        drivers=lambda: ['ODBC Driver 18 for SQL Server'],
        connect=connect,
    )
    monkeypatch.setitem(sys.modules, 'pyodbc', fake)

    monkeypatch.setattr('modules.core.paths.PORTABLE_ROOT', None)
    engine = MonitorEngine()
    engine._create_connection(
        {'host': 'mssql-db', 'port': 1433, 'user': 'sa',
         'database': 'master', 'db_type': 'sqlserver_jdbc'},
        'secret;with}characters', 'sqlserver', 10,
    )

    conn_str = captured['conn_str']
    assert 'DRIVER={ODBC Driver 18 for SQL Server}' in conn_str
    assert 'SERVER={mssql-db,1433}' in conn_str
    assert 'DATABASE={master}' in conn_str
    assert 'PWD={secret;with}}characters};' in conn_str
    assert 'TrustServerCertificate=no' in conn_str
    assert captured['timeout'] == 10


@pytest.mark.parametrize(('encrypt', 'trust', 'expected'), [
    (False, True, ';encrypt=false;trustServerCertificate=true;'),
    (False, False, ';encrypt=false;loginTimeout='),
    (True, False, ';encrypt=true;trustServerCertificate=false;'),
])
def test_sqlserver_jdbc_keeps_certificate_setting(encrypt, trust, expected):
    from modules.jdbc_connector import build_jdbc_url

    url = build_jdbc_url('sqlserver_jdbc', 'sql-db', encrypt=encrypt,
                         trust_server_certificate=trust)
    assert expected in url


def test_sqlserver_monitor_honors_jdbc_mode(monkeypatch):
    source = {'id': 'ms', 'db_type': 'sqlserver_jdbc', 'connection_mode': 'jdbc'}
    manager = types.SimpleNamespace(get_instance_decrypted=lambda iid: source)
    monkeypatch.setattr('modules.monitor.engine.get_instance_manager', lambda: manager)
    monkeypatch.setattr('modules.core.paths.PORTABLE_ROOT', None)
    engine = MonitorEngine()
    batch = []

    def jdbc(inst, connector, timeout, template_key):
        batch.append((inst, connector, template_key))
        return {'SELECT 1': [{'value': 1}]}

    monkeypatch.setattr(engine, '_jdbc_run_batch', jdbc)
    assert engine.probe('ms', 'sqlserver_jdbc') is None
    assert batch == [(dict(source, host='', ip=''), 'sqlserver_jdbc', 'sqlserver')]


def test_jdbc_batch_includes_postgres_legacy_and_screen_queries():
    from modules.monitor.queries import PG_SLOW_QUERY_LEGACY_SQL

    batch = MonitorEngine._jdbc_batch_sqls('pg')
    assert PG_SLOW_QUERY_LEGACY_SQL in batch
    assert set(screen_metrics.screen_sqls('pg').values()) <= set(batch)
    assert len(batch) == len(set(batch))


def test_screen_probes_before_marking_session_error_as_down(monkeypatch):
    collector = screen_metrics.ScreenCollector()
    monkeypatch.setattr(screen_metrics, 'collect_extra', lambda *_, **kw: ({}, {}))
    source = {'id': 'ora', 'db_type': 'oracle'}
    conn = {'ora': {'error': 'ORA-00942'}}
    engine = MonitorEngine()
    monkeypatch.setattr(engine, 'run_snapshot_query', lambda *_: [{'value': 1}])
    snap = collector._collect_one(engine, source, conn, {})
    assert snap['status'] == 'warn'
    assert collector._collect_one(engine, source, {'ora': {'data': []}}, {})['status'] == 'ok'
    assert snap['conn_err'] == 'ORA-00942'

    def refused(*_):
        raise ConnectionRefusedError('connection refused')

    monkeypatch.setattr(engine, 'run_snapshot_query', refused)
    assert collector._collect_one(engine, source, conn, {})['status'] == 'down'
    conn['ora']['incomplete'] = True
    assert collector._collect_one(engine, source, conn, {})['status'] == 'pending'


def test_connection_blocked_sessions_are_counted(monkeypatch):
    engine = MonitorEngine()

    def fake_query(instance_id, sql, timeout=None):
        if sql == queries.ORACLE_CONNECTION_SQL:
            return [
                {'username': 'u1', 'state': 'blocked', 'total_connections': 103},
                {'username': 'u2', 'state': 'ACTIVE'},
                {'username': 'u3', 'state': 'INACTIVE'},
            ]
        if sql == queries.MAX_CONN_QUERY_SQL['oracle']:
            return [{'max_conn': 100}]
        return []

    monkeypatch.setattr(engine, '_connect_and_query', fake_query)
    result = engine._collect_conn('ora-1', 'oracle', 'Oracle (db:1521)')

    assert result['total'] == 103
    assert result['max_conn'] == 100
    assert result['connections'] == {'active': 1, 'idle': 1, 'blocked': 1}
    assert result['usage_pct'] == 103.0

def test_dm8_falls_back_to_running_samples_when_sql_history_empty(monkeypatch):
    engine = MonitorEngine()
    live_row = {'sql_text': 'SELECT 1', 'avg_time_s': 4}
    results = {queries.DM_SLOW_QUERY_SQL: [], queries.DM_SLOW_QUERY_FALLBACK_SQL: [live_row]}
    monkeypatch.setattr(engine, '_connect_and_query', lambda instance_id, sql: results[sql])

    result = engine._collect_slow('dm-1', 'dm', 'DM8')
    assert result['error'] is None
    assert result['data'] == [{**live_row, 'sample_kind': 'running'}]


def test_waiting_is_distinct_from_blocked_in_sqlserver_and_dm8(monkeypatch):
    engine = MonitorEngine()
    rows = [{'state': 'waiting'}, {'state': 'blocked'}, {'state': 'IDLE'}]
    monkeypatch.setattr(engine, '_connect_and_query',
                        lambda iid, sql: [{'max_conn': 100}] if sql in queries.MAX_CONN_QUERY_SQL.values() else rows)

    for family in ('sqlserver', 'dm'):
        result = engine._collect_conn('one', family, family)
        assert result['connections'] == {'active': 1, 'idle': 1, 'blocked': 1}



@pytest.mark.parametrize('db_type', ['mysql', 'redis'])
def test_screen_does_not_report_occupied_endpoint_as_down(monkeypatch, db_type):
    inst = {'id': 'fixture', 'db_type': db_type, 'host': 'db.example', 'port': 1234}
    from modules.monitor import engine as engine_module

    engine = MonitorEngine()
    engine.probe = Mock(side_effect=AssertionError('busy endpoint must not be probed'))
    monkeypatch.setattr(engine_module, 'get_monitor_engine', lambda: engine)
    manager = Mock()
    manager.get_all_instances_decrypted.return_value = [inst]
    monkeypatch.setattr('modules.pro.instance_manager.get_instance_manager', lambda: manager)
    monkeypatch.setattr(engine_module, 'get_instance_manager', lambda: manager)
    monkeypatch.setattr(engine_module, 'run_monitor_worker', Mock(return_value={'status': 'deferred'}))
    monkeypatch.setattr(screen_metrics, 'run_monitor_worker', Mock(return_value={'status': 'deferred'}))
    tracker = Mock()
    monkeypatch.setattr('modules.monitor.alert_notify.get_alert_tracker', lambda: tracker)
    collector = screen_metrics.ScreenCollector()
    try:
        engine._do_collect()
        collector._round()
        pending = collector.get_snapshot()['fixture']
        assert pending['status'] == 'pending'
        assert pending.get('err') is None
        assert tracker.update.call_args.args[0][0]['status'] == 'pending'
        collector._commit_snap({**pending, 'status': 'ok', 'deferred': False, 'conn': {'total': 42}})
        collector._round()
        latest = collector.get_snapshot()['fixture']
        assert latest['status'] == 'ok' and latest['conn']['total'] == 42
        engine.probe.assert_not_called()
    finally:
        engine._executor.close()
        collector._executor.close()


@pytest.mark.parametrize("kind", ["sqlserver", "sqlserver_jdbc"])
def test_session_sql_passes_readonly_guard_and_retains_idle_sessions(kind):
    from modules.inspection.sql_safety import assert_inspection_sql

    query = queries.CONNECTION_TEMPLATES[queries.normalize_db_type(kind)]
    assert_inspection_sql(query)
    assert "LEFT JOIN" in query
    assert "PARTITION BY session_id" in query
    assert "r.request_rank = 1" in query
    assert "s.session_id <> @@SPID" in query
