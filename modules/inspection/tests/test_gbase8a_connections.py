# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import os
import time
from unittest.mock import Mock

import pymysql
import pytest

from modules.core import paths
from modules.db_types.compatibility import connect_gbase8a
from modules.db_types.gbase8a_connections import BACKOFF_SECONDS, connection_endpoint, cooldown_file
from modules.entrypoints import main_gbase8a
from modules.inspection.engine import BaseInspectionEngine
from modules.monitor import jdbc_collect_cli


def test_1040_pauses_connections_to_original_endpoint_until_expiry(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    raw = Mock()
    dial = Mock(side_effect=[pymysql.OperationalError(1040, 'Too many connections'), raw, raw])
    monkeypatch.setattr(pymysql, 'connect', dial)
    primary = dict(host='db.example', port=5258, user='reader', password='fixture',
                   gbase8a_allow_plaintext=True)
    monitor_source = dict(primary, ssh_tunnel=True, ssh_host='bastion.example')

    with pytest.raises(pymysql.OperationalError, match='1040'):
        connect_gbase8a(primary)
    prepare = Mock(side_effect=AssertionError('cooldown must be checked before opening the tunnel'))
    monkeypatch.setattr(jdbc_collect_cli, 'prepare_db_endpoint', prepare)
    with pytest.raises(ConnectionError, match='1040'):
        jdbc_collect_cli._collect({'db_type': 'gbase8a', 'source': monitor_source})
    prepare.assert_not_called()
    forwarded = dict(primary, host='127.0.0.1', port=31000, _tunnel_ready=True,
                     _gbase8a_endpoint=connection_endpoint(monitor_source))
    with pytest.raises(ConnectionError, match='1040'):
        connect_gbase8a(forwarded)
    assert dial.call_count == 1

    connect_gbase8a(dict(primary, port=5259))
    marker = cooldown_file(primary)
    expired = time.time() - BACKOFF_SECONDS - 1
    os.utime(marker, (expired, expired))
    assert connect_gbase8a(forwarded) is raw
    assert dial.call_count == 3


def test_regular_authentication_error_does_not_start_cooldown(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    dial = Mock(side_effect=pymysql.OperationalError(1045, 'Access denied'))
    monkeypatch.setattr(pymysql, 'connect', dial)
    options = dict(host='localhost', port=5258, user='reader', password='fixture')
    for _ in range(2):
        with pytest.raises(pymysql.OperationalError, match='1045'):
            connect_gbase8a(options)
    assert dial.call_count == 2
    assert not cooldown_file(options).exists()


def test_gbase8a_connect_clamps_handshake_to_read_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    raw = Mock()
    dial = Mock(return_value=raw)
    monkeypatch.setattr(pymysql, 'connect', dial)

    connect_gbase8a(dict(host='localhost', port=5258, user='reader', password='fixture',
                         read_timeout=2, connect_timeout=30))

    kwargs = dial.call_args.kwargs
    assert kwargs['connect_timeout'] == 2
    assert kwargs['read_timeout'] == 2
    assert kwargs['write_timeout'] == 2


def test_gbase8a_handshake_bounded_by_connect_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    raw = Mock()
    dial = Mock(return_value=raw)
    monkeypatch.setattr(pymysql, 'connect', dial)

    connect_gbase8a(dict(host='localhost', port=5258, user='reader', password='fixture',
                         read_timeout=15, connect_timeout=2))

    kwargs = dial.call_args.kwargs
    assert kwargs['connect_timeout'] == 2
    assert kwargs['read_timeout'] == 2
    assert raw._read_timeout == 15
    raw._sock.settimeout.assert_called_once_with(15)


@pytest.mark.parametrize('failure_stage', [None, 'collect', 'report'])
def test_inspection_reuses_then_closes_primary_connection(monkeypatch, failure_stage):
    raw = Mock()
    dial = Mock(return_value=raw)
    monkeypatch.setattr(main_gbase8a, 'connect_gbase8a', dial)
    parsed = Mock(major=9, family='gbase8a-9.5', build='fixture')
    monkeypatch.setattr(main_gbase8a.gbase_compat, 'fetch_gbase8a_version',
                        lambda cursor: ('GBase 8a 9.5', parsed))

    def collect(inspector, *args):
        assert inspector.connect()[0]
        if failure_stage == 'collect':
            raise ValueError('collection failed')
        return True, 'GBase 8a 9.5'

    def report(inspector, *args):
        assert inspector.conn is raw
        raw.close.assert_not_called()
        if failure_stage == 'report':
            raise ValueError('report failed')
        return 'report.docx'

    monkeypatch.setattr(BaseInspectionEngine, 'collect_data', collect)
    monkeypatch.setattr(BaseInspectionEngine, 'generate_report', report)
    wrapper = main_gbase8a.getData('localhost', 5258, 'reader', 'fixture', template_id=1)
    if failure_stage == 'collect':
        with pytest.raises(ValueError, match='collection failed'):
            wrapper.checkdb()
    else:
        wrapper.checkdb()
        if failure_stage == 'report':
            with pytest.raises(ValueError, match='report failed'):
                wrapper.generate_report('report.docx')
        else:
            assert wrapper.generate_report('report.docx') == 'report.docx'
    assert wrapper.conn_db2 is None
    wrapper.close()
    raw.cursor.return_value.close.assert_called_once()
    raw.close.assert_called_once()
    dial.assert_called_once()
