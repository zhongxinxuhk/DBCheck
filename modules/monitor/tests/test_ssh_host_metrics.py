# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import base64
from contextlib import nullcontext
import json
import time
from unittest.mock import Mock

import paramiko
import pytest

from modules.monitor import screen_metrics
from modules.pro.metrics_collector import MetricsCollector


@pytest.fixture
def collector(tmp_path, monkeypatch):
    sample = MetricsCollector(db_path=str(tmp_path / 'samples.db'))
    monkeypatch.setattr('modules.inspection.sql_safety.inspection_lease', lambda *a, **kw: nullcontext())
    monkeypatch.setattr('modules.pro.metrics_collector.get_collector', lambda: sample)
    return sample


SOURCE = dict(id='demo', db_type='gbase8a', host='db.invalid', port=5258,
              ssh_enabled=True, ssh_tunnel=False, ssh_host='host.invalid',
              ssh_user='monitor', ssh_password='fixture')
PAYLOAD = (b'{"host_collector_source":"shell","host_cpu":5,"host_mem":7,'
           b'"host_swap":0,"host_load1":1,"available":false,"instance_id":"wrong"}')


def peer_with_output(monkeypatch, data):
    peer = Mock()
    monkeypatch.setattr(paramiko, 'SSHClient', lambda: peer)
    peer.get_transport.return_value.remote_version = 'OpenSSH'
    streams = peer.exec_command.return_value = (Mock(), Mock(), Mock())
    ch = streams[1].channel
    ch.recv_ready.side_effect = [True, True, False]
    ch.recv.side_effect = [data[:14], data[14:]]
    ch.recv_stderr_ready.return_value = False
    ch.recv_exit_status.return_value = 0
    return peer, ch


def test_direct_gbase_linux_banner_to_dashboard(collector, monkeypatch):
    peer, ch = peer_with_output(monkeypatch, b'\xffWelcome\r\n' + PAYLOAD + b'\nGoodbye\n')
    collector._connect = Mock(return_value=Mock())
    collector._collect_deep = Mock(return_value={})
    collector._collect_metrics_subprocess = Mock(return_value=dict(available=True))
    snap = collector.collect_one(SOURCE)
    assert snap['available'] and snap['instance_id'] == 'demo'
    assert peer.connect.call_args.kwargs['password'] == 'fixture'
    assert peer.exec_command.call_count == 1
    ch.close.assert_called_once()
    peer.close.assert_called_once()
    collector.store.save_snapshot('demo', snap['ts'], snap)
    host = screen_metrics._read_host_metrics('demo')
    assert (host['host_cpu'], host['host_mem'], host['host_swap_pct'], host['host_load1']) == (5, 7, 0, 1)


@pytest.mark.parametrize('data', [PAYLOAD + b'\n' + PAYLOAD, b'notice\n' + PAYLOAD[:-1]])
def test_reject_ambiguous_or_truncated(collector, monkeypatch, data):
    peer, ch = peer_with_output(monkeypatch, data)
    assert collector._run_host_script(peer, 'sh -s', '')['host_collector_source'] == 'unavailable'
    ch.close.assert_called_once()


def test_probe_failure_and_cooldown_keep_ssh(collector):
    collector._tcp_probe = Mock(return_value=(False, None))
    collector._collect_host_via_ssh = Mock(return_value=dict(host_cpu=0, host_collector_source='shell'))
    source = dict(SOURCE, db_type='mysql')
    for until in (0, time.time() + 30):
        collector._cooldown['demo'] = until
        snap = collector.collect_one(source)
        assert not snap['available'] and snap['host_cpu'] == 0
    assert collector._collect_host_via_ssh.call_count == 2
    collector._tcp_probe.assert_called_once()


def test_auth_failure_and_missing_host_never_use_local(collector, monkeypatch):
    peer, _ = peer_with_output(monkeypatch, b'')
    peer.connect.side_effect = paramiko.AuthenticationException('private fixture')
    collector._collect_host_local = Mock()
    result = collector._collect_host(SOURCE)
    assert '认证失败' in result['host_error'] and 'private' not in str(result)
    peer.close.assert_called_once()
    assert collector._collect_host(dict(SOURCE, host='localhost', ssh_host=''))['host_collector_source'] == 'unavailable'
    collector._collect_host_local.assert_not_called()
    assert 'private' not in screen_metrics._screen_host_error('SSH 采集失败: private')


def test_disk_baseline_reset_after_missing_sample(collector, monkeypatch):
    monkeypatch.setattr('modules.pro.metrics_collector.time.time', Mock(side_effect=[1, 3, 5]))
    collector._collect_host = Mock(side_effect=[
        dict(host_disk_read_bytes=0), dict(host_disk_read_bytes=2**21),
        dict(host_collector_source='unavailable'), dict(host_disk_read_bytes=2**24)])
    for rate in (None, 1, None, None):
        snap = {}
        collector._attach_host(snap, 'demo', SOURCE)
        assert snap.get('host_disk_read_mb_s') == rate


@pytest.mark.parametrize('banner', ['OpenSSH_for_Windows_9.5', 'Win32-OpenSSH_8.9', 'OpenSSH-Win64'])
def test_windows_pwsh_fallback_and_service_names(collector, monkeypatch, banner):
    data = dict(host_collector_source='powershell', host_cpu=0, host_mem=60,
                host_services=[dict(display_name='数据库服务')], host_services_running=1)
    frame = base64.b64encode(json.dumps(data, ensure_ascii=False).encode())
    peer, ch = peer_with_output(monkeypatch, b'\xffnotice\nDBPULSE_JSON:B64:' + frame + b'\r\n')
    peer.get_transport.return_value.remote_version = 'SSH-2.0-' + banner
    failed = Mock()
    failed.recv_ready.return_value = False
    failed.recv_stderr_ready.return_value = False
    failed.recv_exit_status.return_value = 9009
    peer.exec_command.side_effect = [(Mock(), Mock(channel=failed), Mock()), peer.exec_command.return_value]
    result = collector._collect_host(SOURCE)
    assert result == data
    assert [c.args[0].split()[0] for c in peer.exec_command.call_args_list] == ['powershell.exe', 'pwsh.exe']
    assert all(c.kwargs['timeout'] == 30 for c in peer.exec_command.call_args_list)
    failed.close.assert_called_once()
    ch.close.assert_called_once()
    peer.connect.assert_called_once()
    peer.close.assert_called_once()


@pytest.mark.parametrize('frame', [b'B64:invalid!', b'{}\nDBPULSE_JSON:{}'])
def test_windows_invalid_frame_does_not_retry(collector, monkeypatch, frame):
    peer, ch = peer_with_output(monkeypatch, b'DBPULSE_JSON:' + frame)
    peer.get_transport.return_value.remote_version = 'SSH-2.0-OpenSSH_for_Windows_9.1'
    result = collector._collect_host(SOURCE)
    assert result['host_collector_source'] == 'unavailable'
    peer.exec_command.assert_called_once()
    ch.close.assert_called_once()


def test_windows_denied_memory_safe_diagnostic(collector, monkeypatch):
    peer, _ = peer_with_output(monkeypatch, b'')
    peer.get_transport.return_value.remote_version = 'SSH-2.0-OpenSSH_for_Windows_9.5'
    collector._run_host_script = Mock(return_value={
        'host_collector_source': 'unavailable', 'host_error': 'cannot read Win32_OperatingSystem private'})
    result = collector._collect_host(SOURCE)
    assert 'CIM/WMI' in screen_metrics._screen_host_error(result['host_error'])
    assert 'private' not in str(result)
    collector._run_host_script.assert_called_once()


def test_native_rates_preserved_in_monitor_and_report(collector):
    from datetime import datetime
    from modules.monitor import report_samples

    collector._collect_host = Mock(return_value=dict(
        host_collector_source="powershell", host_wmi_available=False, host_cpu=0,
        host_mem=18, host_disk_max_pct=82, host_disk_read_mb_s=0, host_disk_write_mb_s=3.5))
    snapshot = {}
    collector._attach_host(snapshot, "demo", SOURCE)
    collector.store.save_snapshot("demo", datetime.now().isoformat(), snapshot)
    row = screen_metrics._read_host_metrics("demo")
    assert row["host_disk_max_pct"] == 82 and row["host_wmi_available"] is False
    assert row["host_disk_read_mb_s"] == 0 and row["host_disk_write_mb_s"] == 3.5
    assert "host_swap_pct" not in row
    report = report_samples._row(datetime.now(), snapshot)
    assert report["宿主来源"] == "powershell" and report["宿主固定盘最高使用率（%）"] == 82
    assert report["宿主磁盘读（MiB/s）"] == 0 and report["宿主交换空间（%）"] is None
