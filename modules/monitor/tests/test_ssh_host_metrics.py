# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

from contextlib import nullcontext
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
