# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""The frozen package self-test must render and export a real report."""

import pytest

from modules.core.package_check import (
    _package_report_smoke,
    _render_report_smoke_docx,
)


def test_package_report_smoke_renders_chinese_table_and_logo(tmp_path):
    details = _render_report_smoke_docx(tmp_path / "report.docx")
    assert details["bytes"] > 1024
    assert details["tables"] >= 2
    assert details["images"] >= 1


def test_package_report_smoke_converts_to_pdf(tmp_path):
    pytest.importorskip("reportlab")
    details = _package_report_smoke(tmp_path)
    assert details["pdf"]["pages"] >= 1
    assert details["pdf"]["bytes"] > 1024


def test_package_self_test_wires_report_smoke_into_result():
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[1] / "package_check.py"
    ).read_text(encoding="utf-8")
    assert "_package_report_smoke(root)" in source
    assert "convert_docx_to_pdf" in source
    assert '"report_pdf": True' in source