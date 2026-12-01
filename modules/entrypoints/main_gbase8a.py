# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""GBase 8a uses the existing inspection engine, metric catalog and report renderer."""


from contextlib import suppress
from decimal import Decimal

from modules.inspection.engine import BaseInspectionEngine
from modules.inspection import gbase_compat
from modules.db_types.compatibility import connect_gbase8a
from modules.core.data_security import redact
from modules.inspection.sql_safety import (
    gbase8a_catalog_scope_error, scope_gbase8a_catalog_query,
)


class GBase8aInspector(BaseInspectionEngine):
    _CAPACITY_QUERY_KEYS = (
        'W05_table_size_top', 'W06_schema_space', 'W10_object_health',
        'W11_schema_storage', 'W12_stats_stale',
    )

    def __init__(self,host,port,user,password,database=None,ssh_info=None,template_id=None,**kwargs):
        super().__init__(host,port,user,password,database,ssh_info,template_id)
        self.db_type='gbase8a'
        self._server_version=''

    def _customize_queries(self, sql_dict):
        # Finish ordinary checks before any opted-in catalog work.
        for key in self._CAPACITY_QUERY_KEYS:
            if key in sql_dict:
                sql_dict[key] = sql_dict.pop(key)
        super()._customize_queries(sql_dict)

    def _query_unavailable_reason(self, cursor, sql):
        return (gbase8a_catalog_scope_error(sql)
                or super()._query_unavailable_reason(cursor, sql))

    def collect_data(self,sql_templates=''):
        if self._template_id is None:
            ok,version=self.connect()
            if not ok:raise ValueError(version)
            self._template_id=self.get_template_id()
            if self._template_id is None:
                raise ValueError('巡检模板尚未初始化，请刷新巡检指标配置')
        return super().collect_data(sql_templates)

    def _execute_query_safe(self, cursor, sql, item_name=""):
        if item_name in self._CAPACITY_QUERY_KEYS:
            scoped = scope_gbase8a_catalog_query(sql, self.ssh_info.get('schema'))
            if scoped != sql:
                self.context.setdefault('_query_sql_used', {})[item_name] = scoped
            sql = scoped
        # Coordinator metadata commands can lose their VC session context.
        # Rebind the configured VC before node-scoped reads, including reused sessions.
        import re
        scoped = re.search(r'\bSHOW\s+(?:GCLUSTER\s+)?NODES\b|\bINFORMATION_SCHEMA\.(?:GNODES_|CLUSTER_MONIT_INFO)', sql, re.I)
        if scoped and self.database:
            vc = str(self.database).strip()
            if not re.fullmatch(r'[A-Za-z0-9_]+', vc):
                raise ValueError('GBase 8a 虚拟集群名格式无效')
            select_vc = getattr(cursor, 'select_virtual_cluster', None)
            if callable(select_vc):
                select_vc(vc)
            else:
                cursor.execute('USE VC ' + vc)
        result = super()._execute_query_safe(cursor, sql, item_name=item_name)
        if item_name == 'W05_table_size_top' and result.get('data') and not result.get('_truncated'):
            sizes = [float(value) for row in result['data'] for column, value in row.items()
                     if column.upper() == 'DATA_MB' and isinstance(value, (int, float, Decimal))]
            if sizes:
                self.context['gbase8a_max_table_mb'] = max(sizes)
        return result

    def connect(self):
        if self.conn is not None:
            return True,self._server_version
        try:
            self.conn=connect_gbase8a({**self.ssh_info,'host':self.host,'port':self.port,
                                      'user':self.user,'password':self.password,'database':self.database})
            self.cursor=self.conn.cursor()
            # 版本探测按候选链执行：不同 8a 版本对 VERSION_COMMENT 的支持不一致，
            # 组合查询一旦含不支持的系统变量会连带丢掉 VERSION()。
            self._server_version, parsed = gbase_compat.fetch_gbase8a_version(self.cursor)
            if not self._server_version or 'gbase' not in self._server_version.lower():
                raise ValueError('服务端未返回GBase 8a版本标识，请核对类型和端口')
            self._db_version_major = parsed.major or None
            self.context['gbase8a_version_detail'] = [{
                'VERSION': self._server_version,
                'FAMILY': parsed.family,
                'BUILD': parsed.build,
            }]
            return True,self._server_version
        except Exception as error:
            self.close()
            return False,str(redact(str(error).replace(self.password,'[REDACTED]') if self.password else str(error)))

    def close(self):
        cursor, self.cursor = self.cursor, None
        conn, self.conn = self.conn, None
        if cursor is not None:
            with suppress(Exception):
                cursor.close()
        if conn is not None:
            with suppress(Exception):
                conn.close()


def getData(ip, port, user, password, ssh_info=None, template_id=None, database=None,
            *, raise_on_error=False, **kwargs):
    inspector = GBase8aInspector(ip, port, user, password, database, ssh_info, template_id)
    ok, version = inspector.connect()
    if not ok:
        if raise_on_error:
            raise RuntimeError(version)
        return None

    class CompatWrapper:
        def __init__(self):
            self.inspector = inspector
            self.version = version

        @property
        def conn_db2(self):
            return inspector.conn

        def close(self):
            inspector.close()

        def checkdb(self, sqlfile=''):
            try:
                ok, message = inspector.collect_data()
                if not ok:
                    raise RuntimeError(message)
                return inspector.context
            except BaseException:
                self.close()
                raise

        def generate_report(self, output_file, inspector_name='Jack'):
            try:
                return inspector.generate_report(output_file, inspector_name)
            finally:
                self.close()

    return CompatWrapper()
