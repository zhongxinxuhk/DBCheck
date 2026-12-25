# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""巡检只读查询、资源边界与同端点执行互斥。"""


import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
from contextlib import ExitStack, closing, contextmanager, suppress
from urllib.parse import urlsplit

import psutil

from modules.core import paths
from modules.core.data_security import assert_readonly_sql
from modules.core.dbapi_compat import fetch_rows
from modules.driver_registry import db_family, normalize_db_type

QUERY_TIMEOUT_SECONDS = 15
ROW_LIMIT = 1000
CELL_LIMIT = 16384
LEASE_WAIT_SECONDS = 30
SESSION_BACKOFF_SECONDS = 60
COLLECTION_TIMEOUT_SECONDS = 120
_lease_state = threading.local()
_log = logging.getLogger(__name__)


class UnsafeInspectionSQL(ValueError):
    pass


def strip_sql_comments(sql):
    """Remove comments without changing quoted values or identifiers."""
    pattern = r'''(?:'(?:''|\\.|[^'\\])*'|"(?:""|[^"])*"|`(?:``|[^`])*`|\[(?:\]\]|[^\]])*\]|/\*.*?\*/|--[^\r\n]*)'''
    return re.sub(pattern, lambda match: ' ' if match[0].startswith(('/*', '--')) else match[0], sql, flags=re.S)


def _plain(sql):
    sql = strip_sql_comments(sql)
    text = re.sub(r"'(?:''|[^'])*'", "''", sql)
    text = (
        re.sub(r"/\*.*?\*/|--[^\n]*", " ", text, flags=re.S)
        .replace('"', "")
        .replace("`", "")
        .replace("[", "")
        .replace("]", "")
        .upper()
    )
    return re.sub(r"\s*\.\s*", ".", text)


def metadata_sources(sql):
    """遍历 FROM、JOIN 与逗号连接，记录源对象和 CTE 名称。"""
    text = _plain(sql)
    ctes = set(re.findall(r"(?:\bWITH|,)\s*([\w$]+)\s+AS\s*\(", text))
    sources = []
    depth = 0
    from_depths = set()
    expected = False
    previous = ""
    grammar_functions = set()
    for token in re.findall(r"[A-Z_][A-Z0-9_$#.]*|[(),]", text):
        if token == "(":
            depth += 1
            if previous in {"EXTRACT", "SUBSTRING", "TRIM", "POSITION", "OVERLAY"}:
                grammar_functions.add(depth)
            expected = False
        elif token == ")":
            grammar_functions.discard(depth)
            from_depths.discard(depth)
            depth -= 1
        elif token in {"FROM", "JOIN"} and depth not in grammar_functions:

            from_depths.add(depth)
            expected = True
        elif token in {
            "WHERE",
            "GROUP",
            "ORDER",
            "HAVING",
            "UNION",
            "EXCEPT",
            "INTERSECT",
            "LIMIT",
            "FETCH",
        }:
            from_depths.discard(depth)
            expected = False
        elif token == "," and depth in from_depths:
            expected = True
        elif expected and token != ",":
            sources.append(token)
            expected = False
        previous = token
    return sources, ctes


GBASE8A_CATALOG_SCOPE_REQUIRED = (
    "GBase 8a 表目录查询需限定一个业务库（TABLE_SCHEMA = '库名'），本次未采集"
)
_GBASE8A_CATALOGS = frozenset({'TABLES', 'STATISTICS', 'CLUSTER_TABLES', 'CLUSTER_TABLE_SEGMENTS'})
_GBASE8A_SYSTEM_CATALOGS = frozenset({'information_schema', 'gbase', 'gclusterdb', 'gctmpdb', 'performance_schema', 'mysql', 'sys'})
_GBASE8A_CATALOG_FROM = re.compile(
    r"\bFROM\s+`?information_schema`?\s*\.\s*`?(?:TABLES|STATISTICS|CLUSTER_TABLES|CLUSTER_TABLE_SEGMENTS)\b`?"
    r"(?:\s+(?:AS\s+)?(?P<alias>(?!(?:WHERE|GROUP|ORDER|LIMIT)\b)[A-Z_][A-Z0-9_]*))?"
    r"(?=\s*(?:WHERE\b|GROUP\b|ORDER\b|LIMIT\b|$))", re.I,
)
_GBASE8A_SCHEMA = r"[A-Za-z0-9_$]{1,64}"


def _gbase8a_catalog(sql):
    sources, _ = metadata_sources(sql)
    return [
        source for source in sources
        if source.removeprefix('INFORMATION_SCHEMA.') in _GBASE8A_CATALOGS
    ]


def _gbase8a_simple_catalog(sql):
    text = strip_sql_comments(sql).strip().rstrip(';')
    plain = _plain(text)
    if (len(re.findall(r'\bSELECT\b', plain)) != 1
            or re.search(r'\b(?:OR|XOR|UNION|INTERSECT|EXCEPT|JOIN|HAVING|WITH)\b|\|\|', plain)):
        return None, None
    match = _GBASE8A_CATALOG_FROM.search(text)
    if match is None or len(metadata_sources(text)[0]) != 1:
        return None, None
    return text, match


def gbase8a_catalog_scope_error(sql):
    if not _gbase8a_catalog(sql):
        return None
    text, source = _gbase8a_simple_catalog(sql)
    if source is not None:
        column = r'`?TABLE_SCHEMA`?'
        if source['alias']:
            column = '(?:' + re.escape(source['alias']) + r'\s*\.\s*)?' + column
        scope = re.match(
            r"\s*WHERE\s+" + column + r"\s*=\s*'(" + _GBASE8A_SCHEMA + r")'"
            r"(?=\s*(?:AND\b|GROUP\b|ORDER\b|LIMIT\b|$))",
            text[source.end():], re.I,
        )
        if scope and scope[1].lower() not in _GBASE8A_SYSTEM_CATALOGS:
            return None
    return GBASE8A_CATALOG_SCOPE_REQUIRED


def scope_gbase8a_catalog_query(sql, schema):
    """Apply an explicit instance schema to simple, unscoped catalog SQL."""
    if (not re.fullmatch(_GBASE8A_SCHEMA, schema or '')
            or schema.lower() in _GBASE8A_SYSTEM_CATALOGS
            or not gbase8a_catalog_scope_error(sql)):
        return sql
    text, source = _gbase8a_simple_catalog(sql)
    if source is None:
        return sql
    column = (source['alias'] + '.' if source['alias'] else '') + 'TABLE_SCHEMA'
    tail = text[source.end():].lstrip()
    if re.match(r'WHERE\b', tail, re.I):
        tail = 'AND ' + tail[5:].lstrip()
    return text[:source.end()] + f" WHERE {column} = '{schema}'" + (' ' + tail if tail else '')


def assert_inspection_sql(sql, *, metadata_only=True):
    assert_readonly_sql(sql)
    text = _plain(sql)
    expensive = {
        r"\bDM_DB_INDEX_PHYSICAL_STATS\b": "索引物理扫描需在维护窗口专项执行",
        r"\b(?:PGSTATINDEX|PGSTATTUPLE|PG_CHECKSUMS|PG_PREWARM)\b": "物理页面扫描或预热不属于常规巡检",
        r"\b(?:XP_READERRORLOG|SP_READERRORLOG)\b": "未限定时间范围的错误日志读取需专项执行",
        r"\bWITH\s+RECURSIVE\b|\bCROSS\s+JOIN\b|\bJOIN\b.*?\bON\s+1\s*=\s*1": "递归或笛卡尔连接存在放大负载风险",
        r"\bCONNECT\s+BY\b.*?\bLEVEL\b": "层级数据生成存在放大负载风险",
        r"\b(?:PARALLEL_ENABLE|DBMS_STATS|DBMS_WORKLOAD_REPOSITORY)\b": "统计收集或快照维护不属于只读巡检",
    }
    for pattern, reason in expensive.items():
        if re.search(pattern, text, re.S):
            raise UnsafeInspectionSQL(reason)
    for schema, function in re.findall(r"([A-Z_][\w$]*)\.([A-Z_][\w$]*)\s*\(", text):
        if schema not in {"SYS", "PG_CATALOG", "SYSIBM", "SYSPROC"} and not (
            schema == "DBO"
            and function in {"AGENT_DATETIME", "FN_AGENT_DATETIME"}
            and "MSDB.DBO." + function in text
        ):
            raise UnsafeInspectionSQL(
                "常规巡检不调用业务模式函数 " + schema + "." + function
            )
    if re.search(r"\b(?:UPDLOCK|HOLDLOCK|XLOCK|TABLOCKX|TABLOCK)\b|\bFOR\s+(?:SHARE|UPDATE)\b", text):
        raise UnsafeInspectionSQL("巡检不申请业务数据锁或持有表锁")
    if re.search(r"\bMAXDOP\s+(?!1\b)\d+", text):
        raise UnsafeInspectionSQL("巡检查询最大并行度限定为1")
    sources, ctes = metadata_sources(sql)
    for name in sources if metadata_only else []:
        allowed = (
            name in ctes
            or name
            in {
                "DUAL",
                "TABLE",
                "INFORMATION_SCHEMA",
                "NLS_DATABASE_PARAMETERS",
                "SESSION_ROLES",
                "GLOBAL_NAME",
                "DUALINSTANCE",
                "REGISTRY$HISTORY",
                "SYSTABLES", "SYSCOLUMNS", "SYSINDEXES", "SYSVIEWS", "SYSPROCEDURES",
                "SYSSESSIONS", "SYSLOCKS", "SYSDBSPACES", "SYSCHUNKS", "SYSPROFILE",
                "SYSUSERS", "SYSOBJECTS", "SYSDATABASES", "SYSPARTITIONS", "SYSFRAGMENTS",
                "SYSMASTER", "SYSCONFIG", "SYSINDICES", "SYSJOB.SYSJOBS",
                "GBASE.USER",
                "DISTRIBUTION.DBO.MSPUBLICATIONS",
            }
            or name.startswith(
                (
                    "V$",
                    "GV$",
                    "DBA_",
                    "ALL_",
                    "USER_",
                    "CDB_",
                    "PG_",
                    "SYS.",
                    "SYSIBM.",
                    "SYSIBMADM.",
                    "SYSCAT.",
                    "SYSPROC.",
                    "SYSMASTER.",
                    "INFORMATION_SCHEMA.",
                    "PERFORMANCE_SCHEMA.",
                    "MYSQL.",
                    "SYSTEM.",
                    "UX_CATALOG.",
                    "PG_CATALOG.",
                    "OCEANBASE.",
                    "MASTER.SYS.",
                    "TEMPDB.SYS.",
                    "MSDB.DBO.",
                )
            )
        )
        if not allowed:
            raise UnsafeInspectionSQL(
                "常规巡检仅允许系统元数据，已拦截非目录对象 " + name
            )
    if re.search(r"\b(?:MYSQL\.SLOW_LOG|MYSQL\.GENERAL_LOG)\b", text):
        raise UnsafeInspectionSQL("系统日志表可能很大，常规巡检使用汇总统计")
    return True


class InspectionCursor:
    def __init__(self, raw, connection):
        self.raw = raw
        self.connection = connection
        self.remaining = self.connection.row_limit + 1
        self.truncated = False
        self.deadline = time.monotonic() + self.connection.query_timeout
        self._closed = False

    def __getattr__(self, name):
        return getattr(self.raw, name)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _kill_mysql_query(self):
        """Best-effort server-side KILL QUERY for PyMySQL / GBase 8a timeouts."""
        if self.connection is None or self.connection.family != "mysql":
            return
        raw = self.connection.raw
        conn_obj = None
        for candidate in (raw, getattr(raw, "connection", None)):
            if candidate is None:
                continue
            if (
                callable(getattr(candidate, "thread_id", None))
                and isinstance(getattr(candidate, "host", None), str)
                and isinstance(getattr(candidate, "port", None), int)
                and isinstance(getattr(candidate, "user", None), str)
            ):
                conn_obj = candidate
                break
        if conn_obj is None:
            return
        try:
            tid = conn_obj.thread_id()
        except Exception:
            return
        if not isinstance(tid, int) or isinstance(tid, bool) or tid <= 0:
            return
        host = conn_obj.host
        port = conn_obj.port
        user = conn_obj.user
        ctrl = None
        try:
            import inspect
            import pymysql

            kwargs = dict(
                host=host,
                port=port,
                user=user,
                password=getattr(conn_obj, "password", "") or "",
                connect_timeout=2,
                read_timeout=2,
                write_timeout=2,
                autocommit=True,
            )
            ssl_ctx = getattr(conn_obj, "ssl", None)
            if ssl_ctx:
                kwargs["ssl"] = ssl_ctx
            elif "ssl_disabled" in inspect.signature(pymysql.Connection).parameters:
                kwargs["ssl_disabled"] = True
            ctrl = pymysql.connect(**kwargs)
            with ctrl.cursor() as cur:
                cur.execute(f"KILL QUERY {int(tid)}")
        except Exception:
            pass
        finally:
            if ctrl is not None:
                with suppress(Exception):
                    ctrl.close()

    def _cancel(self):
        for target in (
            self.raw,
            getattr(self.raw, "stmt", None),
            getattr(self.raw, "_prep", None),
            self.connection.raw,
        ):
            cancel = getattr(target, "cancel", None)
            if callable(cancel):
                try:
                    cancel()
                    return
                except Exception:
                    pass
        self._kill_mysql_query()
        try:
            self.connection.raw.close()
        except Exception:
            pass

    def execute(self, sql, *args, **kwargs):
        if self.connection.aborted:
            raise TimeoutError("本连接前一条巡检查询已超时，停止后续查询以避免持续施压")
        try:
            assert_inspection_sql(sql, metadata_only=self.connection.metadata_only)
            if self.connection.kind in {'gbase8a', 'gbase8a_mpp'}:
                reason = gbase8a_catalog_scope_error(sql)
                if reason:
                    raise UnsafeInspectionSQL(reason)
        except ValueError as error:
            self.connection.warn("巡检SQL已跳过：" + str(error))
            raise
        self.deadline = min(time.monotonic() + self.connection.query_timeout, self.connection.deadline)
        self._run_bounded(lambda: self.connection.configure(self.raw))
        statement = getattr(self.raw, "stmt", None)
        if statement is not None:
            statement.setQueryTimeout(self.connection.query_timeout)
            statement.setMaxRows(self.connection.row_limit + 1)
            try:
                statement.setMaxFieldSize(CELL_LIMIT)
            except Exception:
                pass
            try:
                statement.setFetchSize(100)
            except Exception:
                pass
        clean = strip_sql_comments(sql).strip().rstrip(";")
        if re.match(r"^(SELECT|WITH)\b", clean, re.I):
            if (self.connection.family == "oracle" and not self.connection.metadata_only
                    and isinstance(getattr(self.connection.raw, "jconn", None), _BoundedJDBC)
                    and not re.search(r"\b(?:FETCH|OFFSET|FOR\s+UPDATE)\b", clean, re.I)
                    and self.connection.raw.jconn.getMetaData().getDatabaseMajorVersion() >= 19):
                # Avoid ORA-00918 for duplicate projection names in an inline view.
                clean += f" FETCH FIRST {self.connection.row_limit + 1} ROWS ONLY"
            elif self.connection.family in {"oracle", "dm", "yashandb"}:
                clean = (
                    "SELECT * FROM ("
                    + clean
                    + ") DBPULSE_BOUNDED WHERE ROWNUM <= "
                    + str(self.connection.row_limit + 1)
                )
            elif self.connection.family in {"mysql", "postgresql", "clickhouse"}:
                # GBase 8a 不支持把无 FROM 的标量查询嵌入派生表，该类查询仅返回一行。
                scalar_gbase = (self.connection.kind == 'gbase8a'
                                and not re.search(r'\b(?:FROM|UNION)\b', clean, re.I))
                if not scalar_gbase:
                    clean = (
                        "SELECT * FROM ("
                        + clean
                        + ") AS DBPULSE_BOUNDED LIMIT "
                        + str(self.connection.row_limit + 1)
                    )
            elif self.connection.family == "db2":
                clean = (
                    "SELECT * FROM ("
                    + clean
                    + ") AS DBPULSE_BOUNDED FETCH FIRST "
                    + str(self.connection.row_limit + 1)
                    + " ROWS ONLY"
                )
        if self.connection.family == "oracle":
            clean = re.sub(
                r"\bSELECT\b", "SELECT /*+ NO_PARALLEL */", clean, count=1, flags=re.I
            )
        elif self.connection.family == "mysql" and self.connection.kind not in {"mariadb", "gbase8a", "gbase8a_mpp"}:
            clean = re.sub(
                r"\bSELECT\b",
                f"SELECT /*+ MAX_EXECUTION_TIME({self.connection.query_timeout*1000}) */",
                clean,
                count=1,
                flags=re.I,
            )
        if (
            self.connection.family == "sqlserver"
            and re.match(r"^(SELECT|WITH)\b", clean, re.I)
            and not re.search(r"\bOPTION\b|\bFOR\s+(XML|JSON)\b", clean, re.I)
        ):
            clean += " OPTION (MAXDOP 1)"
        if self.connection.family in {"gbase", "gbase8s"} and re.match(
            r"^SELECT\s+(?!FIRST\b|SKIP\b)", clean, re.I
        ):
            clean = re.sub(
                r"^SELECT\s+",
                "SELECT FIRST " + str(self.connection.row_limit + 1) + " ",
                clean,
                count=1,
                flags=re.I,
            )
        self.remaining = self.connection.row_limit + 1
        self.truncated = False
        try:
            result = self._run_bounded(lambda: self.raw.execute(clean, *args, **kwargs))
            return self if result is self.raw else result
        except Exception as error:
            self.connection.record_permission_failure(sql, error)
            try:
                if not self.connection.aborted:
                    self.connection.rollback()
            except Exception:
                pass
            raise

    def _run_bounded(self, operation):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            self.connection.aborted = True
            self._cancel()
            raise TimeoutError(f"巡检查询超过{self.connection.query_timeout}秒预算，已请求取消")
        expired = threading.Event()

        def expire():
            expired.set()
            self.connection.aborted = True
            self._cancel()

        timer = threading.Timer(remaining, expire)
        timer.daemon = True
        timer.start()
        try:
            result = operation()
            if expired.is_set():
                raise TimeoutError(f"巡检查询超过{self.connection.query_timeout}秒预算，已请求取消")
            return result
        except Exception as error:
            self.connection.warn(
                ("巡检查询超时：" if expired.is_set() else "巡检查询未完成：")
                + str(error)[:300]
            )
            raise
        finally:
            timer.cancel()

    def fetchmany(self, size=None):
        size = min(int(size or 100), self.remaining)
        if size <= 0:
            return []
        try:
            rows = self._run_bounded(lambda: fetch_rows(self.raw, size, strict=True))
        except Exception:
            try:
                if not self.connection.aborted:
                    self.connection.rollback()
            except Exception:
                pass
            raise
        returned_before = self.connection.row_limit + 1 - self.remaining
        self.remaining -= len(rows)
        bounded = []
        for row in rows:
            if not isinstance(row, (dict, tuple, list)):
                bounded.append(row)
                continue
            values = {}
            for index, value in (row.items() if isinstance(row, dict) else enumerate(row)):
                if isinstance(value, (str, bytes)) and len(value) > CELL_LIMIT:
                    value = value[:CELL_LIMIT]
                    self.truncated = True
                    self.connection.warn('查询字段已截断：单字段超过16384长度，须缩小范围复核')
                values[index] = value
            bounded.append(values if isinstance(row, dict) else tuple(values.values()))
        if self.remaining == 0:
            self.truncated = True
            self.connection.warn(f"查询结果已截断：超过{self.connection.row_limit}行，须缩小范围复核")
        return bounded[: max(0, self.connection.row_limit - returned_before)]

    def fetchall(self):
        return self.fetchmany(self.remaining)

    def fetchone(self):
        rows = self.fetchmany(1)
        return rows[0] if rows else None

    def select_virtual_cluster(self, name):
        """Select an explicitly named GBase VC without accepting arbitrary session SQL."""
        if self.connection.kind not in {'gbase8a', 'gbase8a_mpp'} or not re.fullmatch(r'[A-Za-z0-9_]+', name):
            raise ValueError('GBase 8a 虚拟集群名格式无效')
        if self.connection.aborted:
            raise TimeoutError('巡检连接已超时，停止后续查询')
        self.deadline = min(time.monotonic() + self.connection.query_timeout, self.connection.deadline)
        return self._run_bounded(lambda: self.raw.execute('USE VC ' + name))

    def close(self):
        """Close once and detach from the owning connection.

        Drivers differ in whether closing a connection closes its live cursors;
        doing it here keeps the inspection path deterministic and prevents a
        forgotten cursor from keeping a server-side result open.
        """
        if self._closed:
            return
        self._closed = True
        raw, self.raw = self.raw, None
        connection, self.connection = self.connection, None
        if connection is not None:
            connection._forget_cursor(self)
        if raw is not None:
            with suppress(Exception):
                raw.close()


def _oceanbase_text(result, column):
    """Read a bounded OceanBase text cell without confusing bytes with characters."""
    try:
        return result.getObject(column)
    except Exception as error:
        # Connector/J 2.4.x indexes decoded text with the wire byte count when
        # maxFieldSize is set. Re-read only this cell, never repeat the query.
        if type(error).__name__ != 'java.lang.StringIndexOutOfBoundsException':
            raise
        import codecs
        data = bytes(result.getBytes(column))
        # A byte limit can split the final UTF-8 sequence. Invalid interior
        # bytes and incomplete untruncated values must still raise.
        return codecs.utf_8_decode(data, 'strict', len(data) < CELL_LIMIT)[0]


class _BoundedJDBC:
    """Apply limits before JayDeBeApi executes a newly prepared statement."""
    def __init__(self, native, row_limit, query_timeout):
        self.native = native
        self.row_limit = row_limit
        self.query_timeout = query_timeout

    def __getattr__(self, name):
        return getattr(self.native, name)

    def prepareStatement(self, *args):
        statement = self.native.prepareStatement(*args)
        statement.setQueryTimeout(self.query_timeout)
        statement.setMaxRows(self.row_limit + 1)
        statement.setFetchSize(100)
        try:
            statement.setMaxFieldSize(CELL_LIMIT)
        except Exception:
            pass
        return statement


class InspectionConnection:
    def __init__(self, raw, kind, metadata_only=True, *, row_limit=None, total_timeout=None):
        self.raw = raw
        self.row_limit = ROW_LIMIT if row_limit is None else int(row_limit)
        self.query_timeout = QUERY_TIMEOUT_SECONDS
        self.deadline = time.monotonic() + (COLLECTION_TIMEOUT_SECONDS if total_timeout is None else total_timeout)
        if type(raw).__module__ == 'jaydebeapi':
            raw.jconn = _BoundedJDBC(raw.jconn, self.row_limit, self.query_timeout)
        self.metadata_only = metadata_only
        self.kind = normalize_db_type(kind).lower()
        self.family = db_family(kind)
        if self.kind == 'oceanbase' and type(raw).__module__ == 'jaydebeapi':
            # JayDeBeApi shares its default converter map across connections.
            # Override only unhandled JDBC CHAR/VARCHAR types on this connection.
            raw._converters = raw._converters.copy()
            for code in (1, 12, -1, -15, -9, -16):
                raw._converters.setdefault(code, _oceanbase_text)
        if self.family in {"tidb", "oceanbase", "gbase8a", "tdsqlc_mysql"}:
            self.family = "mysql"
        self.warnings = []
        self.permission_findings = {}
        self.configured = False
        self.aborted = False
        self._cursors = set()
        self._closed = False

    def __getattr__(self, name):
        return getattr(self.raw, name)

    def warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)
            print("[WARN] " + message)

    def record_permission_failure(self, sql, error):
        from modules.inspection.permission_advice import permission_advice

        advice = permission_advice(self.kind, sql, error)
        if advice and len(self.permission_findings) < 60:
            label = '、'.join(advice['objects'][:4]) or '数据库查询'
            self.permission_findings.setdefault(label, advice)

    def cursor(self, *args, **kwargs):
        if self._closed:
            raise RuntimeError('巡检连接已关闭，不能继续创建游标')
        cursor = InspectionCursor(self.raw.cursor(*args, **kwargs), self)
        self._cursors.add(cursor)
        return cursor

    def _forget_cursor(self, cursor):
        self._cursors.discard(cursor)

    def configure(self, cursor):
        if self.configured:
            return
        self.configured = True
        for attribute, value in (
            ("call_timeout", QUERY_TIMEOUT_SECONDS * 1000),
            ("timeout", QUERY_TIMEOUT_SECONDS),
        ):
            if hasattr(self.raw, attribute):
                try:
                    setattr(self.raw, attribute, value)
                except Exception:
                    self.warn("驱动未能配置查询超时，使用取消守护补充保护")
        commands = []
        if self.family == "oracle":
            commands = ["ALTER SESSION DISABLE PARALLEL QUERY"]
        elif self.family == "postgresql":
            commands = [
                f"SET statement_timeout = '{QUERY_TIMEOUT_SECONDS}s'",
                "SET lock_timeout = '1s'",
                "SET max_parallel_workers_per_gather = 0",
                "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY",
            ]
        elif self.family == "mysql" and self.kind not in {"gbase8a", "gbase8a_mpp"}:
            commands = [
                (
                    f"SET SESSION max_statement_time={QUERY_TIMEOUT_SECONDS}"
                    if self.kind == "mariadb"
                    else (
                        f"SET SESSION ob_query_timeout={QUERY_TIMEOUT_SECONDS*1000000}"
                        if self.kind == "oceanbase"
                        else f"SET SESSION max_execution_time={QUERY_TIMEOUT_SECONDS*1000}"
                    )
                ),
                "SET SESSION TRANSACTION READ ONLY",
            ]
        elif self.family == "sqlserver":
            commands = [
                "SET LOCK_TIMEOUT 1000",
                "SET DEADLOCK_PRIORITY LOW",
                "SET ROWCOUNT " + str(self.row_limit + 1),
            ]
        elif self.family == "clickhouse":
            commands = [f"SET max_execution_time={QUERY_TIMEOUT_SECONDS}", "SET max_threads=1"]
        for command in commands:
            try:
                cursor.execute(command)
                native = getattr(
                    self.raw, "jdbc_conn", getattr(self.raw, "jconn", None)
                )
                autocommit = getattr(self.raw, "autocommit", False) is True
                if native is not None and hasattr(native, "getAutoCommit"):
                    autocommit = bool(native.getAutoCommit())
                if not autocommit:
                    self.raw.commit()
            except Exception as error:
                try:
                    self.raw.rollback()
                except Exception:
                    pass
                # TiDB rejects this optional session hint. Keep the read-only
                # SQL guard and execution deadline, and report the limitation.
                if (self.kind == "tidb" and command == "SET SESSION TRANSACTION READ ONLY"
                        and error.args[:1] == (1235,) and "noop" in str(error).lower()):
                    logging.getLogger(__name__).warning(
                        "TiDB 1235 不支持会话 READ ONLY，仍执行只读 SQL 校验和查询超时限制")
                    continue
                self.warn("会话执行限制未完全启用，须核对该数据库版本或驱动的超时支持")

    def rollback(self):
        self.configured = False
        return self.raw.rollback()

    def close(self):
        """Release cursors before the connection, once."""
        if self._closed:
            return
        self._closed = True
        for cursor in list(self._cursors):
            cursor.close()
        raw, self.raw = self.raw, None
        if raw is not None:
            with suppress(Exception):
                raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def guarded_connection(connection, kind, **limits):
    return (
        connection
        if isinstance(connection, InspectionConnection)
        else InspectionConnection(connection, kind, **limits)
    )


def close_inspection_sessions(data, connection_attr=None):
    """Close the live session, which may have replaced the wrapper's initial handle."""
    if data is None:
        return
    inspector = getattr(data, 'inspector', data)
    # Some drivers create an initial cursor before the connection is wrapped
    # (GBase 8a version probing is one example). Close it explicitly; a raw
    # connection close is not guaranteed to release the result on every driver.
    for owner in (data, inspector):
        cursor = getattr(owner, 'cursor', None)
        if cursor is not None and callable(getattr(cursor, 'close', None)):
            try:
                cursor.close()
            except Exception:
                _log.warning('关闭巡检游标失败', exc_info=True)
    for owner in (data, inspector):
        for method in ('disconnect', 'close'):
            if callable(getattr(type(owner), method, None)):
                try:
                    getattr(owner, method)()
                except Exception:
                    _log.warning('关闭巡检会话失败', exc_info=True)
                return

    for owner, name in ((inspector, 'conn'), (inspector, 'client'),
                        (data, connection_attr or 'conn')):
        connection = getattr(owner, name, None)
        if connection is not None and callable(getattr(connection, 'close', None)):
            try:
                connection.close()
            except Exception:
                _log.warning('关闭巡检会话失败', exc_info=True)
            return


def connect_inspector(inspector):
    """Reuse the authenticated session across the adapter and collector."""
    if inspector.conn is not None:
        version = (getattr(inspector, '_inspection_login_version', None)
                   or getattr(inspector, '_server_version', None))
        if version is None:
            rows = inspector.context.get('version') or []
            if rows and isinstance(rows[0], dict):
                version = rows[0].get('VERSION') or rows[0].get('version')
        return True, version or ''
    try:
        ok, version = inspector.connect()
    except BaseException as error:
        close_inspection_sessions(inspector)
        inspector.conn = None
        record_current_session_limit(error)
        raise
    if ok:
        inspector._inspection_login_version = version
    else:
        close_inspection_sessions(inspector)
        inspector.conn = None
        record_current_session_limit(version)
    return ok, version


class DatabaseSessionDeferred(TimeoutError):
    """This operation must wait for admission or server capacity."""


class DatabaseSessionBusy(DatabaseSessionDeferred):
    """Another DBPulse operation currently owns this endpoint."""

    def __init__(self):
        super().__init__('该数据库已有巡检、监控或连接测试在执行，本次操作已跳过')


_SESSION_LIMIT = re.compile(
    r'\b(?:ORA-00018|ORA-00020|ORA-02391|SQL1040N)\b'
    r'|\bSQLSTATE[=: \[\\"\']*53300\b|\(17809\)|\bMsg 17809\b'
    r'|\((?:1040|1203),|too many (?:clients|connections|sessions)'
    r'|remaining connection slots are reserved'
    r'|max number of clients reached'
    r'|(?:exceed(?:ed|s)?|reached) (?:the )?(?:maximum|limit) (?:number )?of (?:connections|sessions)'
    r'|(?:max_user_connections|simultaneous connections).*(?:exceed|limit|current value)'
    r'|(?:超过|超出|达到).{0,12}(?:最大会话数|最大连接数)',
    re.IGNORECASE,
)


def is_session_limit_error(error):
    if not error or isinstance(error, DatabaseSessionDeferred):
        return False
    if not isinstance(error, str):
        if any(getattr(error, field, None) == '53300' for field in ('pgcode', 'sqlstate')):
            return True
        if getattr(error, 'args', ())[:1] in ((1040,), (1203,), (17809,)):
            return True
    message = str(error)
    # A local deferral must not renew its own backoff on every polling round.
    return '已暂停' not in message and bool(_SESSION_LIMIT.search(message))


def inspection_endpoint(info, kind=None):
    """Identify the configured server independently of account, database and driver."""
    host = str(info.get('host') or info.get('ip') or '').strip()
    port = int(info.get('port') or 0)
    jdbc = str(info.get('jdbc_url') or '').strip()
    if jdbc:
        # Oracle Thin uses @; most other JDBC drivers, including SQL Server, use //.
        address = re.search(r'(?://|@)([^/;?]+)', jdbc)
        if address:
            try:
                endpoint = urlsplit('//' + address[1].split(',', 1)[0])
                if endpoint.hostname:
                    host, port = endpoint.hostname, endpoint.port or port
            except ValueError:
                # Some driver-specific descriptors (TNS, named instances) are opaque.
                pass
    if (kind or info.get('db_type')) == 'redis-cluster' and info.get('seed_nodes'):
        seed = str(info['seed_nodes']).split(',', 1)[0].strip()
        try:
            endpoint = urlsplit('//' + seed)
            if endpoint.hostname:
                host, port = endpoint.hostname, endpoint.port or port
        except ValueError:
            pass
    host = host.strip('[]').rstrip('.').lower()
    if host in {'localhost', '::1', '127.0.0.1'}:
        ssh_host = str(info.get('ssh_host') or '').strip().rstrip('.').lower()
        host = ssh_host if info.get('ssh_tunnel') and ssh_host else '127.0.0.1'
    return hashlib.sha256(json.dumps([host, port]).encode()).hexdigest()


def _lease_db():
    return paths.DATA_DIR / 'inspection_leases.db'


def record_session_limit(info, kind, error):
    """Share a confirmed server-side connection refusal with other operations."""
    _record_session_limit(inspection_endpoint(info, kind), error)


def record_current_session_limit(error):
    """Record the failure against the current operation's original endpoint."""
    held = getattr(_lease_state, 'held', ())
    if held:
        _record_session_limit(held[-1], error)


def _record_session_limit(key, error):
    if not is_session_limit_error(error):
        return
    try:
        with closing(sqlite3.connect(_lease_db(), timeout=2)) as db, db:
            db.execute(
                'INSERT OR REPLACE INTO session_backoff VALUES (?, ?)',
                (key, time.time() + SESSION_BACKOFF_SECONDS),
            )
    except sqlite3.Error:
        _log.warning('无法记录数据库连接退避状态', exc_info=True)


@contextmanager
def inspection_lease(info, kind, *, wait=None):
    """Hold admission until connections and workers owned by this operation are closed."""
    key = inspection_endpoint(info, kind)
    held = getattr(_lease_state, 'held', ())
    if key in held:
        yield
        return
    wait = LEASE_WAIT_SECONDS if wait is None else wait
    with ExitStack() as stack:
        try:
            stack.enter_context(_acquire_inspection_lease(key, wait))
        except sqlite3.Error as error:
            raise DatabaseSessionDeferred('无法确认数据库连接配额，本次操作已跳过') from error
        _lease_state.held = (*held, key)
        try:
            yield
        except Exception as error:
            record_session_limit(info, kind, error)
            raise
        finally:
            _lease_state.held = held


@contextmanager
def _acquire_inspection_lease(key, wait):
    """Use the existing cross-process lease registry for all database operations."""
    token = uuid.uuid4().hex
    deadline = time.monotonic() + wait
    database = _lease_db()
    try:
        database.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise DatabaseSessionDeferred('无法确认数据库连接配额，本次操作已跳过') from error
    pid = os.getpid()
    started = psutil.Process(pid).create_time()
    while True:
        with closing(sqlite3.connect(database, timeout=2)) as db, db:
            db.execute(
                'CREATE TABLE IF NOT EXISTS inspection_leases(endpoint TEXT PRIMARY KEY,pid INTEGER,started REAL,token TEXT)'
            )
            db.execute(
                'CREATE TABLE IF NOT EXISTS session_backoff(endpoint TEXT PRIMARY KEY,expires REAL)'
            )
            db.execute('BEGIN IMMEDIATE')
            backoff = db.execute(
                'SELECT expires FROM session_backoff WHERE endpoint=?', (key,)
            ).fetchone()
            if backoff and backoff[0] > time.time():
                raise DatabaseSessionDeferred('数据库会话已达上限，已暂停建立新连接，请稍后重试')

            current = db.execute(
                'SELECT pid,started FROM inspection_leases WHERE endpoint=?', (key,)
            ).fetchone()
            alive = False
            if current:
                try:
                    alive = abs(psutil.Process(current[0]).create_time() - current[1]) < 0.01
                except psutil.AccessDenied:
                    alive = True
                except (psutil.NoSuchProcess, ValueError):
                    pass
            if not alive:
                db.execute('DELETE FROM session_backoff WHERE expires <= ?', (time.time(),))
                db.execute('INSERT OR REPLACE INTO inspection_leases VALUES(?,?,?,?)',
                           (key, pid, started, token))
                break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise DatabaseSessionBusy()
        time.sleep(min(0.5, remaining))

    try:
        yield
    finally:
        try:
            with closing(sqlite3.connect(database, timeout=2)) as db, db:
                db.execute('DELETE FROM inspection_leases WHERE endpoint=? AND token=?', (key, token))
        except sqlite3.Error:
            _log.error('数据库操作配额释放失败，已保留占用状态', exc_info=True)
