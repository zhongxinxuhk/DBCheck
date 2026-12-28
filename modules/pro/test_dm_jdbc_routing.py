# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import subprocess
import sys
from unittest.mock import patch

from modules.pro.metrics_collector import MetricsCollector


def test_dm_import_without_native_driver_is_quiet():
    result = subprocess.run(
        [sys.executable, '-c',
         "import sys; sys.modules['dmPython'] = None; import modules.entrypoints.main_dm"],
        capture_output=True, text=True, timeout=30, check=True,
    )
    assert 'pip install dmpython' not in result.stdout + result.stderr
    assert '本次移动 0 项' not in result.stdout


def test_dm_metrics_use_isolated_jdbc_when_available():
    with patch('modules.core.paths.PORTABLE_ROOT', None), patch(
        'modules.entrypoints.main_dm._find_dm_jdbc_jar', return_value='driver.jar'
    ) as jar:
        source = {'db_type': 'dm'}
        resolve = MetricsCollector._jdbc_metrics_driver
        assert resolve(source, 'dm') == 'dm'
        jar.return_value = None
        assert resolve(source, 'dm') is None
        assert resolve(dict(source, driver_version='8'), 'dm') == 'dm'
