# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

from datetime import datetime
from unittest.mock import Mock

import pytest
from bs4 import BeautifulSoup

from modules.web import ops_assistant as ops


def test_static_only(monkeypatch):
    import sqlite3
    connect = Mock(side_effect=AssertionError)
    monkeypatch.setattr(sqlite3, 'connect', connect)
    result = ops.analyze('change', '', 'DELETE FROM t; DROP TABLE t', None)
    assert '高风险' in result and '阻断' in result
    assert 'DELETE FROM t' not in result
    result = ops.analyze('slow', '', 'select * from t where uid=1 ---计划--- Seq Scan', None)
    assert 'uid' in result and '全表扫描' in result
    connect.assert_not_called()


def test_lock_graph():
    output = ops.locks('1->2\n2->3\n4->2\n7->8\n8->7')
    assert '1 → 2 → 3' in output and '4 → 2 → 3' in output and '循环等待' in output
    with pytest.raises(ops.InputError):
        ops.locks('1->2\n1->3')


def test_capacity():
    data = [{'ts': 0, 'tbs_json': '[{"name":"a","free_pct":25}]'},
            {'ts': 86400, 'tbs_json': '[{"name":"a","free_pct":20}]'}]
    result = ops.capacity(data, 'b 2026-10-11 50 100\nb 2026-10-12 50 100')
    assert '剩余 4.0 天' in result and '预警' in result and '无净增长' in result
    assert '第二个' in ops.capacity(data[:1], '')
    with pytest.raises(ops.InputError):
        ops.capacity([], 'a 2026-10-11 50 0')


def test_params(monkeypatch):
    from modules.web import chat_docs
    fetch = Mock(return_value=BeautifulSoup(
        '<a id="sysvar_conn"></a><table><tr><td>System Variable</td><td>conn</td></tr>'
        '<tr><td>Minimum Value</td><td>1</td></tr><tr><td>Maximum Value</td><td>50</td></tr></table>',
        'html.parser'))
    monkeypatch.setattr(chat_docs, '_fetch', fetch)
    assert '超出' in ops.parameter('conn=60')
    fetch.assert_called_once_with(chat_docs._PAGES['mysql'])
    with pytest.raises(ops.InputError):
        ops.parameter('https://example.org')


def test_diff_and_no_fix_sql():
    rows = [dict(inspect_time='now', auto_analyze='[{"col1":"A","fix_sql":"secret"},{"col1":"B"}]'),
            dict(inspect_time='then', auto_analyze=[{'title': 'B'}, {'title': 'C'}])]
    result = ops.comparison(rows)
    assert '新增（1） A' in result and '持续（1） B' in result and '未检出（1） C' in result
    assert 'secret' not in result
    assert '至少两次' in ops.comparison([])
    assert '不完整' in ops.comparison([dict(inspect_time='now', risk_count=1), rows[1]])


def test_backup():
    rows = [dict(status='failed', started_at='2026-12-10'), dict(status='success', started_at='2026-12-01')]
    result = ops.backups(rows, datetime(2026, 12, 11))
    assert '失败 1 次' in result and '超过 24' in result and '校验值' in result
    assert '无成功' in ops.backups(rows[:1], datetime.now())


@pytest.mark.parametrize('mode', ['fault', 'day', 'week', 'incident'])
def test_report(mode, monkeypatch):
    import modules.pro
    from modules.monitor import history_store
    manager = Mock()
    manager.get_all_instances.return_value = [dict(id='a', db_type='mysql')]
    manager.get_inspection_history.return_value = [
        dict(inspect_time=datetime.now().isoformat(), auto_analyze=[dict(col1='磁盘')])]
    monkeypatch.setattr(modules.pro, 'get_instance_manager', lambda: manager)
    monkeypatch.setattr('modules.access.filter_visible', lambda user, rows, kind: rows)
    store = Mock()
    store.query.return_value = [dict(ts=100, conn_blocked=5)]
    monkeypatch.setattr(history_store, 'get_history_store', lambda: store)
    with pytest.raises(PermissionError):
        ops.analyze(mode, 'hidden', '', object())
    store.query.assert_not_called()
    result = ops.analyze(mode, 'a', 'deadlock password=hidden', object())
    assert '死锁' in result and '磁盘' in result and '阻塞会话' in result and 'hidden' not in result
    assert ('最近 7 天' if mode == 'week' else '最近 1 天') in result
    if mode == 'incident':
        assert '异常采样首末' in result


def test_summary_is_qa(monkeypatch):
    from modules.web import app
    monkeypatch.setattr(app, '_chat_sessions', {})
    monkeypatch.setattr(app, '_load_ai_config', lambda: {'backend': 'ollama'})
    llm = Mock(return_value='分析完成')
    monkeypatch.setattr(app, '_call_llm', llm)
    message = '/解读 巡检报告，查看所有实例'
    assert app._try_platform_query(message) is None
    assert app._classify_chat_intent(message) == 'qa'
    app._add_to_history('test', 'user', 'private')
    answer = app._answer_chat_qa('test', message, context={'sql_content': 'secret'})
    assert answer['answer'] == '分析完成'
    assert 'private' not in llm.call_args.args[0] and 'secret' not in llm.call_args.args[1]
