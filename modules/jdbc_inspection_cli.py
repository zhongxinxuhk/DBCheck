#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>
# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck

"""JDBC 数据库巡检任务隔离子进程入口。

背景
----
HGDB / DB2 / SQL Server(JDBC) / oracle_jdbc 等插件依赖 JPype 在**当前进程内**
启动 JVM 并调用 ``DriverManager.getConnection``。Web 主进程跑在 gevent 协作式
服务器上，JVM 的原生线程会把 gevent hub 钉死，导致点击「开始巡检」后：

- 前端日志面板空白；
- 后端控制台无输出；
- 整个界面失去响应。

这与「测试连接卡死」是同根因，但发生在 ``run_inspection_task`` 的巡检执行路径。

本 CLI 把整个 ``run_inspection_task`` 放到**未被 gevent monkey-patch 的干净子进程**
里执行，主进程只负责 spawn、读取 stdout 中的事件行、转发给前端 WebSocket/SSE。

协议
----
- 子进程由 ``<python|dbcheck.exe> --jdbc-inspection-cli`` 启动；
- 入参以单个 JSON 对象经 stdin 传入（避免密码出现在进程列表）；
- 子进程内把 ``socketio.emit`` 劫持为 stdout 事件行输出；
- 事件行格式：``__DBCHECK_INSP_EVENT__{"event":"log","data":{...}}``；
- 结束行：``__DBCHECK_INSP_DONE__{"status":"done|error", ...}``。

入参 JSON 结构::

    {
      "task_id": "uuid",
      "db_type": "hgdb",
      "db_info": {
        "ip": "127.0.0.1",
        "port": 5866,
        "user": "highgo",
        "password": "***",
        "database": "highgo",
        ...
      },
      "inspector_name": "Jack",
      "template_id": null,
      "chapter_ids": null
    }
"""

# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# Author: sec.hn.cn  (X.U zx) - https://github.com/zhongxinxuhk/DBCheck


import json
import os
import sys
import traceback

RESULT_PREFIX = "__DBCHECK_INSP_EVENT__"
DONE_PREFIX = "__DBCHECK_INSP_DONE__"

# 本 CLI 需要隔离执行的 JVM 数据库类型
# 全部走 JDBC 的巡检类型：JDBC 插件 + 核心内置 dm/gbase/ivorysql（与 driver_registry.JDBC_PLUGIN_TO_CATALOG 对齐）
JVM_INSPECTION_DB_TYPES = ('hgdb', 'db2', 'sqlserver_jdbc', 'oracle_jdbc', 'dm', 'gbase', 'clickhouse', 'uxdb', 'ivorysql', 'halodb', 'pg', 'kingbase', 'yashandb', 'mysql', 'mariadb', 'tidb', 'oceanbase', 'vastbase')



def _ensure_project_root_on_path():
    """开发态直接执行本文件时确保项目根目录在 sys.path 上。"""
    if getattr(sys, 'frozen', False):
        return
    _root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    if _root not in sys.path:
        sys.path.insert(0, _root)


_ensure_project_root_on_path()

from modules.core.paths import PORTABLE_ROOT
if PORTABLE_ROOT is not None:
    JVM_INSPECTION_DB_TYPES += ('oracle','sqlserver')


def _tcp_preflight(host, port, timeout=8):
    """JDBC 之前先做一次纯 Python 的 TCP 连通性探测。

    与 ``jdbc_test_cli._tcp_preflight`` 逻辑一致：主机不可达/端口未开是最常见的
    失败场景，用 socket 先探一下可在几秒内给出准确原因，不必等 JVM 冷启动+
    JDBC 驱动自身超时（可能长达 20 秒以上）。
    """
    import socket

    if not host:
        return None
    try:
        port = int(port)
    except (TypeError, ValueError):
        return None
    try:
        sock = socket.create_connection((str(host), port), timeout=timeout)
        sock.close()
        return None
    except socket.timeout:
        return (f'无法连接 {host}:{port}（TCP 握手超时 {timeout} 秒）。'
                f'请检查主机地址、端口是否正确，以及防火墙/安全组是否放行。')
    except OSError as e:
        return (f'无法连接 {host}:{port}（{e.strerror or e}）。'
                f'请确认数据库服务已启动并在该端口监听。')


def _emit_line(event, data):
    """把 socketio 事件序列化成一行 stdout 输出。

    编码安全：ensure_ascii=True 保证输出纯 ASCII（中文变 \\uXXXX，读侧
    json.loads 自动还原），并用 buffer 直写绕开 TextIOWrapper——
    PyInstaller 冻结版子进程不尊重 PYTHONIOENCODING，文本写会按
    Windows ANSI(GBK) 落盘，主进程按 UTF-8 读即成乱码。
    """
    try:
        line = RESULT_PREFIX + json.dumps({'event': event, 'data': data}, ensure_ascii=True)
    except Exception:  # noqa: BLE001
        line = RESULT_PREFIX + json.dumps({'event': event, 'data': {}})
    _write_stdout(line + '\n')


def _write_stdout(text):
    """按 UTF-8 直写 stdout buffer，失败退回文本写。"""
    try:
        sys.stdout.buffer.write(text.encode('utf-8'))
        sys.stdout.buffer.flush()
    except Exception:  # noqa: BLE001
        try:
            sys.stdout.write(text)
            sys.stdout.flush()
        except Exception:
            pass


def main(argv=None):
    """子进程入口：stdin 读 JSON，执行巡检任务，stdout 输出事件流。"""
    _ensure_project_root_on_path()

    raw = ''
    try:
        raw = sys.stdin.read()
    except Exception:  # noqa: BLE001
        raw = ''

    try:
        payload = json.loads(raw) if raw.strip() else {}
    except Exception as e:  # noqa: BLE001
        _emit_line('error', {'msg': f'巡检子进程入参 JSON 解析失败: {e}'})
        _emit_line('done', {'msg': '巡检子进程入参 JSON 解析失败', 'task_id': None})
        return 2

    task_id = payload.get('task_id')
    db_type = (payload.get('db_type') or '').strip()
    db_info = payload.get('db_info') or {}

    if not task_id:
        _emit_line('error', {'msg': '巡检子进程缺少 task_id'})
        _emit_line('done', {'msg': '巡检子进程缺少 task_id', 'task_id': task_id})
        return 2

    from modules.db_types.dbtype_registry import get_db_meta
    supports_isolation = db_type in JVM_INSPECTION_DB_TYPES or (
        payload.get('isolate_process') is True and get_db_meta(db_type) is not None)
    if not supports_isolation:
        _emit_line('error', {'msg': f'巡检子进程暂不支持的数据库类型: {db_type}'})
        _emit_line('done', {'msg': f'不支持的数据库类型: {db_type}', 'task_id': task_id})
        return 2

    from modules.operations.policy import normalize_policy
    from modules.inspection import sql_safety
    limits = normalize_policy(payload.get('inspection_limits') or {})
    sql_safety.QUERY_TIMEOUT_SECONDS = limits['query_timeout']
    sql_safety.ROW_LIMIT = limits['row_limit']
    try:
        from modules.core import paths
        from modules.db_types.connection_profile import inspection_profile
        from modules.inspection.execution import execute_inspection

        paths.ensure_migrated()
        # Task attributes are separate from driver options.
        task_attributes = {key: db_info[key] for key in
                           ('inspector_name', 'desensitize', 'output_dir', 'zip') if key in db_info}
        db_info = {**inspection_profile(db_info, db_type), **task_attributes, '_db_type': db_type}
    except Exception as error:
        message = f'巡检子进程无法加载执行服务: {error}'
        _emit_line('error', {'msg': message})
        _write_stdout(DONE_PREFIX + json.dumps({
            'status': 'error', 'task_id': task_id, 'error_msg': message,
        }, ensure_ascii=True) + '\n')
        return 2

    task_metadata = payload.get('task_metadata') or {}
    task = {
        **{key: task_metadata.get(key) for key in ('datasource_id','owner_user_id','owner_tenant_id','result_only')},
        'id': task_id,
        'db_type': db_type,
        'db_info': db_info,
        'inspector': payload.get('inspector_name', 'Jack'),
        'template_id': payload.get('template_id'),
        'chapter_ids': payload.get('chapter_ids'),
        'status': 'running',
        'log': [],
    }

    from modules.inspection.sql_safety import DatabaseSessionDeferred, inspection_lease

    try:
        with inspection_lease(db_info, db_type):
            return _run_task(payload, task_id, db_type, db_info, task, execute_inspection)
    except DatabaseSessionDeferred as error:
        message = str(error)
        _emit_line('error', {'msg': message})
        _emit_line('done', {'msg': message, 'task_id': task_id})
        _write_stdout(DONE_PREFIX + json.dumps(
            {'status': 'error', 'task_id': task_id, 'error_msg': message},
            ensure_ascii=True) + '\n')
        return 0


def _run_task(payload, task_id, db_type, db_info, task, execute_inspection):
    # ── SSH 跳板：必须在 TCP 预检之前建立 ────────────────────────────────
    # 数据库只监听远端 127.0.0.1 时，用户按 Navicat 习惯填 127.0.0.1；
    # 若不先建隧道，预检直接判死（Connection refused），而预检失败只发
    # error/done 事件、不发 log 事件 —— 前端表现就是「巡检失败且没有日志」。
    _tunnel = None
    if db_info.get('ssh_tunnel'):
        try:
            from modules.ssh import prepare_db_endpoint

            endpoint, _tunnel = prepare_db_endpoint(
                db_info, log=lambda message: _emit_line('log', {'msg': message}))
            db_info.update(_conn_ip=endpoint['ip'], _conn_port=endpoint['port'],
                           _tunnel_ready=True)
        except Exception as e:  # noqa: BLE001
            _msg = (f'SSH 隧道建立失败（{db_info.get("ssh_host")}:'
                    f'{db_info.get("ssh_port", 22)}）：{e}')
            _emit_line('log', {'msg': '❌ ' + _msg})
            _emit_line('error', {'msg': _msg})
            _emit_line('done', {'msg': _msg, 'task_id': task_id})
            try:
                _write_stdout(DONE_PREFIX + json.dumps(
                    {'status': 'error', 'task_id': task_id, 'error_msg': _msg},
                    ensure_ascii=True) + '\n')
            except Exception:
                pass
            return 0
    elif db_info.get('ssh_host'):
        # 隧道开关关闭：SSH 仅用于系统指标采集，数据库按第 2 步地址直连。
        _emit_line('log', {'msg': f'ℹ️ 已关闭 SSH 隧道，数据库直连 '
                                   f'{db_info.get("ip")}:{db_info.get("port")}'})
        if str(db_info.get('ip') or '').strip().lower() in ('127.0.0.1', 'localhost', '::1'):
            _emit_line('log', {'msg': '⚠️ 数据库主机为回环地址，关闭隧道后将连接本机回环；'
                                       '堡垒机/内网映射场景请开启「通过 SSH 隧道连接数据库」。'})

    # TCP 预检：自定义 jdbc_url 可能指向多主机/故障转移，此时跳过预检
    _kw = db_info.get('jdbc_url')
    if not _kw and db_type in JVM_INSPECTION_DB_TYPES:
        _preflight_err = _tcp_preflight(db_info.get('_conn_ip') or db_info.get('ip'),
                                        db_info.get('_conn_port') or db_info.get('port'))
        if _preflight_err:
            if _tunnel is not None:
                _tunnel.close()
            # 同步发一条 log 事件：否则前端日志面板全空白，只剩一句「巡检失败」
            _emit_line('log', {'msg': '❌ ' + _preflight_err})
            _emit_line('error', {'msg': _preflight_err})
            _emit_line('done', {'msg': _preflight_err, 'task_id': task_id})
            try:
                _write_stdout(DONE_PREFIX + json.dumps(
                    {'status': 'error', 'task_id': task_id, 'error_msg': _preflight_err},
                    ensure_ascii=True) + '\n')
            except Exception:
                pass
            return 0

    def _task_snapshot(_t):
        """把子进程 task 中前端需要的关键字段提取出来，供主进程合并。

        主进程 /api/task_status 依赖 task['result'] / task['auto_analyze'] /
        task['report_file'] / task['report_name'] 展示健康评分与巡检结果。
        子进程内存独立，这些字段必须通过 stdout 结束行同步回去。
        """
        _report_path = _t.get('report_path') if _t else None
        if not _report_path:
            # 防御性兜底：run_inspection_task 主线写的是 report_file，
            # 二者同源（均为生成的 docx 绝对路径），避免 report_path 缺失时
            # 调度器误判为「Word 报告渲染失败」。
            _report_path = _t.get('report_file') if _t else None
        if not _report_path:
            _res = _t.get('result') if _t else None
            if isinstance(_res, dict):
                _report_path = _res.get('report_file')
        return {
            'status': _t.get('status', 'done') if _t else 'error',
            'task_id': task_id,
            'report_path': _report_path,
            'ai_advice': _t.get('ai_advice') if _t else None,
            'error_msg': _t.get('error_msg') if _t else None,
            'result': _t.get('result') if _t else None,
            'auto_analyze': _t.get('auto_analyze') if _t else None,
            'report_file': _t.get('report_file') if _t else None,
            'report_name': _t.get('report_name') if _t else None,
            'delivery_run_id': _t.get('delivery_run_id') if _t else None,
        }

    final_status = {'status': 'error', 'task_id': task_id}
    try:
        execute_inspection(task_id, task, db_info, payload.get('inspector_name', 'Jack'),
                           payload.get('template_id'), payload.get('chapter_ids'),
                           emit=_emit_line)
        final_status = _task_snapshot(task)
    except SystemExit:
        # run_inspection_task 内部某些分支可能直接 sys.exit，视为异常结束
        final_status = _task_snapshot(task)
        final_status['status'] = task.get('status', 'error')
        final_status['error_msg'] = task.get('error_msg') or '巡检子进程异常退出'
    except Exception as e:  # noqa: BLE001
        tb = traceback.format_exc()
        _emit_line('error', {'msg': f'巡检子进程执行异常: {e}\n{tb}'})
        final_status = {
            'status': 'error',
            'task_id': task_id,
            'error_msg': str(e),
        }

    # 输出最终结束行，主进程据此判定任务完成
    try:
        _write_stdout(DONE_PREFIX + json.dumps(final_status, ensure_ascii=True) + '\n')
    except Exception:
        pass
    # 关闭 SSH 隧道（进程即将退出，这里显式释放端口与连接）
    if _tunnel is not None:
        try:
            _tunnel.close()
        except Exception:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
