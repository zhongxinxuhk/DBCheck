# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import json
import time
from unittest.mock import Mock

import pytest
from flask import g

from modules.access import Principal
from modules.web.chat_response import VisibleText


@pytest.fixture
def web(monkeypatch):
    from modules.web import app
    from modules.monitor import screen_metrics
    import modules.pro
    im = Mock()
    im.get_all_instances.return_value = [
        dict(id='1', name='订单库', database='newapi', db_type='pg', port=5432, password='secret'),
        dict(id='2', name='newapi-test', db_type='mysql', enabled=False),
        dict(id='3', name='库存', db_type='mysql', database='shared'),
        dict(id='4', name='报表', db_type='pg', database='shared'),
        dict(id='5', name='hidden', db_type='pg', database='newapi'),
    ]
    monkeypatch.setattr(modules.pro, 'get_instance_manager', lambda: im)
    monkeypatch.setattr('modules.access.filter_visible', lambda actor, rows, kind: rows[:-1])
    collector = Mock(INTERVAL=15)
    collector.get_snapshot.return_value = {
        '1': dict(status='ok', ts=time.time(), conn={'total': 0}, err='secret'),
        '2': dict(status='ok', ts=time.time()),
        '3': dict(status='down', ts=time.time()),
        '4': dict(status='ok', ts=time.time()-1000),
    }
    monkeypatch.setattr(screen_metrics, 'get_screen_collector', lambda: collector)
    monkeypatch.setattr(app, '_call_llm', Mock(side_effect=AssertionError))
    yield app
    app._call_llm.assert_not_called()
    im.get_instance_decrypted.assert_not_called()


@pytest.mark.parametrize('stream', [True, False])
def test_inventory_routes(web, stream):
    with web.app.test_request_context(method='POST', json={'message': 'newapi 看看这个库 的基本信息'}):
        g.security_principal = Principal(id=1)
        if stream:
            result = json.loads(next(iter(web.api_chat_stream().response))[6:])['message']
        else:
            result = web.api_chat().json['message']
        assert all(s in result for s in ('订单库', 'newapi', '在线', '5432', '采样连接数：0'))
        assert all(s not in result for s in ('secret', 'hidden', 'newapi-test'))
        assert '订单库' in web._try_platform_query('状态呢')
        assert '订单库' not in web._try_platform_query('unknown 这个库的状态')
        assert '订单库' not in web._try_platform_query('状态呢')


def test_inventory_filters(web):
    with web.app.test_request_context():
        g.security_principal = Principal(id=1)
        query = web._try_platform_query
        result = query('现在有哪些数据库')
        assert 'hidden' not in result and '已停用' in result and '已过期' in result
        assert '离线' in query('库存的状态怎么样')
        assert '多个数据源' in query('看看 shared 的基本信息')
        assert '已停用' in query('newapi-test在线吗')
        assert '订单库' in query('哪些库在线')
        assert '报表' not in query('哪些库在线')
        assert '库存' in query('哪些数据库连接不上')
        assert '订单库' not in query('哪些数据库连接不上')
        assert '在线' in query('newapi 运行如何')
        assert '库存' in query('列一下MySQL')
        assert '订单库' not in query('列一下MySQL')
        assert '订单库' in query('看看这个库', {'datasource_id': '1'})
        assert '订单库' not in query('看看这个库', {'datasource_id': '5'})
        for text in ('对订单库执行巡检', 'MySQL 怎么优化', '检查MySQL连接数', '诊断订单库', '/解读 数据库状态'):
            assert query(text) is None


@pytest.mark.parametrize('s,expected', [
    ('<think>内部</think>回答', '回答'), ('前文<THINK>内部</THINK>之后', '前文之后'),
    ('<think>未完成', ''), ('x < 3', 'x < 3'), ('<think>a</think><think>b</think>ok', 'ok')])
def test_visible_chunks(s, expected):
    for n in range(len(s)+1):
        parser = VisibleText()
        assert parser.feed(s[:n]) + parser.feed(s[n:], final=True) == expected


def test_stream_clear(web):
    with web.app.test_request_context(method='POST', json={'message': '/clear'}):
        g.security_principal = Principal(id=1)
        assert '订单库' in web._try_platform_query('newapi 在线吗')
        assert '已清空' in web.api_chat_stream().get_data(as_text=True)
        assert '请指定' in web._try_platform_query('状态呢')
