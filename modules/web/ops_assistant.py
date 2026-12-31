# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Read-only operations analysis. No database driver, task runner or model tools."""

from datetime import datetime, timedelta
import json
import math
import re

from modules.core.data_security import redact


class InputError(ValueError):
    """Safe, user-facing validation error."""


def sql_review(text, db, slow):
    from modules.sqlaudit.parser import analyze_statement, split_statements
    from modules.sqlaudit.rules import SEED_RULES, _rule_applies, score_hits

    sql, _, plan = text.partition('---计划---')
    statements = split_statements(sql)
    if not 1 <= len(statements) <= 30:
        raise InputError('请提供 1 至 30 条 SQL。执行计划请放在 ---计划--- 之后。')
    lines = ['静态分析 · 未连接数据库、未执行语句。结果需结合数据量与实际权限复核。']
    for n, statement in enumerate(statements, 1):
        parsed = analyze_statement(statement, db)
        hits = [r for r in SEED_RULES if _rule_applies(r, parsed, db)]
        score, grade = score_hits(hits)
        level = dict(low='低', mid='中', high='高', block='阻断')[grade]
        op = parsed['op_type']
        lines.append(f'第 {n} 条 · {op} · ' + (f'{level}风险（{score} 分）' if hits else '内置规则未命中，仍需人工复核'))
        lines.extend(r['name'] + '。' + r['suggestion'] for r in hits)
        if op in ('ALTER', 'CREATE', 'DROP', 'TRUNCATE'):
            lines.append('关注元数据锁、表重建空间和不可逆影响，先核对备份与回滚方案。')
        if op in ('UPDATE', 'DELETE', 'INSERT'):
            lines.append('复核影响行数、事务时长、日志增长和复制延迟，先在隔离环境验证。')
        if slow:
            columns = list(dict.fromkeys(re.findall(
                r'\b(?:where|and|on)\s+(?:\w+\.)?([a-z_]\w*)\s*(?:=|>|<|\bin\b)', statement, re.I)))
            if columns:
                lines.append('候选索引列 ' + '、'.join(columns[:6]) + '。按表核对现有索引、选择性与等值前缀，避免重复建索引。')
            else:
                lines.append('核对关联键、排序列及过滤条件，结合选择性判断是否需要索引。')
    if slow:
        matches = [
            (r'seq scan|table scan|table access full|type["\s:=]+all\b', '存在全表扫描迹象，核对扫描行数与返回行数。'),
            (r'filesort|\bsort\b|temporary|spill', '发现排序或临时空间操作，检查排序列顺序和磁盘溢出。'),
            (r'nested loop', '发现嵌套循环，检查外层行数和内层关联键索引。'),
            (r'index (only )?scan|index seek|index range scan', '发现索引访问，继续核对回表次数和实际过滤比例。'),
        ]
        lines += [msg for pat, msg in matches if re.search(pat, plan, re.I)] or [
            '未识别计划节点。请在 SQL 后添加 ---计划--- 和已有执行计划文本。']
    return '\n'.join(lines)


def locks(text):
    edges = {}
    for row in text.splitlines():
        pair = re.fullmatch(r'\s*(\d{1,15})\s*(?:->|→|,|\s)\s*(\d{1,15})\s*', row)
        if not pair or len(edges) >= 100:
            raise InputError('每行填写 等待会话->阻塞会话，最多 100 行。')
        waiter, blocker = pair.groups()
        if waiter in edges and edges[waiter] != blocker:
            raise InputError('一个等待者有多个阻塞者，请分支提交以免遗漏。')
        edges[waiter] = blocker
    lines = ['等待者 → 阻塞者（未终止会话）']
    covered = set()
    for start in sorted(edges, key=lambda k: k in edges.values()):
        if start in covered:
            continue
        path = [start]
        while path[-1] in edges:
            target = edges[path[-1]]
            covered.add(path[-1])
            if target in path:
                path.append(target)
                reason = '循环等待，核查死锁日志与加锁顺序'
                break
            path.append(target)
        else:
            reason = '末端阻塞者 ' + path[-1] + '，核查长事务、空闲事务与持锁对象'
        lines.append(' → '.join(path) + '。' + reason)
    return '\n'.join(lines)


def capacity(samples, text):
    series = {}
    for sample in samples:
        for item in json.loads(sample.get('tbs_json') or '[]'):
            if item.get('free_pct') is not None:
                series.setdefault(str(item.get('name') or '未命名表空间'), {})[sample['ts']] = 100 - float(item['free_pct'])
    for line in text.splitlines():
        try:
            name, date, used, total = line.split()
            total, used = float(total), float(used)
            if not (0 <= used <= total and 0 < total < math.inf):
                raise ValueError
            series.setdefault('手工 ' + name, {})[datetime.fromisoformat(date).timestamp()] = used / total * 100
        except (ValueError, OverflowError, OSError):
            raise InputError('每行输入 名称 日期 已用 总量，日期如 2026-12-01，单位一致。') from None
    lines = ['按首末样本的使用率线性外推，扩容或负载变化后需重新估算。']
    for name, points in sorted(series.items())[:40]:
        first, last = min(points), max(points)
        current = points[last]
        days = (last - first) / 86400
        rate = (current - points[first]) / days if days else None
        msg = f'{name} · {len(points)} 个样本 · 使用率 {current:.1f}%'
        if current >= 100:
            msg += ' · 已满'
        elif not days:
            msg += ' · 缺少第二个时间点'
        elif rate > 0:
            left = (100 - current) / rate
            msg += f' · 每日增加 {rate:.2f} 个百分点 · 从末次采样估计剩余 {left:.1f} 天'
            if left <= 30:
                msg += ' · 预警，尽快核对扩容窗口'
        else:
            msg += ' · 无净增长，无法推算耗尽时间'
        if current >= 90:
            msg += ' · 使用率预警'
        lines.append(msg)
    return '\n'.join(lines) if series else '没有表空间采样。可按示例补充磁盘或表空间历史。'


def parameter(text):
    from modules.web import chat_docs
    match = re.fullmatch(r'([a-zA-Z_]\w{0,70})\s*=\s*(-?\d{1,22})', text)
    if not match:
        raise InputError('请输入 MySQL 8.0 整数参数，例如 max_connections=300。')
    key, value = match[1].lower(), int(match[2])
    url = chat_docs._PAGES['mysql']
    page = chat_docs._fetch(url)
    anchor = page.find(id='sysvar_' + key)
    table = anchor.find_next('table') if anchor else None
    if not table or key not in table.get_text():
        return '官方文档未匹配该参数，请核对版本和名称。'
    limits = {}
    for row in table.select('tr'):
        cells = [c.get_text(strip=True) for c in row.select('th, td')]
        if len(cells) == 2 and cells[1].isdigit():
            limits[cells[0]] = int(cells[1])
    low, high = limits.get('Minimum Value'), limits.get('Maximum Value')
    if low is None or high is None:
        return '官方范围依赖平台或版本，请人工核对。\n' + url + '#sysvar_' + key
    result = '超出官方范围，需复核配置' if not low <= value <= high else '位于官方范围内，仍需结合负载验证'
    return (f'MySQL 8.0 · {key}={value} · {result}\n官方范围 {low} 至 {high}，默认值 '
            f'{limits.get("Default Value", "按版本核对")}。默认值不代表建议生产值。\n{url}#sysvar_{key}')


def risks(record):
    raw = record.get('auto_analyze')
    if isinstance(raw, str):
        raw = json.loads(raw or '[]')
    titles = {str(r.get('col1') or r.get('title') or r.get('name') or '')
              for r in raw or [] if isinstance(r, dict)} - {''}
    if not titles and (record.get('risk_count') != 0 or raw):
        return None
    return titles


def comparison(history):
    if len(history) < 2:
        return '需要同一数据源至少两次巡检记录。'
    new, old = history[:2]
    lines = [f"{old['inspect_time']} → {new['inspect_time']}",
             f"健康分 {old.get('health_score')} → {new.get('health_score')}，风险数 {old.get('risk_count')} → {new.get('risk_count')}"]
    a, b = risks(old), risks(new)
    if a is None or b is None:
        lines.append('风险明细不完整，仅比较汇总。')
    else:
        for label, items in [('新增', b-a), ('持续', a & b), ('本次未检出', a-b)]:
            lines.append(f'{label}（{len(items)}） ' + ('、'.join(sorted(items)[:20]) or '无'))
    return '\n'.join(lines)


def backups(rows, now):
    if not rows:
        return '没有备份记录，无法评估恢复能力。'
    good = [r for r in rows if r['status'] == 'success']
    bad = [r for r in rows if r['status'] == 'failed']
    lines = [f"最近 {len(rows)} 条备份 · 最新 {rows[0]['started_at']} {rows[0]['status']} · 失败 {len(bad)} 次"]
    if bad:
        lines.append('最近失败 ' + bad[0]['started_at'] + '，请核查备份任务日志。')
    if good:
        last = good[0]
        stamp = last.get('finished_at') or last['started_at']
        lines.append('最近成功 ' + stamp)
        if now - datetime.fromisoformat(stamp) > timedelta(days=1):
            lines.append('距上次成功已超过 24 小时，请对照恢复点目标复核。')
        if not last.get('checksum') or not last.get('file_size'):
            lines.append('缺少校验值或有效大小，需复核备份文件。')
    else:
        lines.append('样本内无成功备份，存在恢复风险。')
    return '\n'.join(lines + ['未执行恢复，需以隔离恢复演练验证可用性。'])


def report(mode, samples, history, text, period):
    lines = [period, f'监控 {len(samples)} 个样本 · 巡检 {len(history)} 次']
    clues = []
    if samples:
        lines.append('采样范围 ' + ' 至 '.join(datetime.fromtimestamp(s['ts']).isoformat(timespec='minutes')
                                              for s in (samples[0], samples[-1])))
    for key, label, threshold, hint in [
        ('conn_usage_pct', '连接使用率%', 90, '检查连接池及连接泄露'),
        ('conn_blocked', '阻塞会话', 1, '查看阻塞链和长事务'),
        ('lock_waits', '锁等待', 1, '结合锁快照核实争用'),
        ('repl_lag_s', '复制延迟秒', 30, '检查复制进度、网络与写入量'),
    ]:
        values = [r[key] for r in samples if r.get(key) is not None]
        if values:
            lines.append(f'{label}峰值 {max(values):g}')
            if max(values) >= threshold:
                clues.append(hint)
    if history:
        latest = history[0]
        lines.append(f"最近巡检 {latest['inspect_time']} · 健康分 {latest.get('health_score')} · 风险数 {latest.get('risk_count')}")
        titles = risks(latest)
        if titles:
            lines.append('风险项 ' + '、'.join(sorted(titles)[:15]))
        if len(history) >= 2 and mode in ('day', 'week'):
            lines.append(comparison(history))
    if mode == 'incident':
        events = [s for s in samples if (s.get('conn_blocked') or 0) > 0
                  or (s.get('lock_waits') or 0) > 0 or (s.get('conn_usage_pct') or 0) >= 90
                  or (s.get('repl_lag_s') or 0) >= 30]
        if events:
            lines.append('异常采样首末时间 ' + ' 至 '.join(
                datetime.fromtimestamp(s['ts']).isoformat(timespec='minutes')
                for s in (events[0], events[-1])) + f'，共 {len(events)} 个异常样本。')
        lines.append('业务影响和恢复时间需与调用端记录核对。')
    if text:
        before = len(clues)
        lines.append('日志特征（用户提供，时间需核对）')
        for pat, label, hint in [
            ('deadlock|死锁|ORA-00060', '死锁', '对比事务加锁顺序'),
            ('timeout|timed out|超时', '超时', '区分连接超时与语句超时'),
            ('too many connections|ORA-00020', '连接耗尽', '核对并发来源与连接池'),
            ('no space left|ORA-01653|磁盘已满', '空间不足', '核查磁盘和表空间剩余量'),
        ]:
            count = len(re.findall(pat, text, re.I))
            if count:
                lines.append(f'{label} {count} 处')
                clues.append(hint)
        if len(clues) == before:
            lines.append('未识别常见错误特征。')
    lines.append('排查建议（原因待验证）\n' + ('\n'.join(dict.fromkeys(clues)) or '证据不足，请补充故障时段日志及监控。'))
    return '\n'.join(lines)


def analyze(mode, iid, text, principal):
    if not isinstance(mode, str) or mode not in ('slow', 'change', 'locks', 'capacity', 'fault', 'params', 'compare',
                    'backup', 'day', 'week', 'incident'):
        raise InputError('未知分析类型。')
    if not isinstance(text, str) or len(text) > 16000 or not isinstance(iid, str):
        raise InputError('输入无效或超过 16000 字。')
    text = text.strip()
    if mode in ('slow', 'change', 'locks', 'params') and not text:
        raise InputError('请按示例填写分析材料。')
    if mode == 'locks':
        return locks(text)
    if mode == 'params':
        return parameter(text)

    db = 'mysql'
    if iid:
        from modules.access import filter_visible
        from modules.pro import get_instance_manager
        manager = get_instance_manager()
        visible = filter_visible(principal, manager.get_all_instances(mask_password=True), 'instance')
        source = next((s for s in visible if str(s['id']) == iid), None)
        if not source:
            raise PermissionError
        db = source['db_type'].lower()
    if mode in ('slow', 'change'):
        return sql_review(text, db, mode == 'slow')
    if not iid:
        if mode == 'capacity' and text:
            return capacity([], text)
        raise InputError('请先选择有权查看的数据源。')

    now = datetime.now()
    if mode == 'backup':
        from modules.pro.backup import get_backup_manager
        return backups(get_backup_manager().get_history(iid, 50), now)
    if mode == 'compare':
        return comparison(manager.get_inspection_history(iid, 2))

    from modules.monitor.history_store import get_history_store
    days = 7 if mode in ('week', 'capacity') else 1
    start = now - timedelta(days=days)
    samples = get_history_store().query(from_ts=start.timestamp(), to_ts=now.timestamp(),
                                        iid=iid, limit=65001)
    if len(samples) > 65000:
        raise InputError('监控样本超过分析上限，请使用监控历史分段核查。')
    if mode == 'capacity':
        return capacity(samples, text)
    history = [r for r in manager.get_inspection_history(iid, 1001)
               if start <= datetime.fromisoformat(r['inspect_time']) <= now]
    period = f'最近 {days} 天，截至 {now:%Y-%m-%d %H:%M}'
    if len(history) > 1000:
        period += '（巡检仅取最近 1000 次）'
    return report(mode, samples, history[:1000], text, period)


def register(app):
    from flask import g, jsonify, request

    @app.post('/api/chat/ops')
    def ops_review():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(ok=False, message='请求格式错误。'), 400
        try:
            answer = analyze(data.get('mode'), data.get('instance_id', ''),
                             data.get('text', ''), g.security_principal)
            return jsonify(ok=True, message=redact(answer, mask_identity=True))
        except PermissionError:
            return jsonify(ok=False, message='数据源不可见或已移除，请重新选择。'), 403
        except (ValueError, TypeError, KeyError):
            return jsonify(ok=False, message='历史记录格式异常，请核对采集数据。'), 422
        except InputError as exc:
            return jsonify(ok=False, message=redact(str(exc), mask_identity=True)), 400
        except Exception:
            return jsonify(ok=False, message='读取分析材料失败，请检查历史数据或官方文档网络后重试。'), 503
