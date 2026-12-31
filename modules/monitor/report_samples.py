# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Read reporting fields from durable live-monitor samples without starting a collector."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import math
import sqlite3

from modules.core import paths


METRICS = {
    '查询/秒': ('rate_ob_qps', 'rate_queries', 'rate_mongodb_opcounters_query'),
    '批请求/秒': ('rate_mssql_batch_requests',),
    '用户调用/秒': ('rate_ora_user_calls',),
    '提交/秒': ('rate_ora_user_commits', 'rate_xact_commit'),
    '回滚/秒': ('rate_xact_rollback',),
    '当前连接数': ('total_connections', 'total_sessions', 'threads_connected',
                  'numbackends', 'user_sessions', 'mongodb_connections_current'),
    '活跃连接数': ('threads_running', 'sessions_running', 'active_sessions'),
    '探测延迟（ms）': ('latency_ms',),
    '宿主 CPU（%）': ('host_cpu',),
    '宿主内存（%）': ('host_mem',),
    '宿主交换空间（%）': ('host_swap_pct',),
    '宿主固定盘最高使用率（%）': ('host_disk_max_pct',),
    '宿主磁盘读（MiB/s）': ('host_disk_read_mb_s',),
    '宿主磁盘写（MiB/s）': ('host_disk_write_mb_s',),
}
LATENCY_SOURCE = {
    'tcp_probe': 'TCP 探测', 'tunnel_connect': 'SSH 隧道连接',
    'db_connect': '数据库连接', 'oceanbase_rpc': 'OceanBase RPC',
}
HOST_SOURCES = {'local', 'ebpf', 'psutil', 'shell', 'powershell', 'unavailable'}
ARCHIVE_INTERVAL_MINUTES = 15
ARCHIVE_DAYS = 93
_BUCKET_SECONDS = ARCHIVE_INTERVAL_MINUTES * 60

SKIPPED = {'cooldown': '冷却跳过', 'deferred': '额度不足跳过', 'unavailable': '采集未执行'}


def metrics_database():
    return paths.DATA_DIR / 'pro_metrics.db'


def _number(raw, keys):
    for key in keys:
        value = raw.get(key)
        if type(value) in (int, float) and math.isfinite(value):
            return value
    return None


def _row(observed, raw):
    metrics = {label: _number(raw, keys) for label, keys in METRICS.items()}
    commits = _number(raw, ('rate_xact_commit',))
    rollbacks = _number(raw, ('rate_xact_rollback',))
    metrics['事务/秒'] = (commits + rollbacks if commits is not None and rollbacks is not None
                         else _number(raw, ('rate_ob_tps', 'rate_mssql_transactions')))
    availability = raw.get('available')
    if raw.get('status') in SKIPPED:
        result = SKIPPED[raw['status']]
    elif availability is True:
        result = '探测成功'
    elif availability is False:
        result = '探测失败'
    else:
        result = '探测状态未知'
    return {
        '观测时间': observed.isoformat(), '探测结果': result,
        '延迟来源': LATENCY_SOURCE.get(raw.get('latency_source'), '未知') if metrics['探测延迟（ms）'] is not None else None,
        '宿主来源': raw.get('host_collector_source') if raw.get('host_collector_source') in HOST_SOURCES else None,
        **metrics,
    }


def init_report_archive(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS report_monitor_samples (
            instance_id TEXT NOT NULL,
            bucket INTEGER NOT NULL,
            observed_at TEXT NOT NULL,
            payload TEXT NOT NULL,
            PRIMARY KEY (instance_id, bucket)
        )
    """)


def archive_sample(db, instance_id, stamp, snapshot):
    try:
        observed = datetime.fromisoformat(stamp).astimezone(timezone.utc)
        row = _row(observed, snapshot)
    except (TypeError, ValueError, OverflowError):
        return
    bucket = int(observed.timestamp()) // _BUCKET_SECONDS
    db.execute("""
        INSERT INTO report_monitor_samples(instance_id, bucket, observed_at, payload)
        VALUES (?, ?, ?, ?)
        ON CONFLICT (instance_id, bucket) DO UPDATE
            SET observed_at=excluded.observed_at, payload=excluded.payload
            WHERE excluded.observed_at < report_monitor_samples.observed_at
    """, (instance_id, bucket, row['观测时间'], json.dumps(row, ensure_ascii=False)))
    db.execute("""
        DELETE FROM report_monitor_samples
        WHERE instance_id=? AND bucket < (
            SELECT max(bucket) - ? + 1 FROM report_monitor_samples WHERE instance_id=?
        )
    """, (instance_id, ARCHIVE_DAYS * 86400 // _BUCKET_SECONDS, instance_id))


def stored_samples(source_ids, start, cutoff):
    """Return one filtered sequence per authorized source and a readable store status."""
    target = metrics_database()
    if not target.is_file():
        return {}, '暂无监控采集库'
    if cutoff < start or not source_ids:
        return {}, ''
    by_source = {}
    # Legacy rows have a naive collector-local timestamp. ISO offset/UTC rows are
    # also readable. Scan an indexed date range, then apply the exact cutoff.
    first = (start.astimezone(timezone.utc) - timedelta(days=1)).date().isoformat()
    last = (cutoff.astimezone(timezone.utc) + timedelta(days=2)).date().isoformat()
    damaged = False
    with closing(sqlite3.connect(target.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='metrics_snapshot'").fetchone():
            return {}, '暂无监控采集记录'
        with db:
            db.execute('BEGIN')
            has_archive = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='report_monitor_samples'"
            ).fetchone()
            reporting_buckets = (int(start.timestamp()) // _BUCKET_SECONDS,
                                 int(cutoff.timestamp()) // _BUCKET_SECONDS)
            for source_id in source_ids:
                samples = []
                for stamp, encoded in db.execute(
                    'SELECT ts, payload FROM metrics_snapshot WHERE instance_id=? AND ts>=? AND ts<? ORDER BY ts',
                    (source_id, first, last),
                ):
                    try:
                        observed = datetime.fromisoformat(stamp).astimezone(timezone.utc)
                        if not start <= observed <= cutoff:
                            continue
                        payload = json.loads(encoded)
                        if not isinstance(payload, dict):
                            raise ValueError('采集记录须为对象')
                        samples.append(_row(observed, payload))
                    except (AttributeError, TypeError, ValueError, OverflowError):
                        damaged = True
                if has_archive:
                    raw_first = min((r['观测时间'] for r in samples), default=None)
                    for stamp, encoded in db.execute(
                        'SELECT observed_at, payload FROM report_monitor_samples '
                        'WHERE instance_id=? AND bucket BETWEEN ? AND ? ORDER BY bucket',
                        (source_id, *reporting_buckets),
                    ):
                        try:
                            observed = datetime.fromisoformat(stamp)
                            if not start <= observed <= cutoff or (raw_first and stamp >= raw_first):
                                continue
                            row = json.loads(encoded)
                            samples.append({**row, '采样间隔（分钟）': ARCHIVE_INTERVAL_MINUTES})
                        except (TypeError, ValueError):
                            damaged = True
                by_source[source_id] = sorted(samples, key=lambda row: row['观测时间'])
    return by_source, '部分监控记录无法读取' if damaged else ''
