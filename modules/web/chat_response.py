# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Normalize visible chat answers across OpenAI-compatible gateways."""

import json


class VisibleText:
    """Suppress inline reasoning even when a gateway splits tags across chunks."""

    def __init__(self):
        self.pending = ''
        self.hidden = False
        self.saw_think = False

    def feed(self, chunk, final=False):
        text = self.pending + chunk
        self.pending = ''
        output = []
        while text:
            tag = '</think>' if self.hidden else '<think>'
            pos = text.lower().find(tag)
            if pos >= 0:
                if not self.hidden:
                    output.append(text[:pos])
                self.saw_think = True
                self.hidden = not self.hidden
                text = text[pos + len(tag):]
                continue
            if not final:
                for n in range(min(len(text), len(tag) - 1), 0, -1):
                    if tag.startswith(text[-n:].lower()):
                        self.pending = text[-n:]
                        text = text[:-n]
                        break
            if not self.hidden:
                output.append(text)
            break
        return ''.join(output)


class ChatError(ValueError):
    """A display-safe failure without the remote response body."""


class EmptyStream(ChatError):
    """No answer was emitted. A non-streaming gateway may still work."""


EMPTY = '模型未返回回答正文，请检查模型名、流式支持和输出上限后重试。'


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return ''.join(
            part['text'] for part in content
            if isinstance(part, dict) and part.get('type') in ('text', 'output_text')
            and isinstance(part.get('text'), str)
        )
    return ''


def _events(response):
    # Some gateways ignore stream=true and send a single (possibly pretty) JSON object.
    if 'application/json' in response.headers.get('Content-Type', '').lower():
        yield response.json()
        return
    for raw in response.iter_lines(chunk_size=512):
        line = raw.decode('utf-8-sig').strip()
        if not line or line.startswith((':', 'event:', 'id:', 'retry:')):
            continue
        if line.startswith('data:'):
            line = line[5:].strip()
        if line == '[DONE]':
            return
        if line:
            yield json.loads(line)


def complete(url, api_key, payload, timeout, callback=None):
    import requests

    headers = {'Authorization': f'Bearer {api_key}'} if api_key else {}
    parts = []
    reasoning = False
    visible = VisibleText()
    try:
        with requests.post(url, json=payload, headers=headers, stream=True,
                           timeout=timeout, allow_redirects=False) as response:
            if not 200 <= response.status_code < 300:
                raise ChatError(f'模型接口返回 HTTP {response.status_code}，请检查地址、授权和配额。')
            for event in _events(response):
                if not isinstance(event, dict) or event.get('error'):
                    raise ChatError('模型接口返回错误，请检查模型配置和服务状态。')
                choices = event.get('choices')
                if not choices:
                    continue
                choice = choices[0]
                msg = choice.get('delta') or choice.get('message') or {}
                reasoning |= bool(msg.get('reasoning_content') or msg.get('reasoning'))
                chunk = _text(msg.get('content')) or _text(choice.get('text')) or _text(msg.get('refusal'))
                chunk = visible.feed(chunk)
                if chunk:
                    parts.append(chunk)
                    if callback:
                        callback(chunk)
                finish = choice.get('finish_reason')
                if finish == 'length':
                    raise ChatError('回答已达到输出上限，请提高 max_tokens 或缩短问题后重试。')
                if finish in ('tool_calls', 'function_call', 'content_filter'):
                    raise ChatError('模型要求调用工具或触发内容过滤，未执行任何操作。请换一种问法。')
    except ChatError:
        raise
    except requests.Timeout as exc:
        raise ChatError('等待模型回答超时，请稍后重试。') from exc
    except requests.RequestException as exc:
        raise ChatError('模型连接失败或中断，请检查网络和服务状态。') from exc
    except (ValueError, TypeError, AttributeError, KeyError, IndexError) as exc:
        raise ChatError('模型响应格式异常，请检查接口是否兼容 Chat Completions。') from exc
    tail = visible.feed('', final=True)
    if tail:
        parts.append(tail)
        if callback:
            callback(tail)
    answer = ''.join(parts).strip()
    if not answer:
        if reasoning or visible.saw_think:
            raise ChatError('模型只返回了推理内容，未生成回答。请提高 max_tokens 或关闭推理模式后重试。')
        if payload.get('stream'):
            raise EmptyStream(EMPTY)
        raise ChatError(EMPTY)
    return answer


def request_answer(url, api_key, payload, timeout, callback=None, *, allow_fallback=True):
    """Retry only empty streams. Never replay partial output or single-use approvals."""
    try:
        return complete(url, api_key, payload, timeout, callback)
    except EmptyStream:
        if not allow_fallback:
            raise
    return complete(url, api_key, dict(payload, stream=False), timeout)
