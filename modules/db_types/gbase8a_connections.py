# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Share GBase 8a connection-limit backoff with collection subprocesses."""

import hashlib
import logging
import time

from modules.core import paths

BACKOFF_SECONDS = 60

_log = logging.getLogger(__name__)


def connection_endpoint(options):
    host = str(options.get('host') or options.get('ip') or '').strip().strip('[]').rstrip('.').lower()
    if host in ('', 'localhost', '127.0.0.1', '::1'):
        ssh_host = str(options.get('ssh_host') or '').strip().rstrip('.').lower()
        host = ssh_host if options.get('ssh_tunnel') and ssh_host else '127.0.0.1'
    return host, int(options.get('port') or 0)


def cooldown_file(options):
    host, port = options.get('_gbase8a_endpoint') or connection_endpoint(options)
    key = hashlib.sha256(f'{host}\n{port}'.encode()).hexdigest()
    return paths.DATA_DIR / 'gbase8a_connection_backoff' / key


def check_cooldown(marker):
    try:
        remaining = BACKOFF_SECONDS - (time.time() - marker.stat().st_mtime)
    except FileNotFoundError:
        return
    except OSError:
        _log.warning('无法读取 GBase 8a 连接退避状态', exc_info=True)
        return
    if remaining > 0:
        raise ConnectionError(
            'GBase 8a 返回 1040 Too many connections，已暂停向该端点建立新连接，请稍后重试')


def record_saturation(marker):
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    except OSError:
        _log.warning('无法记录 GBase 8a 连接退避状态', exc_info=True)
