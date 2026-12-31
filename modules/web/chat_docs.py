# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Explicit online reference lookup. Only fixed public pages leave the process."""

import re
import time


_PAGES = {
    'postgresql': 'https://www.postgresql.org/docs/current/errcodes-appendix.html',
    'mysql': 'https://docs.oracle.com/cd/E17952_01/mysql-8.0-en/server-system-variables.html',
    'redis': 'https://redis.io/docs/latest/commands/info/',
    'sqlite': 'https://www.sqlite.org/rescode.html',
}
HELP = ('联网查阅官方文档，关键词仅在本机匹配。可输入以下示例并替换关键词：\n\n'
        '- 联网 PostgreSQL 23505（错误码）\n'
        '- 联网 MySQL max_connections（8.0 参数）\n'
        '- 联网 Redis used_memory（INFO 指标）\n'
        '- 联网 SQLite SQLITE_BUSY（错误码）')


def _fetch(url):
    import requests
    from bs4 import BeautifulSoup

    deadline = time.monotonic() + 15
    with requests.Session() as session:
        session.trust_env = False
        with session.get(url, stream=True, timeout=(4, 7), allow_redirects=False) as response:
            if response.status_code != 200:
                raise OSError('unavailable')
            body = bytearray()
            for chunk in response.iter_content(32768):
                body.extend(chunk)
                if len(body) > 5_000_000 or time.monotonic() > deadline:
                    raise OSError('limit')
    return BeautifulSoup(bytes(body), 'html.parser')


def lookup(message):
    import requests

    fields = message.strip().split()
    if not fields or fields[0] not in ('联网', '/web'):
        return None
    if len(fields) != 3 or not re.fullmatch(r'[a-zA-Z0-9_]{2,80}', fields[2]):
        return HELP
    db = fields[1].lower()
    url = _PAGES.get(db)
    if not url:
        return HELP
    source = f'[查看官方文档]({url})'
    try:
        page = _fetch(url)
    except (OSError, requests.RequestException):
        return f'联网查询失败，请检查网络后重试，或直接{source}。'

    term = re.compile(r'\b' + re.escape(fields[2]) + r'\b', re.I)
    key = fields[2].lower()
    results = []
    if db == 'mysql':
        anchor = page.find(id='sysvar_' + key)
        if anchor:
            table = anchor.find_next('table')
            if table:
                results = [' '.join(table.get_text(' ', strip=True).split())[:320]]
                description = table.find_next('p')
                if description:
                    results.append(' '.join(description.get_text(' ', strip=True).split())[:320])
    elif db == 'sqlite':
        anchor = page.find('a', attrs={'name': key.removeprefix('sqlite_')})
        if anchor:
            # SQLite omits closing p tags. Stop before the next nested paragraph.
            paragraph = anchor.find_next('p')
            if paragraph:
                pieces = []
                for child in paragraph.children:
                    if child.name in ('h3', 'p'):
                        break
                    pieces.append(child.get_text() if child.name else str(child))
                results = [' '.join(''.join(pieces).split())[:400]]
    else:
        for node in page.select('tr' if db == 'postgresql' else 'li'):
            text = ' '.join(node.get_text(' ', strip=True).split())
            if term.search(text) and len(text) <= 1500:
                results.append(text[:300])
                if len(results) == 3:
                    break
    answer = '\n\n'.join(results) or '该页面未匹配到关键词，请核对拼写或版本。'
    return f'**{db} 官方文档 · {fields[2]}**\n\n{answer}\n\n{source}'
