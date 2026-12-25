# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Exercise a packaged release against temporary installation data."""


import importlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

REQUIRED_MODULES = (
    "flask",
    "flask_socketio",
    "gevent",
    "docx",
    "docxtpl",
    "docxcompose",
    "docxcompose.composer",
    "babel.numbers",
    "babel.dates",
    "openpyxl",
    "yaml",
    "numpy",
    "pandas",
    "psutil",
    "cryptography",
    "bcrypt",
    "jwt",
    "paramiko",
    "requests",
    "croniter",
    "tzdata",
    "bs4",
    "reportlab",
    "pypdf",
    "apscheduler",
    "pymysql",
    "psycopg2",
    "oracledb",
    "pymongo",
    "redis",
    "jpype",
    "jaydebeapi",
    "pytds",
    "modules.operations.routes",
    "modules.clusters.routes",
    "modules.inspection.sql_safety",
    "modules.intelligence.task_runner",
)

if sys.platform == "win32":
    # Windows 的 dmpython wheel 自带客户端 DLL 与可 import 的 dmssl 包。
    # 缺了不会报错，只会静默退回 JDBC，因此必须纳入打包自检。
    REQUIRED_MODULES += ("dmPython", "dmssl")
elif sys.platform.startswith("linux"):
    # Linux 的 dmssl 是纯 .so 目录，不可 import；只校验扩展模块本身。
    REQUIRED_MODULES += ("dmPython",)
REQUIRED_ASSETS = (
    "web_templates/monitor_screen.html",
    "assets/web/static/js/three.min.js",
    "assets/web/static/js/three.LICENSE.txt",
    "web_templates/operations_inventory.html",
    "web_templates/service_management.html",
    "web_templates/clusters.html",
    "assets/web/static/js/workspace_usability.js",
    "assets/web/static/js/operations_tools.js",
    "assets/web/static/js/structured_forms.js",
    "assets/web/static/js/inspection_config.js",
    "assets/web/static/css/workspace_usability.css",
    "db/user_management_schema.sql",
    "LICENSE",
    "NOTICE",
)


def _render_report_smoke_docx(output_path):
    """Render a real MySQL inspection report with Chinese text, a table and logo.

    This deliberately goes through the same fallback renderer used when a
    database has no usable Word template. It catches missing packaged assets
    (``docx/templates/default.docx``, the logo, lxml) that a plain ``Document()``
    import check cannot detect.
    """
    from docx import Document
    from modules.entrypoints.main_mysql import MySQLInspector

    output = Path(output_path)
    inspector = MySQLInspector(
        "127.0.0.1", 3306, "package-check", "package-check", "mysql"
    )
    inspector._lang = "zh"
    inspector.context = {
        "report_time": "2026-01-01 00:00:00",
        "health_status": "良好",
        "_chapters": [
            {
                "chapter_number": 1,
                "chapter_title_zh": "基础信息",
                "queries": [
                    {
                        "key": "mysql_version",
                        "query_name_zh": "版本信息",
                        "query_description_zh": "数据库版本与字符集",
                        "query_sql": (
                            "SELECT VERSION() AS version, "
                            "@@character_set_server AS character_set"
                        ),
                        "enabled": True,
                    }
                ],
            }
        ],
        "mysql_version": [
            {"version": "5.7.26-log", "character_set": "utf8mb4"}
        ],
        "_query_status": {"mysql_version": {"status": "collected"}},
    }
    result = inspector._fallback_render(str(output))
    if result != "fallback" or not output.is_file() or output.stat().st_size < 1024:
        raise RuntimeError(
            "Packaged inspection report rendering failed: "
            + (inspector.last_report_error or "no output file")
        )

    document = Document(str(output))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    if "数据库健康巡检报告" not in text:
        raise RuntimeError("Packaged report is missing the Chinese cover title")
    if "数据库版本与字符集" not in text:
        raise RuntimeError("Packaged report is missing sidebar/query content")
    if len(document.tables) < 2:
        raise RuntimeError("Packaged report is missing its cover or data table")
    if len(document.inline_shapes) < 1:
        raise RuntimeError("Packaged report is missing the logo image")
    return {
        "bytes": output.stat().st_size,
        "tables": len(document.tables),
        "images": len(document.inline_shapes),
    }


def _render_report_smoke_pdf(docx_path, pdf_path):
    """Convert the smoke-test DOCX to PDF with the packaged pure-Python path."""
    from modules.web.pdf_export import convert_docx_to_pdf

    pdf = Path(pdf_path)
    ok, detail = convert_docx_to_pdf(str(docx_path), str(pdf))
    if not ok or not pdf.is_file() or pdf.stat().st_size < 1024:
        raise RuntimeError("Packaged report PDF conversion failed: " + str(detail))
    from pypdf import PdfReader

    pages = len(PdfReader(str(pdf)).pages)
    if pages < 1:
        raise RuntimeError("Packaged report PDF has no pages")
    return {"bytes": pdf.stat().st_size, "pages": pages}


def _package_report_smoke(root):
    """Exercise the packaged DOCX renderer and its DOCX-to-PDF export."""
    docx = root / "package-report-smoke.docx"
    pdf = root / "package-report-smoke.pdf"
    docx_details = _render_report_smoke_docx(docx)
    pdf_details = _render_report_smoke_pdf(docx, pdf)
    return {**docx_details, "pdf": pdf_details}


def main():
    os.environ["DBCheck_NO_GEVENT_PATCH"] = "1"
    os.environ["DBPULSE_INSPECTION_WORKER"] = "1"
    from modules.core import paths

    resource = paths.PROJECT_ROOT
    for asset in REQUIRED_ASSETS:
        if not (resource / asset).is_file():
            raise RuntimeError("Missing release asset: " + asset)
    with tempfile.TemporaryDirectory(
        prefix="dbpulse-package-check-", ignore_cleanup_errors=True
    ) as directory:
        root = Path(directory)
        # An isolated resource root also isolates legacy relative-path migrations.
        for relative in (
            "web_templates",
            "assets",
            "templates",
            "db",
            "i18n",
            "plugins",
            "modules/config",
            "modules/user_management",
        ):
            source = resource / relative
            if source.is_dir():
                shutil.copytree(
                    source,
                    root / relative,
                    ignore=shutil.ignore_patterns(
                        "__pycache__", "*.pyc", "*.db", "*.log"
                    ),
                )
        for name, value in list(vars(paths).items()):
            if isinstance(value, Path) and value.is_relative_to(resource):
                setattr(paths, name, root / value.relative_to(resource))
        os.chdir(root)
        paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
        for name in REQUIRED_MODULES:
            importlib.import_module(name)
        from modules.core.bootstrap_security import initial_admin_password

        if initial_admin_password() != "admin123":
            raise RuntimeError("Unexpected initial administrator password")
        from modules.web.app import app

        client = app.test_client()
        response = client.post(
            "/api/um/auth/login", json={"username": "admin", "password": "admin123"}
        )
        if response.status_code != 200 or response.get_json().get("code") != 0:
            raise RuntimeError("Fresh-install default admin login failed")
        response = client.get("/")
        if (
            response.status_code != 200
            or b"workspace_usability.js" not in response.data
        ):
            raise RuntimeError("Main workspace template failed")
        with client.session_transaction() as session:
            token = session["_csrf"]
        headers = {"X-CSRF-Token": token}
        response = client.post(
            "/api/operations/inventory",
            headers=headers,
            json={
                "source": {
                    "name": "package-check",
                    "db_type": "oracle",
                    "host": "192.0.2.1",
                    "port": 1521,
                    "user": "fixture",
                    "password": "fixture-secret",
                },
                "metadata": {
                    "configuration_id": "PACKAGE-CHECK",
                    "version": "19c",
                    "owner": "fixture",
                    "system": "fixture",
                    "business": "fixture",
                    "environment": "验收环境",
                },
            },
        )
        if response.status_code != 201:
            raise RuntimeError("Inventory creation failed: " + str(response.get_json()))
        identifier = response.get_json()["record"]["id"]
        response = client.get("/api/operations/inventory/export")
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(response.data))
        if len(workbook.sheetnames) < 9:
            raise RuntimeError("Inventory Excel export is incomplete")
        excel = response.data
        preview = client.post(
            "/api/operations/inventory/import-preview",
            headers=headers,
            data={"file": (io.BytesIO(excel), "inventory.xlsx")},
        )
        if preview.status_code != 200 or not preview.get_json().get("ok"):
            raise RuntimeError("Packaged Excel import preview failed")
        imported = client.post(
            "/api/operations/inventory/import-apply",
            headers=headers,
            json={"token": preview.get_json()["token"]},
        )
        if imported.status_code != 200 or imported.get_json().get("updated") != 1:
            raise RuntimeError("Packaged Excel import apply failed")
        if not client.get("/api/operations/findings").get_json().get("ok"):
            raise RuntimeError("Packaged remediation records unavailable")
        group_response = client.post(
            "/api/operations/groups",
            headers=headers,
            json={
                "name": "package-business-group",
                "filters": {"environment": ["验收环境"]},
            },
        )
        if group_response.status_code != 201:
            raise RuntimeError("Packaged business grouping failed")
        group_id = group_response.get_json()["record"]["id"]
        group_members = client.get("/api/operations/groups").get_json()["records"][0][
            "instance_ids"
        ]
        if group_members != [identifier]:
            raise RuntimeError("Packaged business group member resolution failed")
        response = client.post(
            "/api/intelligence/workflow-tasks",
            headers=headers,
            json={
                "name": "package-check",
                "task_type": "batch_inspection",
                "batch_spec": {
                    "instance_ids": [],
                    "group_ids": [group_id],
                    "concurrency": 1,
                    "cluster_concurrency": 1,
                    "query_timeout": 5,
                    "row_limit": 100,
                    "execution_window": {
                        "start": "01:00",
                        "end": "06:00",
                        "weekdays": [0, 1, 2, 3, 4],
                    },
                },
                "cron": "0 2 * * *",
                "schedule_enabled": False,
            },
        )
        if response.status_code != 200 or not response.get_json().get("ok"):
            raise RuntimeError(
                "Scheduled overall inspection configuration failed: "
                + str(response.get_json())
            )
        if response.get_json()["task"]["batch_spec"].get("query_timeout") != 5:
            raise RuntimeError("Scheduled query limits were lost")
        from docx import Document
        from docxcompose.composer import Composer

        first, second = Document(), Document()
        first.add_paragraph("summary")
        second.add_paragraph("detail")
        composer = Composer(first)
        composer.append(second)
        composer.save(str(root / "merged.docx"))
        if len(Document(root / "merged.docx").paragraphs) != 2:
            raise RuntimeError("Overall report composition failed")
        report_smoke = _package_report_smoke(root)
        from modules.user_management.models.db_manager import DBManager
        from modules.user_management.seed import init_seed_data
        from modules.user_management.utils.password import (
            hash_password,
            verify_password,
        )

        manager = DBManager()
        manager.execute(
            "UPDATE um_user SET password=? WHERE username='admin'",
            (hash_password("package-check-changed"),),
        )
        init_seed_data()
        if not verify_password(
            "package-check-changed",
            manager.query_one("SELECT password FROM um_user WHERE username='admin'")[
                "password"
            ],
        ):
            raise RuntimeError("Existing administrator password was reset by seeding")
        result = {
            "ok": True,
            "platform": sys.platform,
            "frozen": bool(getattr(sys, "frozen", False)),
            "required_modules": len(REQUIRED_MODULES),
            "assets": len(REQUIRED_ASSETS),
            "default_admin_login": True,
            "existing_password_preserved": True,
            "inventory_excel": True,
            "inventory_excel_import": True,
            "business_groups": True,
            "dynamic_group_schedule": True,
            "remediation_records": True,
            "scheduled_query_limits": True,
            "scheduled_overall_inspection": True,
            "report_composition": True,
            "report_render": True,
            "report_pdf": True,
            "report_smoke": report_smoke,
        }
        from modules.monitor.engine import get_monitor_engine
        from modules.monitor.screen_metrics import get_screen_collector
        from modules.core.log_manager import stop_maintenance
        import logging

        application = sys.modules["modules.web.app"]
        monitor_scheduler = getattr(application, "_monitor_sched", None)
        if monitor_scheduler is not None:
            monitor_scheduler.shutdown(wait=False)
        get_monitor_engine().stop()
        get_screen_collector().stop()
        stop_maintenance()
        logging.shutdown()
        os.chdir(resource)
        print("__DBPULSE_PACKAGE_CHECK__" + json.dumps(result), flush=True)
    return 0
