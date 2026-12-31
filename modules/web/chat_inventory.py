# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Resolve inventory questions locally against authorized sources and cached samples."""

import re
import time
from datetime import datetime

from flask import g, session

_TARGET = re.compile(r'数据库|数据源|实例|库名|库有|库的|库都|库状态|库叫|库在|现有库|查看连接|看看连接|哪些库|什么库|几个库|多少库|所有库|全部库|的库|这个库|该库|库列表|连接配置|database|datasource|instance')
_LIST = re.compile(r'哪些|有什么|有啥|有些什么|有哪|多少|有几|几个|列出|列一下|列举|全部|所有|清单|列表|数量|都有|现有|已配置|list\b|show\b')
_DETAIL = re.compile(r'基本情况|信息|运行得|连不上|连接不上|能用吗|还在吗|详情|概况|状态|情况如何|状态如何|运行如何|怎么样|咋样|还好吗|正常|还活着|通不通|在线|离线|掉线|异常|可用|连得上|能连|挂了|运行情况|库名|名字|名称|叫什么|什么类型|端口|地址|连接数|启用|停用|status\b')
_LOOK = re.compile(r'看看|看下|看一下|查下|查查|查一下|查询|查看|显示|介绍|告诉我')
_OTHER = re.compile(r'巡检|诊断|工作流|根因|慢查询|优化|怎么查|怎么配置|^如何|如何(?:查|配|设|处理|解决|使用|修复)|为什么|教程|语法|命令|\bsql\b(?! server)|锁等待|备份|报告|连接池')
_STATES = {'ok': '在线（正常）', 'warn': '在线（告警）', 'crit': '在线（严重告警）',
           'down': '离线（采集失败）', 'unsupported': '在线（部分指标不支持）', 'pending': '等待采样'}


def _cell(value):
    return re.sub(r'[\r\n|\[\]<>]', ' ', str(value or '—'))[:120]


def _status(row, snap, now, ttl):
    if not row.get('enabled', True):
        return 'disabled', '已停用', '—'
    state = snap.get('status')
    ts = snap.get('ts')
    if not isinstance(ts, (int, float)) or not 0 < ts <= now + 5:
        return 'unknown', '等待采样' if state == 'pending' else '暂无监控数据', '—'
    stamp = datetime.fromtimestamp(ts).strftime('%m-%d %H:%M:%S')
    if now - ts > ttl:
        return 'unknown', '采样已过期，当前未知', stamp
    return state, _STATES.get(state, '未知'), stamp


def _mentions(text, rows):
    # ASCII boundaries distinguish e.g. billing from billing-test, even beside Chinese.
    matches = []
    for row in rows:
        for field in ('name', 'database', 'service_name'):
            alias = str(row.get(field) or '').strip().casefold()
            if not alias:
                continue
            pattern = r'(?<![a-z0-9_.-])' + re.escape(alias) + r'(?![a-z0-9_.-])'
            hit = re.search(pattern, text)
            if hit:
                matches.append((hit.start(), hit.end(), row))
    return [row for start, end, row in matches
            if not any(a <= start and b >= end and b-a > end-start for a, b, _ in matches)]


def answer(message, context, session_id, type_label, types):
    text = message.strip().casefold()
    if len(text) > 300 or _OTHER.search(text) or re.search(r'检查.*连接数', text):
        return None
    target = _TARGET.search(text) or types
    if re.search('在线|离线|异常|掉线|停用', text) and re.search('哪些|几个|多少', text):
        target = True
    listing = _LIST.search(text)
    detail = _DETAIL.search(text)
    bare = re.fullmatch(r'[a-z0-9_.-]{2,80}', text)
    if not (bare or detail or _LOOK.search(text) or (listing and (target or '库' in text or '连接' in text))):
        return None
    actor = getattr(g, 'security_principal', None)
    if not actor or actor.is_anonymous:
        return '请登录后查询数据源。' if target else None

    from modules.access import filter_visible
    from modules.pro import get_instance_manager
    from modules.monitor.screen_metrics import ONLINE_STATES, get_screen_collector

    rows = filter_visible(actor, get_instance_manager().get_all_instances(mask_password=True), 'instance')
    matches = _mentions(text, rows)
    if bare and not matches and not types and not target:
        return None
    explicit = {r['id'] for r in matches}
    last = session.get('chat_inventory', {})
    follow = re.search(r'这个库|该库|它的|那它|这个实例|当前库|这个数据源', text) or re.fullmatch(
        r'(那)?(状态|名称|库名|端口|连接数|基本信息|在线吗|正常吗)(呢|怎么样)?[？?。]?', text)
    # An explicit unknown name must not fall back to an unrelated previous selection.
    identifier = re.search(r'(?<![a-z0-9])[a-z][a-z0-9_.-]*', text)
    if not explicit and not target and not follow and not listing and not re.search(
            r'基本信息|基础信息|状态|在线|离线|正常吗|库名|端口|能连|怎么样|挂了', text):
        return None
    if not explicit and not types and identifier and identifier[0] not in (
            'list', 'show', 'database', 'databases', 'instance', 'instances', 'datasource', 'status'):
        if detail or target:
            session.pop('chat_inventory', None)
            return '没有匹配的可见数据源，请核对名称或输入“有哪些数据库”。'
        return None
    if explicit:
        rows = [r for r in rows if r['id'] in explicit]
    elif follow and not listing and not types:
        iid = context.get('datasource_id')
        if not iid and context.get('datasource_name'):
            rows = [r for r in rows if r.get('name') == context['datasource_name']]
            iid = rows[0]['id'] if len(rows) == 1 else None
        if not iid and last.get('session') == session_id and last.get('user') == actor.id:
            iid = last.get('id')
        rows = [r for r in rows if r['id'] == iid] if iid else []
        if not rows:
            return '请指定可见的数据源名或库名。输入“有哪些数据库”可查看清单。'
    elif not types and not listing and not follow and re.search(
            r'库(?:的)?(?:状态|在线|基本信息|怎么样)', text) and '数据库' not in text:
        session.pop('chat_inventory', None)
        return '没有匹配的可见数据源，请核对名称或输入“有哪些数据库”。'
    elif not (target or (listing and ('库' in text or '连接' in text))):
        return None
    elif types:
        rows = [r for r in rows if str(r.get('db_type', '')).lower() in types]

    session.pop('chat_inventory', None)
    if not rows:
        return f'当前没有可见的{type_label or ""}数据源，请核对名称和访问权限。'
    collector = get_screen_collector()
    samples = collector.get_snapshot()
    now, ttl = time.time(), max(60, 3 * collector.INTERVAL)
    wanted = None
    if listing and not explicit and not ('在线' in text and '离线' in text):
        if re.search('离线|掉线|挂了|连不上|连接不上', text):
            wanted = {'down'}
        elif '异常' in text:
            wanted = {'down', 'warn', 'crit'}
        elif '在线' in text:
            wanted = ONLINE_STATES
        elif '停用' in text:
            wanted = {'disabled'}
    lines = []
    selected = []
    for row in rows:
        snap = samples.get(row['id']) or {}
        state, status, stamp = _status(row, snap, now, ttl)
        if wanted and state not in wanted:
            continue
        database = row.get('database') or row.get('service_name') or snap.get('db_name')
        db_type = {'pg': 'PostgreSQL', 'mysql': 'MySQL', 'dm': '达梦', 'sqlserver': 'SQL Server'}.get(
            row.get('db_type'), row.get('db_type'))
        host = str(row.get('host') or '')
        address = f"{host}:{row.get('port') or '—'}" if re.fullmatch(r'[a-zA-Z0-9._:-]+', host) else '—'
        fields = [row.get('name'), database, db_type, address, status, stamp]
        selected.append((row, snap, state, status, stamp, database, db_type))
        lines.append('| ' + ' | '.join(map(_cell, fields)) + ' |')
    if not lines:
        return '没有符合该状态的可见实例。未采样或已过期的状态不计入在线、离线或告警。'
    if len(selected) == 1:
        row, snap, state, status, stamp, database, db_type = selected[0]
        session['chat_inventory'] = dict(session=session_id, user=actor.id, id=row['id'])
        summary = [f'**{_cell(row.get("name"))}** · {status}', f'库名或服务名：{_cell(database)}',
                   f'类型：{_cell(db_type)} · 端口：{_cell(row.get("port"))}', f'最近采样：{stamp}']
        if re.fullmatch(r'[a-zA-Z0-9._:-]+', str(row.get('host') or '')):
            summary.append('主机地址：' + _cell(row['host']))
        count = (snap.get('conn') or {}).get('total')
        if state in ONLINE_STATES and count is not None:
            summary.append(f'采样连接数：{_cell(str(count))}')
        if listing:
            summary.insert(0, '符合条件的数据源共 **1** 个。')
        return '\n\n'.join(summary)
    head = ('匹配多个数据源，请用完整数据源名指定目标。' if len(explicit) > 1
            else f'当前可见且符合条件的数据源共 **{len(lines)}** 个。')
    return '\n'.join([head, '', '| 数据源 | 库名或服务名 | 类型 | 地址 | 监控状态 | 最近采样 |',
                      '| --- | --- | --- | --- | --- | --- |', *lines])
