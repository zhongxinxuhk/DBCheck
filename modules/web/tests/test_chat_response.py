# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import json
from unittest.mock import Mock

import pytest
from bs4 import BeautifulSoup

from modules.web import chat_docs
from modules.web.chat_response import ChatError, complete


@pytest.fixture
def gateway(monkeypatch):
    from unittest.mock import MagicMock
    post = MagicMock()
    monkeypatch.setattr('requests.post', post)
    response = post.return_value.__enter__.return_value
    response.status_code = 200
    response.headers = {'Content-Type': 'application/json'}
    return post, response


def test_stream(gateway):
    post, response = gateway
    response.headers = {}
    response.iter_lines.return_value = [
        b'data:{"choices":[{"delta":{"reasoning_content":"private"}}]}',
        b'data: {"choices":[{"delta":{"content":"a"}}]}',
        b'data:{"choices":[{"delta":{"content":[{"type":"text","text":"b"}]}}]}',
        b'data: [DONE]',
    ]
    chunks = []
    assert complete('url', '', {}, 10, chunks.append) == 'ab'
    assert chunks == ['a', 'b']
    assert post.call_args.kwargs['allow_redirects'] is False


@pytest.mark.parametrize('body', [
    {'choices': []}, {'choices': [{'message': {'content': None, 'reasoning_content': 'private'}}]},
    {'choices': [{'finish_reason': 'length'}]}, {'error': {'message': 'private'}},
    {'choices': [{'finish_reason': 'tool_calls'}]},
])
def test_no_false_success(gateway, body):
    _, response = gateway
    response.json.return_value = body
    with pytest.raises(ChatError) as error:
        complete('url', '', {}, 10)
    assert 'private' not in str(error.value)


@pytest.fixture
def web(monkeypatch):
    from modules.web import app
    monkeypatch.setattr(app, '_chat_sessions', {})
    monkeypatch.setattr(app, '_load_ai_config', lambda: {
        'backend': 'ollama', 'online_enabled': True, 'online_model': 'sample',
        'online_api_url': 'http://localhost/v1', 'max_tokens': 16384, 'rag': {'enabled': False}})
    return app


def stream(web, question='你好'):
    with web.app.test_request_context('/api/chat/stream', method='POST', json={'message': question}):
        return [json.loads(line[6:]) for line in web.api_chat_stream().response]


def test_probe_and_chat(web, gateway):
    post, response = gateway
    response.json.return_value = {'choices': [{'message': {'content': '实际回答'}}]}
    with web.app.test_request_context('/api/test_openai', method='POST', json={'api_key': 'mock'}):
        assert '实际回答' in web.api_test_openai().json['msg']
        response.json.return_value = {'choices': [{'message': {'content': ' '}}]}
        assert not web.api_test_openai().json['ok']
    post.reset_mock()
    response.json.return_value = {'choices': [{'text': '完整答案'}]}
    assert [e['content'] for e in stream(web) if e['type'] == 'chunk'] == ['完整答案']
    post.assert_called_once()
    assert post.call_args.kwargs['json']['max_tokens'] == 16384
    response.status_code = 429
    assert '429' in stream(web)[-2]['message']
    with web.app.test_request_context('/api/chat', method='POST', json={'message': '你好'}):
        assert web.api_chat().json['type'] == 'error'
    assert sum(map(len, web._chat_sessions.values())) == 2


@pytest.mark.parametrize('answer,kind', [('直接返回', 'chunk'), ('', 'error'), ('[Ollama 调用失败: x]', 'error')])
def test_no_callback(web, monkeypatch, answer, kind):
    monkeypatch.setattr(web, '_call_llm', Mock(return_value=answer))
    events = stream(web)
    assert [e['type'] for e in events[-2:]] == [kind, 'done']
    web._call_llm.assert_called_once()


def test_docs_and_guard(web, monkeypatch, gateway):
    fetch = Mock(return_value=BeautifulSoup('<tr><td>23505 unique_violation</td></tr>', 'html.parser'))
    monkeypatch.setattr(chat_docs, '_fetch', fetch)
    assert 'unique_violation' in stream(web, '联网 PostgreSQL 23505')[0]['message']
    fetch.assert_called_once_with(chat_docs._PAGES['postgresql'])
    fetch.reset_mock()
    assert chat_docs.lookup('联网 http://localhost private') == chat_docs.HELP
    for sql in ('DROP TABLE t', 'DELETE FROM t', 'UPDATE t SET a=1'):
        assert stream(web, '联网 ' + sql)[0]['blocked']
        with web.app.test_request_context('/api/chat', method='POST', json={'message': sql}):
            assert web.api_chat().json['blocked']
    fetch.assert_not_called()
    gateway[0].assert_not_called()


def test_empty_stream_falls_back_once(web, gateway):
    post, response = gateway
    response.json.side_effect = [{'choices': []}, {'choices': [{'message': {'content': '非流式答案'}}]}]
    assert stream(web)[-2] == {'type': 'chunk', 'content': '非流式答案'}
    assert [call.kwargs['json']['stream'] for call in post.call_args_list] == [True, False]


def test_no_replay_of_approved_request(web, gateway, monkeypatch):
    from modules.core import egress_consent
    post, response = gateway
    cfg = dict(web._load_ai_config(), online_api_url='https://example.invalid/v1')
    monkeypatch.setattr(web, '_load_ai_config', lambda: cfg)
    monkeypatch.setenv('DBPULSE_ALLOWED_EGRESS_HOSTS', '')
    ticket = stream(web)[0]
    assert ticket['type'] == 'approval_required'
    post.assert_not_called()
    assert egress_consent.decide('default', ticket['ticket_id'], True)['ok']
    response.json.return_value = {'choices': []}
    data = {'message': '你好', 'egress_ticket': ticket['ticket_id']}
    with web.app.test_request_context('/api/chat/stream', method='POST', json=data):
        assert '未返回回答' in web.api_chat_stream().get_data(as_text=True)
    post.assert_called_once()
