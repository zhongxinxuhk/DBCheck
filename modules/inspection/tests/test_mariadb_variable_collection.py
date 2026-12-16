# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

from unittest.mock import Mock

from modules.inspection.analyzer import smart_analyze_mariadb_extras
from modules.inspection.sql_safety import assert_inspection_sql


def analyze(values, fail=False):
    connection = Mock()
    cursors = []

    def cursor():
        cur = Mock()
        cursors.append(cur)

        def execute(sql):
            assert_inspection_sql(sql)
            if fail:
                raise RuntimeError("fixture")
            if sql.startswith('SHOW VARIABLES'):
                cur.fetchall.return_value = list(values.items())
            elif sql.startswith('SHOW GLOBAL STATUS'):
                cur.fetchall.return_value = [('wsrep_ready', 'OFF'), ('wsrep_cluster_size', '1')]
            else:
                cur.fetchall.return_value = []
        cur.execute.side_effect = execute
        return cur

    connection.cursor.side_effect = cursor
    result = smart_analyze_mariadb_extras({}, connection)
    for cur in cursors:
        cur.close.assert_called_once()
        args = cur.execute.call_args.args
        assert len(args) == 1 and '%s' not in args[0]
    return str(result)


def test_jdbc_feature_flags_not_just_variable_presence():
    off = analyze(dict(thread_pool_size='8', thread_handling='one-thread-per-connection',
                       wsrep_on='OFF', query_cache_type='OFF', query_cache_size='1048576'))
    assert '已启用' not in off
    on = analyze(dict(thread_pool_size='8', thread_handling='pool-of-threads',
                      wsrep_on='ON', query_cache_type='ON', query_cache_size='1048576'))
    for marker in ('线程池已启用', 'wsrep_ready=OFF', 'wsrep_cluster_size=1', 'query_cache_type=ON'):
        assert marker in on


def test_failed_optional_queries_close_cursors():
    assert analyze({}, fail=True) == '[]'
