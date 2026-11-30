#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>
# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck

# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# Author: sec.hn.cn  (X.U zx) - https://github.com/zhongxinxuhk/DBCheck

from modules.config.version import __version__ as VER
from i18n import get_lang, t as _t
from modules.inspection.engine import BaseInspectionEngine
from modules.core import entry

"""
IvorySQL 数据库自动化健康巡检工具 {VER}
支持 IvorySQL v3.0 及以上版本 (基于 PostgreSQL)
依赖: psycopg2-binary, python-docx, docxtpl, openpyxl, psutil, paramiko>=2.8,<2.10
注意: IvorySQL 是 PostgreSQL 的兼容分支，使用 psycopg2 驱动
"""

import warnings
warnings.filterwarnings("ignore")

import sys

# IvorySQL 驱动 (使用 psycopg2，因为 IvorySQL 基于 PostgreSQL)
try:
    import psycopg2 as ivorysql_driver
    IVORYSQL_DRIVER = 'psycopg2'
except ImportError:
    print(_t("ivorysql_driver_missing"))
    print("  pip install psycopg2-binary")
    ivorysql_driver = None
    IVORYSQL_DRIVER = None
import datetime
import argparse
import subprocess
import logging
import logging.handlers
import socket
import re
import time
from pathlib import Path
import getpass
import docx
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Cm
from docxtpl import DocxTemplate
import modules.config as configparser
import importlib
import subprocess
import json
import hashlib
import base64
from datetime import datetime, timedelta
import platform
import openpyxl
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
import tempfile
import io
import psutil
import shutil
import paramiko


class IvorySQLInspector(BaseInspectionEngine):
    """
    IvorySQL 巡检引擎
    继承 BaseInspectionEngine，只需实现 connect() 和 get_template_id()
    """
    
    def __init__(self, host, port, user, password, database='ivorysql', ssh_info=None, template_id=None, driver_version=''):
        super().__init__(host, port, user, password, database, ssh_info, template_id)
        self.db_type = 'ivorysql'  # 设置数据库类型
        self._lang = get_lang()
        self.driver_version = driver_version or ''

    def connect(self):
        """
        连接 IvorySQL 数据库（统一 JDBC 连接层）。

        IvorySQL 兼容 PostgreSQL 协议，复用 PostgreSQL JDBC 驱动
        （org.postgresql.Driver / jdbc:postgresql://）。驱动 jar 优先
        「数据库驱动管理」登记版本（self.driver_version），否则回退
        drivers/postgresql/ 自动发现。与 6 个 JDBC 插件同一套
        modules.jdbc_connector.open_jdbc_connection。
        """
        try:
            import os as _os
            from modules.jdbc_connector import open_jdbc_connection
            from modules.core.paths import PROJECT_ROOT
            _conn, _meta = open_jdbc_connection(
                'ivorysql', self.host, int(self.port),
                user=self.user, password=self.password,
                database=self.database or 'ivorysql',
                driver_version=self.driver_version,
                fallback_dirs=[_os.path.join(str(PROJECT_ROOT), 'drivers', 'postgresql')],
            )
            if _conn is None:
                return False, (_meta or {}).get('error') or 'IvorySQL JDBC 连接失败'
            self.conn = _conn
            self.cursor = self.conn.cursor()

            # 获取版本信息
            self.cursor.execute("SELECT version()")
            version = self.cursor.fetchone()[0]
            self.context['version'] = [{'version': version}]

            print(_t("ivorysql_connect_success").format(host=self.host, port=self.port))
            return True, version

        except Exception as e:
            err_msg = str(e)
            print(_t("ivorysql_connect_fail").format(error=err_msg))
            return False, err_msg

# ── 保留原有 API 兼容性（供 web_ui.py 旧代码调用）────────────────────
def getData(ip, port, user, password, database='ivorysql', ssh_info=None, label=None, template_id=None, driver_version=''):
    inspector = IvorySQLInspector(ip, port, user, password, database, ssh_info, template_id, driver_version)
    ok, ver = inspector.connect_for_inspection()
    if not ok:
        return None
    class CompatWrapper:
        def __init__(self, inspector):
            self.inspector = inspector
            self.conn_db2 = inspector.conn
        def checkdb(self, sqlfile=''):
            self.inspector.collect_data()
            return self.inspector.context
        def generate_report(self, output_file, inspector_name="Jack"):
            return self.inspector.generate_report(output_file, inspector_name)
    return CompatWrapper(inspector)

# ============================================================
# CLI 入口
# ============================================================
def main_cli():
    """独立运行时的 argparse 入口"""
    entry.ensure_bootstrapped('ivorysql')
    parser = argparse.ArgumentParser(description=_t("ivorysql_cli_desc"))
    parser.add_argument('-H', '--host', required=True, help=_t("cli_host"))
    parser.add_argument('-P', '--port', type=int, default=5333, help=_t("ivorysql_cli_port"))
    parser.add_argument('-u', '--user', required=True, help=_t("cli_user"))
    parser.add_argument('-p', '--password', help=_t("cli_password"))
    parser.add_argument('-d', '--database', default='ivorysql', help=_t("cli_database"))
    parser.add_argument('-o', '--output', help=_t("cli_output"))
    parser.add_argument('--ssh-host', help=_t("cli_ssh_host"))
    parser.add_argument('--ssh-port', type=int, default=22, help=_t("cli_ssh_port"))
    parser.add_argument('--ssh-user', default='root', help=_t("cli_ssh_user"))
    parser.add_argument('--ssh-password', help=_t("cli_ssh_password"))
    args = parser.parse_args()

    password = args.password
    if not password:
        password = getpass.getpass(_t("cli_pwd_prompt"))

    ssh_info = None
    if args.ssh_host:
        ssh_info = {
            'ssh_host': args.ssh_host,
            'ssh_port': args.ssh_port,
            'ssh_user': args.ssh_user,
            'ssh_password': args.ssh_password
        }

    inspector = IvorySQLInspector(
        host=args.host,
        port=args.port,
        user=args.user,
        password=password,
        database=args.database,
        ssh_info=ssh_info
    )

    ok, version = inspector.connect_for_inspection()
    if not ok:
        print(_t("ivorysql_conn_fail_exit"))
        sys.exit(1)

    inspector.collect_data()
    output_file = args.output or "IvorySQL_Inspection_Report_{}.docx".format(datetime.now().strftime('%Y%m%d_%H%M%S'))
    inspector.generate_report(output_file)
    print(_t("ivorysql_report_generated").format(file=output_file))


def main(host=None, port=None, user=None, password=None, database=None, output=None, ssh_info=None):
    """IvorySQL 巡检 CLI 入口 - 支持交互模式和参数模式"""
    entry.ensure_bootstrapped('ivorysql')
    if host is None:
        # 交互模式（从 main.py 调用时）
        print(u"IvorySQL 数据库巡检")
        print(u"=" * 50)
        host = input(u"主机地址 [localhost]: ") or "localhost"
        port = int(input(u"端口 [5333]: ") or 5333)
        user = input(u"用户名: ")
        if not user:
            print(u"用户名不能为空")
            return
        if password is None:
            password = getpass.getpass(u"密码: ")
        database = input(u"数据库名 [ivorysql]: ") or "ivorysql"
        output = input(u"输出文件 [IvorySQL_Inspection_Report.docx]: ") or "IvorySQL_Inspection_Report.docx"

    inspector = IvorySQLInspector(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        ssh_info=ssh_info
    )

    ok, version = inspector.connect_for_inspection()
    if not ok:
        print(u"连接失败: {}".format(version))
        return

    inspector.collect_data()
    output_file = output or "IvorySQL_Inspection_Report_{}.docx".format(datetime.now().strftime('%Y%m%d_%H%M%S'))
    inspector.generate_report(output_file)
    print(u"报告已生成: {}".format(output_file))


if __name__ == '__main__':
    main_cli()
