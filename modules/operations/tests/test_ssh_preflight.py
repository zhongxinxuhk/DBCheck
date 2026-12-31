# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

from flask import Flask, g
import paramiko
import pytest

from modules.operations import ssh_preflight as checks
from modules.operations.routes import bp

URL = "/api/operations/inventory/test-ssh"
DATA = dict(ssh_host="fixture.invalid", ssh_port=22, ssh_user="monitor",
            ssh_password="secret", ssh_enabled=True, ssh_tunnel=False)
BOTH = dict(DATA, ssh_tunnel=True, host="localhost", port=3306, db_type="mysql")


@pytest.fixture
def env(monkeypatch):
    app = Flask(__name__)
    app.register_blueprint(bp)
    principal = SimpleNamespace(is_admin=False, is_anonymous=False, roles=["operator"])

    @app.before_request
    def login():
        g.security_principal = principal

    peer = Mock()
    sock = Mock()
    connect = Mock(return_value=sock)
    sample = Mock(return_value=dict(host_collector_source="shell", host_cpu=0,
                                    host_mem=62.1, host_swap_pct=0, extra="secret"))
    lease = Mock(return_value=nullcontext())
    monkeypatch.setattr(checks.socket, "create_connection", connect)
    monkeypatch.setattr(checks, "build_ssh_client", lambda: peer)
    monkeypatch.setattr(checks.SSHHostSampler, "sample_ssh_host", sample)
    monkeypatch.setattr(checks, "inspection_lease", lease)
    return SimpleNamespace(client=app.test_client(), peer=peer, sock=sock, principal=principal,
                           connect=connect, sample=sample, lease=lease,
                           forward=peer.get_transport.return_value.open_channel)


def test_ssh_without_database_and_no_secrets(env):
    response = env.client.post(URL, json=DATA)
    assert response.json["passed"] and "CPU 0%" in response.json["steps"][-1]["message"]
    assert b"secret" not in response.data and response.headers["Cache-Control"] == "no-store"
    env.sample.assert_called_once_with(env.peer)
    env.forward.assert_not_called()
    env.lease.assert_not_called()
    env.sock.close.assert_called_once()
    env.peer.close.assert_called_once()


def test_key_tunnel_only_and_lease(env):
    response = env.client.post(URL, json=dict(BOTH, ssh_key_file="fixture",
                                              ssh_key_password="phrase", ssh_enabled=False))
    assert response.json["passed"]
    assert env.peer.connect.call_args.kwargs['passphrase'] == "phrase"
    assert "password" not in env.peer.connect.call_args.kwargs
    env.sample.assert_not_called()
    assert env.lease.call_args.args[0]["ssh_host"] == DATA["ssh_host"]
    env.forward.assert_called_once_with("direct-tcpip", ("localhost", 3306), ("127.0.0.1", 0), timeout=6)
    env.forward.return_value.close.assert_called_once()
    env.peer.close.assert_called_once()


@pytest.mark.parametrize("failure", [paramiko.ChannelException(1, "secret"), TimeoutError("secret")])
def test_forward_failure_retains_sample(env, failure):
    env.forward.side_effect = failure
    response = env.client.post(URL, json=BOTH)
    assert not response.json["passed"] and b"secret" not in response.data
    assert [s["passed"] for s in response.json["steps"]] == [True, True, False, True]
    env.peer.close.assert_called_once()


def test_invalid_and_unauthorized_never_connect(env):
    for data in [dict(DATA, ssh_enabled=False), dict(DATA, ssh_port=0), dict(DATA, ssh_user=" ")]:
        assert env.client.post(URL, json=data).status_code == 400
    env.principal.roles = []
    assert env.client.post(URL, json=DATA).status_code == 403
    env.connect.assert_not_called()


def test_failed_auth_releases_and_retry_shows_partial(env):
    env.peer.connect.side_effect = paramiko.AuthenticationException("secret")
    response = env.client.post(URL, json=BOTH)
    assert not response.json["passed"] and b"secret" not in response.data
    env.forward.assert_not_called()
    env.sample.assert_not_called()
    env.peer.connect.side_effect = None
    env.sample.return_value = dict(host_collector_source="powershell", host_mem=45)
    result = env.client.post(URL, json=DATA).json
    assert not result["passed"] and "内存 45%" in result["steps"][-1]["message"]
    assert "CIM/WMI" in result["steps"][-1]["message"]
    assert env.peer.close.call_count == env.sock.close.call_count == 2


def test_limit_blocks_tunnel_and_releases_ssh(env):
    env.lease.side_effect = checks.DatabaseSessionDeferred("secret")
    response = env.client.post(URL, json=BOTH)
    assert not response.json["passed"] and b"secret" not in response.data
    env.forward.assert_not_called()
    env.peer.close.assert_called_once()


def test_busy_host_releases_slot(env, monkeypatch):
    sem = Mock()
    lock = Mock()
    lock.acquire.return_value = False
    monkeypatch.setattr(checks, "_SSH_GLOBAL_SEM", sem)
    monkeypatch.setattr(checks, "_get_ssh_host_lock", lambda host: lock)
    assert not env.client.post(URL, json=DATA).json["passed"]
    sem.release.assert_called_once()
    env.connect.assert_not_called()


def test_windows_native_core_metrics_without_wmi(env):
    env.sample.return_value = dict(host_collector_source="powershell", host_wmi_available=False,
                                   host_cpu=0, host_mem=18, host_disk_max_pct=80.5)
    result = env.client.post(URL, json=DATA).json
    detail = result["steps"][-1]["message"]
    assert result["passed"] and "CPU 0%" in detail and "内存 18%" in detail
    assert "固定盘最高使用率 80.5%" in detail and "WMI 不可用" in detail
    assert "磁盘读写速率不可用" in detail and "分页文件使用率不可用" in detail
    env.sample.return_value.update(host_disk_read_mb_s=0, host_disk_write_mb_s=2.1)
    detail = env.client.post(URL, json=DATA).json["steps"][-1]["message"]
    assert "读 0 MiB/s" in detail and "写 2.1 MiB/s" in detail
    assert "磁盘读写速率不可用" not in detail


def test_windows_disk_survives_unreadable_memory(env):
    env.sample.return_value = dict(host_collector_source="powershell", host_wmi_available=False,
                                   host_disk_max_pct=0)
    result = env.client.post(URL, json=DATA).json
    message = result["steps"][-1]["message"]
    assert not result["passed"] and "固定盘最高使用率 0%" in message
    assert "未读取到CPU、内存" in message and "内存 0%" not in message
