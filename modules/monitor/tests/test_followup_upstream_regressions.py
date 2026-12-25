# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import base64
import sqlite3
from unittest.mock import Mock

import pytest

from modules.core import paths
from modules.inspection.dal import InspectionTemplateUnavailableError, require_template_db
from modules.inspection.engine import BaseInspectionEngine
from modules.monitor import history_store, screen_metrics
from modules.pro.metrics_collector import MetricsCollector


def test_inspection_reads_runtime_db_and_fails_without_templates(tmp_path, monkeypatch):
    resource_root = tmp_path / '_internal'
    runtime_db = tmp_path / 'data' / 'inspection.db'
    legacy_db = resource_root / 'data' / 'inspection.db'
    monkeypatch.setattr(paths, 'PROJECT_ROOT', resource_root)
    monkeypatch.setattr(paths, 'INSPECTION_DB', runtime_db)
    collector = BaseInspectionEngine('127.0.0.1', 3306, 'fixture', 'fixture', template_id=1)
    collector.db_type = 'mysql'
    collector.conn = Mock()
    monkeypatch.setattr(collector, 'connect', lambda: (True, 'fixture-version'))
    monkeypatch.setattr(collector, '_bind_self_instance', lambda: None)
    with pytest.raises(InspectionTemplateUnavailableError, match='巡检模板库不存在'):
        collector.collect_data()

    legacy_db.parent.mkdir(parents=True)
    legacy_db.touch()
    assert require_template_db() == str(legacy_db)
    runtime_db.parent.mkdir()
    with sqlite3.connect(runtime_db) as db:
        db.execute('CREATE TABLE inspection_chapter (id, template_id, sort_order)')
        db.execute('CREATE TABLE inspection_query (chapter_id, query_key, query_sql, enabled, sort_order)')
    assert require_template_db() == str(runtime_db)
    with pytest.raises(InspectionTemplateUnavailableError, match='没有可执行的查询'):
        collector.collect_data()


def test_sqlserver_home_uses_selected_jdbc_backend(monkeypatch):
    collector = MetricsCollector(db_path=':memory:')
    jdbc = Mock(return_value=(Mock(), {}))
    native = Mock()
    monkeypatch.setattr('modules.monitor.jdbc_collect_cli.open_monitor_jdbc', jdbc)
    monkeypatch.setattr('modules.db_types.compatibility.connect_sqlserver', native)
    source = {'db_type': 'sqlserver_jdbc', 'host': '127.0.0.1', 'port': 1433,
              'database': 'app', 'driver_version': 'selected', 'trust_server_certificate': False}
    collector._connect(dict(source, connection_mode='jdbc'))
    jdbc_type, options = jdbc.call_args.args
    assert jdbc_type == 'sqlserver_jdbc'
    assert options['driver_version'] == 'selected'
    assert options['trust_server_certificate'] is False
    native.assert_not_called()
    collector._connect(dict(source, connection_mode='odbc'))
    native.assert_called_once()


def test_dashboard_group_filters_current_rollup():
    def source(group, qps):
        return {'name': group, 'db_type': 'pg', 'group': group, 'host': '', 'port': 5432,
                'label': group, 'status': 'ok', 'qps': qps}

    collector = screen_metrics.ScreenCollector()
    collector.get_snapshot = lambda: {'a': source('prod', 5), 'b': source('test', 8)}
    collector._trend.append({'ts': 10, 'qps': 13, 'tps': 0,
                             'by_group': {'prod': (5, 0), 'test': (8, 0)}})
    overview = screen_metrics.build_overview(collector, 'prod')
    assert overview['kpis']['total_qps'] == 5
    assert overview['trend'] == [{'ts': 10, 'qps': 5}]
    assert overview['all_groups'] == ['prod', 'test']
    assert [node['id'] for node in overview['nodes']] == ['a']


def test_dashboard_history_uses_sample_group_after_source_moves(tmp_path, monkeypatch):
    store = history_store.HistoryStore(str(tmp_path / 'history.db'))
    try:
        store.write_snap({'id': 'a', 'ts': 100, 'status': 'ok', 'group': 'old', 'qps': 5})
        store.write_snap({'id': 'a', 'ts': 110, 'status': 'ok', 'group': 'new', 'qps': 8})
        store._flush()
        monkeypatch.setattr(history_store, 'get_history_store', lambda: store)
        collector = screen_metrics.ScreenCollector()
        collector.get_snapshot = lambda: {'a': {'group': 'new', 'name': 'source'}}
        monkeypatch.setattr(screen_metrics, 'get_screen_collector', lambda: collector)
        result = screen_metrics.build_history_overview(90, 120, 105, 'old')
        assert result['all_groups'] == ['new', 'old']
        assert result['kpis']['total_qps'] == 5
        assert [(n['group'], n['name']) for n in result['nodes']] == [('old', 'source')]
        after_move = screen_metrics.build_history_overview(90, 120, 115, 'old')
        assert not after_move['nodes']
        assert after_move['trend'] == [{'ts': 100, 'qps': 5}]
    finally:
        store.stop()


def test_windows_host_metrics_are_collected_only_after_posix_fails(monkeypatch):
    collector = MetricsCollector(db_path=':memory:')
    peer = Mock()
    monkeypatch.setattr('paramiko.SSHClient', lambda: peer)
    run = Mock(side_effect=[
        {'host_collector_source': 'unavailable'},
        {'host_collector_source': 'powershell', 'host_services_running': 2},
    ])
    monkeypatch.setattr(collector, '_run_host_script', run)
    ssh = {'host': 'fixture', 'port': 22, 'user': 'fixture', 'key_file': '', 'password': ''}
    assert collector._collect_host_via_ssh(ssh)['host_services_running'] == 2
    _, command, script = run.call_args.args
    assert command.startswith('powershell.exe ')
    assert 'Win32_Service' in script
    launcher = base64.b64decode(command.split()[-1]).decode('utf-16-le')
    assert 'ReadToEnd' not in launcher
    assert f'$size={len(script.encode("ascii"))};' in launcher
    assert 'if ($n -le 0) { exit 2 }' in launcher
    peer.close.assert_called_once()


def test_windows_openssh_skips_posix(monkeypatch):
    collector = MetricsCollector(db_path=':memory:')
    peer = Mock()
    peer.get_transport.return_value.remote_version = 'SSH-2.0-OpenSSH_for_Windows_9.5'
    monkeypatch.setattr('paramiko.SSHClient', lambda: peer)
    run = Mock(return_value={'host_collector_source': 'powershell'})
    monkeypatch.setattr(collector, '_run_host_script', run)
    collector._collect_host_via_ssh(dict(host='fixture', port=22, user='fixture',
                                         key_file='', password=''))
    run.assert_called_once()
    assert run.call_args.args[1].startswith('powershell.exe ')
    peer.close.assert_called_once()


def test_windows_ssh_output():
    def collect(out, err=b''):
        peer = Mock()
        channel = Mock()
        peer.exec_command.return_value = Mock(), Mock(channel=channel), Mock()
        channel.recv_ready.side_effect = [True, False, False]
        channel.recv.return_value = out
        channel.recv_stderr_ready.side_effect = [True, False]
        channel.recv_stderr.return_value = err
        channel.recv_exit_status.return_value = 0
        result = MetricsCollector._run_host_script(peer, 'powershell.exe -Command test', '')
        channel.close.assert_called_once()
        return result

    assert collect(b'banner\r\nDBPULSE_JSON:{"host_collector_source":"powershell"}\r\n') == {
        'host_collector_source': 'powershell'}
    assert '找不到路径' in collect(b'', '找不到路径'.encode('gbk'))['host_error']
    assert collect(b'bad data')['host_collector_source'] == 'unavailable'


@pytest.mark.parametrize('swap', [0, 19.5])
def test_screen_reads_linux_swap_from_old_samples(monkeypatch, swap):
    collector = Mock()
    sample = dict(host_collector_source='shell', host_swap=swap, host_cpu=2)
    collector.store.get_latest.return_value = sample
    collector.store.get_recent.return_value = [dict(ts=100, metrics=sample)]
    monkeypatch.setattr('modules.pro.metrics_collector.get_collector', lambda: collector)
    assert screen_metrics._read_host_metrics('linux')['host_swap_pct'] == swap
    assert screen_metrics._read_host_series('linux')[0]['swap'] == swap


def test_ssh_test_and_monitor_use_same_encrypted_key(monkeypatch, tmp_path):
    from modules.server import inspect
    key = tmp_path / 'fixture'
    key.touch()
    peer = Mock()
    monkeypatch.setattr('paramiko.SSHClient', lambda: peer)
    assert inspect.test_ssh_connection('fixture', 2222, 'monitor', '', str(key), 'fixture')[0]
    collector = MetricsCollector(db_path=':memory:')
    monkeypatch.setattr(collector, '_run_host_script', Mock(return_value={
        'host_collector_source': 'shell', 'host_swap': 0, 'host_cpu': 3, 'host_mem': 8}))
    sample = collector._collect_host_via_ssh(dict(host='fixture', port=2222, user='monitor',
        key_file=str(key), key_password='fixture', password=''))
    assert sample['host_swap_pct'] == 0
    assert peer.connect.call_count == peer.close.call_count == 2
    for call in peer.connect.call_args_list:
        assert call.kwargs['key_filename'] == str(key)
        assert call.kwargs['passphrase'] == 'fixture'
        assert call.kwargs['port'] == 2222
        assert not call.kwargs['allow_agent']


def test_unknown_ssh_banner_survives_closed_posix_channel(monkeypatch, tmp_path):
    collector = MetricsCollector(db_path=str(tmp_path / 'samples.db'))
    peer = Mock()
    peer.get_transport.return_value.remote_version = 'SSH-2.0-custom'
    monkeypatch.setattr('paramiko.SSHClient', lambda: peer)
    monkeypatch.setattr('modules.pro.metrics_collector.get_collector', lambda: collector)
    channel = Mock()
    channel.recv_ready.side_effect = [True, False]
    channel.recv.return_value = (
        b'banner\r\nDBPULSE_JSON:{"host_collector_source":"powershell",'
        b'"host_cpu":12,"host_mem":45,"host_swap_pct":0,"host_services_running":2}\r\n')
    channel.recv_stderr_ready.return_value = False
    channel.recv_exit_status.return_value = 0
    closed = Mock()
    closed.write.side_effect = OSError('Socket is closed')
    first = Mock()
    peer.exec_command.side_effect = [(closed, first, Mock()), (Mock(), Mock(channel=channel), Mock())]
    sample = {'ts': '2026-12-25T10:00:00'}
    collector._attach_host(sample, 'win', dict(ssh_enabled=True, ssh_host='fixture.invalid',
                                              ssh_user='monitor', ssh_password='fixture'))
    collector.store.save_snapshot('win', sample['ts'], sample)
    host = screen_metrics._read_host_metrics('win')
    assert host['host_collector_source'] == 'powershell'
    assert host['host_services_running'] == 2
    assert screen_metrics._read_host_series('win')[0]['mem'] == 45
    assert ' -EncodedCommand ' in peer.exec_command.call_args.args[0]
    first.channel.close.assert_called_once()
    channel.close.assert_called_once()
    peer.close.assert_called_once()


def test_ssh_failure_never_substitutes_local_metrics(monkeypatch):
    collector = MetricsCollector(db_path=':memory:')
    peer = Mock()
    peer.connect.side_effect = OSError('connection refused')
    monkeypatch.setattr('paramiko.SSHClient', lambda: peer)
    monkeypatch.setattr(collector, '_collect_host_local', Mock(return_value={'host_cpu': 1}))
    sample = collector._collect_host(dict(ssh_enabled=True, ssh_host='127.0.0.1', ssh_port=2222))
    assert sample['host_collector_source'] == 'unavailable'
    assert 'host_cpu' not in sample
    peer.close.assert_called_once()
