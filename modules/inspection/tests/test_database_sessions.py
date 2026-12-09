# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modules.core import paths
from modules.entrypoints.main_mysql import MySQLInspector
from modules.inspection import sql_safety
from modules.monitor import jdbc_collect_cli
from modules.pro.metrics_collector import MetricsCollector


@pytest.mark.parametrize('error', [
    "(1040, 'Too many connections')",
    "(1203, 'User already has more than max_user_connections active connections')",
    'SQLSTATE[53300]: remaining connection slots are reserved',
    'FATAL: too many connections for role "inspector"',
    'ORA-00020: maximum number of processes exceeded',
    'ORA-02391: exceeded simultaneous SESSIONS_PER_USER limit',
    'SQL1040N The maximum number of applications is already connected',
    'Server has reached its maximum number of allowed user connections (17809)',
    'ERR max number of clients reached',
    '超过最大会话数限制',
])
def test_known_server_session_limits(error):
    assert sql_safety.is_session_limit_error(error)


@pytest.mark.parametrize('error', [
    'connection on port 53300: Connection refused',
    "(1045, 'Access denied for user')",
    'Too many locks',
    'GBase 8a 返回 1040 Too many connections，已暂停向该端点建立新连接',
])
def test_other_errors_do_not_trigger_session_backoff(error):
    assert not sql_safety.is_session_limit_error(error)


def test_monitor_and_metrics_both_skip_occupied_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    source = {'host': 'db.example', 'port': 5432, 'db_type': 'pg',
              'id': 'fixture', 'user': 'metrics', 'database': 'postgres'}
    inspection = dict(source, host='DB.EXAMPLE.', user='inspector', database='app')
    dial = Mock(side_effect=AssertionError('busy endpoints must never reach the driver'))
    monkeypatch.setattr(jdbc_collect_cli, 'prepare_db_endpoint', dial)
    metrics = MetricsCollector(db_path=':memory:')
    monkeypatch.setattr(metrics, '_attach_host', Mock())
    monkeypatch.setattr(metrics, '_tcp_probe', dial)

    def monitor():
        with pytest.raises(sql_safety.DatabaseSessionDeferred, match='已有巡检'):
            jdbc_collect_cli._collect({'source': source, 'db_type': 'pg'})
        return metrics.collect_one(source)

    with sql_safety.inspection_lease(inspection, 'postgresql'):
        with ThreadPoolExecutor(max_workers=1) as executor:
            assert executor.submit(monitor).result(timeout=5)['status'] == 'deferred'
        with sql_safety.inspection_lease(dict(source, port=5433), 'pg', wait=0):
            pass
    dial.assert_not_called()
    with sql_safety.inspection_lease(source, 'pg', wait=0):
        pass


def test_connection_limit_pauses_other_drivers_until_expiry(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    source = {'host': 'db.example', 'port': 1521, 'user': 'inspection'}
    jdbc_source = dict(source, jdbc_url='jdbc:oracle:thin:@//DB.EXAMPLE:1521/orcl', user='monitor')
    with pytest.raises(RuntimeError, match='ORA-00020'):
        with sql_safety.inspection_lease(source, 'oracle'):
            raise RuntimeError('ORA-00020: maximum number of processes exceeded')

    with pytest.raises(sql_safety.DatabaseSessionDeferred, match='已暂停'):
        with sql_safety.inspection_lease(jdbc_source, 'oracle_jdbc', wait=0):
            pass
    with sql_safety.inspection_lease(dict(source, port=1522), 'oracle', wait=0):
        pass

    # Move the shared expiry into the past without changing the process clock.
    with sql_safety.closing(sql_safety.sqlite3.connect(sql_safety._lease_db())) as db, db:
        db.execute('UPDATE session_backoff SET expires = 0')
    with sql_safety.inspection_lease(jdbc_source, 'oracle_jdbc', wait=0):
        pass


def test_mysql_reuses_session_and_closes_failed_authentication_setup(monkeypatch):
    inspector = MySQLInspector('localhost', 3306, 'fixture', 'fixture')
    raw = Mock()
    raw.cursor.return_value.fetchone.return_value = ('8.4.0',)
    dial = Mock(return_value=(raw, None))
    monkeypatch.setattr('modules.jdbc_connector.open_jdbc_connection', dial)

    assert inspector.connect_for_inspection() == (True, '8.4.0')
    assert inspector.connect_for_inspection() == (True, '8.4.0')
    dial.assert_called_once()
    sql_safety.close_inspection_sessions(SimpleNamespace(inspector=inspector, conn_db2=raw))
    raw.close.assert_called_once()

    failed = MySQLInspector('localhost', 3306, 'fixture', 'fixture')
    partial_connection = Mock()
    partial_connection.cursor.side_effect = RuntimeError('Too many connections')
    dial.return_value = partial_connection, None
    native_dial = Mock(side_effect=AssertionError('capacity errors must not trigger native fallback'))
    monkeypatch.setattr('pymysql.connect', native_dial)
    assert failed.connect_for_inspection() == (False, 'Too many connections')
    assert failed.conn is None
    partial_connection.close.assert_called_once()
    native_dial.assert_not_called()


def test_gbase8a_cancel_sends_kill_query_before_closing_socket(monkeypatch):
    import pymysql

    executed = []
    ctrl = Mock()
    ctrl.cursor.return_value.__enter__ = lambda s: s
    ctrl.cursor.return_value.__exit__ = lambda s, *a: False
    ctrl.cursor.return_value.execute.side_effect = executed.append
    dial = Mock(return_value=ctrl)
    monkeypatch.setattr(pymysql, 'connect', dial)

    raw_conn = Mock()
    raw_conn.host = '10.0.0.8'
    raw_conn.port = 5258
    raw_conn.user = 'inspector'
    raw_conn.password = 'secret'
    raw_conn.ssl = None
    raw_conn.thread_id.return_value = 4242
    raw_conn.cancel = None

    raw_cur = Mock()
    raw_cur.cancel = None
    raw_cur.stmt = None
    raw_cur._prep = None

    guarded = sql_safety.InspectionConnection(raw_conn, 'gbase8a')
    cursor = sql_safety.InspectionCursor(raw_cur, guarded)
    cursor._cancel()

    assert executed == ['KILL QUERY 4242']
    ctrl.close.assert_called_once()
    raw_conn.close.assert_called_once()


def test_gbase8a_connection_endpoint_matches_inspection_endpoint_ssh_rule():
    from modules.db_types.gbase8a_connections import connection_endpoint

    host_only_ssh = {'host': '127.0.0.1', 'port': 5258, 'ssh_host': 'bastion.example', 'ssh_tunnel': False}
    assert connection_endpoint(host_only_ssh) == ('127.0.0.1', 5258)

    tunneled = {'host': '[::1]', 'ssh_host': 'bastion.example.', 'ssh_tunnel': True}
    assert connection_endpoint(tunneled) == ('bastion.example', 0)


def test_cluster_collector_closes_tunnel_and_kills_process_tree_on_timeout(tmp_path, monkeypatch):
    import subprocess
    from modules.clusters import collector

    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    tunnel = Mock()
    monkeypatch.setattr('modules.ssh.resolve_db_endpoint', lambda *a, **kw: ('127.0.0.1', 31001, tunnel))

    proc = Mock()
    proc.poll.return_value = None
    proc.communicate.side_effect = subprocess.TimeoutExpired(['python'], 35)
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **kw: proc)

    killed = []
    monkeypatch.setattr('modules.core.proc_registry.kill_process_tree', killed.append)

    with pytest.raises(TimeoutError, match='35'):
        collector.collect_node(
            {'host': '10.0.0.9', 'port': 1521, 'db_type': 'oracle', 'user': 'u', 'password': 'p'},
            'rac',
        )

    tunnel.close.assert_called_once()
    assert proc in killed


def test_db_executor_respects_inspection_lease(tmp_path, monkeypatch):
    import threading
    from modules.intelligence import db_executor

    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    monkeypatch.setattr(db_executor, '_exec_pymysql',
                        Mock(side_effect=AssertionError('must not dial while lease is held')))
    source = {'host': '10.0.0.10', 'port': 3306, 'db_type': 'mysql', 'user': 'u', 'password': 'p'}

    out = {}
    with sql_safety.inspection_lease(source, 'mysql'):
        t = threading.Thread(
            target=lambda: out.update(db_executor.execute_instance_query(source, 'SELECT 1'))
        )
        t.start()
        t.join(timeout=5)

    assert out['ok'] is False
    assert '已有巡检' in out['error']
