# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""报告文件名安全化与报告失败原因回传的回归测试。"""


import os
import tempfile
import unittest
from unittest.mock import patch

from modules.core.filename_safety import (
    build_report_filename,
    sanitize_filename_component,
)
from modules.inspection.engine import BaseInspectionEngine


class ReportFilenameTest(unittest.TestCase):
    def test_datasource_name_with_windows_illegal_chars_is_sanitized(self):
        name = build_report_filename(
            'SQL Server (JDBC)巡检报告_{ip}_{name}_{ts}',
            ip='10.60.6.216', name='10.60.6.216:1433/主库',
            timestamp='20261119_145535', suffix='0f1e2d3c',
            extension='.docx',
        )
        for character in '<>:"/\\|?*':
            self.assertNotIn(character, name)
        self.assertTrue(name.endswith('.docx'))
        self.assertIn('10.60.6.216', name)

    def test_reserved_device_name_and_trailing_dots(self):
        self.assertEqual(sanitize_filename_component('CON'), '_CON')
        self.assertEqual(sanitize_filename_component('nul.txt'), '_nul.txt')
        self.assertEqual(sanitize_filename_component('  report...  '), 'report')

    def test_empty_and_overlong_values_fall_back_safely(self):
        self.assertEqual(sanitize_filename_component('', fallback='db'), 'db')
        long_name = build_report_filename(
            '{name}_{ts}', name='x' * 500, timestamp='20261119_145535',
            suffix='task', extension='.docx')
        self.assertLessEqual(len(long_name), 140 + 1 + 64 + len('.docx'))
        self.assertTrue(long_name.endswith('.docx'))

    def test_broken_template_still_produces_a_filename(self):
        name = build_report_filename('{unknown}_{ts}', ip='10.0.0.1',
                                     timestamp='20261119_145535')
        self.assertTrue(name.endswith('.docx'))
        self.assertIn('20261119_145535', name)


class ReportFailureDetailTest(unittest.TestCase):
    def test_template_failure_is_a_warning_and_report_still_written(self):
        engine = BaseInspectionEngine('10.0.0.1', 3306, 'user', 'secret')
        engine.db_type = 'mysql'
        engine.context = {}

        def write_base_report(output, name):
            from docx import Document

            document = Document()
            document.add_paragraph('base report')
            document.save(output)
            return 'fallback'

        with tempfile.TemporaryDirectory() as temp:
            output = os.path.join(temp, 'report.docx')
            with patch.object(engine, '_load_word_template',
                              side_effect=OSError(22, 'Invalid argument')), \
                 patch.object(engine, '_render_context', side_effect=write_base_report), \
                 patch.object(engine, '_append_chapters', return_value=True), \
                 patch('modules.inspection.report_layout.format_inspection_report'), \
                 patch('modules.service_management.report.sanitize_document',
                       side_effect=lambda document, **kwargs: document):
                result = engine.generate_report(output)
            self.assertEqual(result, output)
            self.assertTrue(os.path.exists(output))
            self.assertEqual(engine.last_report_error, '')
            self.assertTrue(any('模板' in item for item in engine._report_warnings))

    def test_postprocess_failure_keeps_the_base_report(self):
        engine = BaseInspectionEngine('10.0.0.1', 3306, 'user', 'secret')
        engine.db_type = 'mysql'
        engine.context = {}

        def write_base_report(output, name):
            from docx import Document

            document = Document()
            document.add_paragraph('base report')
            document.save(output)
            return 'fallback'

        with tempfile.TemporaryDirectory() as temp:
            output = os.path.join(temp, 'report.docx')
            with patch.object(engine, '_load_word_template', return_value='fixture-template'), \
                 patch.object(engine, '_render_context', side_effect=write_base_report), \
                 patch.object(engine, '_append_chapters', return_value=True), \
                 patch('modules.inspection.report_layout.format_inspection_report',
                       side_effect=RuntimeError('fixture postprocess failure')):
                result = engine.generate_report(output)
            self.assertEqual(result, output)
            self.assertTrue(os.path.exists(output))
            self.assertEqual(engine.last_report_error, '')
            self.assertTrue(any('后处理' in item for item in engine._report_warnings))
            self.assertFalse(os.path.exists(output + '.postprocess.tmp'))
            from docx import Document

            self.assertEqual(Document(output).paragraphs[0].text, 'base report')

    def test_successful_start_resets_previous_failure(self):
        engine = BaseInspectionEngine('10.0.0.1', 1433, 'user', 'secret')
        engine.db_type = 'sqlserver_jdbc'
        engine.context = {}
        engine.last_report_error = 'old failure'
        engine._render_context = lambda output, name: False
        engine.generate_report('/tmp/dbcheck-nope.docx')
        # 渲染失败会被记录为当前失败原因，而不是沿用上一轮的旧文本。
        self.assertNotEqual(engine.last_report_error, 'old failure')

    def test_fallback_render_keeps_real_exception(self):
        engine = BaseInspectionEngine('10.0.0.1', 3306, 'user', 'secret')
        engine.db_type = 'mysql'
        engine.context = {}
        with tempfile.TemporaryDirectory() as temp, \
             patch('modules.inspection.report_insights.build_rule_index',
                   return_value=({}, {})), \
             patch('docx.Document', side_effect=RuntimeError('fixture render failure')):
            result = engine._fallback_render(os.path.join(temp, 'report.docx'))
        self.assertFalse(result)
        self.assertIn('动态渲染失败', engine.last_report_error)
        self.assertIn('fixture render failure', engine.last_report_error)

    def test_logo_failure_does_not_abort_render(self):
        engine = BaseInspectionEngine('10.0.0.1', 3306, 'user', 'secret')
        engine.db_type = 'mysql'
        engine.context = {}
        with tempfile.TemporaryDirectory() as temp, \
             patch('modules.inspection.report_insights.build_rule_index',
                   return_value=({}, {})), \
             patch('docx.text.run.Run.add_picture',
                   side_effect=OSError('fixture logo failure')):
            output = os.path.join(temp, 'report.docx')
            result = engine._fallback_render(output)
            self.assertEqual(result, 'fallback')
            self.assertTrue(os.path.exists(output))
        self.assertTrue(any('Logo' in item for item in engine._report_warnings))

    def test_missing_logo_warns_but_does_not_abort_render(self):
        engine = BaseInspectionEngine('10.0.0.1', 3306, 'user', 'secret')
        engine.db_type = 'mysql'
        engine.context = {}
        with tempfile.TemporaryDirectory() as temp, \
             patch('modules.inspection.report_insights.build_rule_index',
                   return_value=({}, {})), \
             patch('modules.core.paths.LOGO_PATH',
                   new=os.path.join(temp, 'missing-logo.png')):
            output = os.path.join(temp, 'report.docx')
            result = engine._fallback_render(output)
            self.assertEqual(result, 'fallback')
            self.assertTrue(os.path.exists(output))
        self.assertTrue(any('Logo' in item for item in engine._report_warnings))

    def test_rule_index_failure_does_not_abort_render(self):
        engine = BaseInspectionEngine('10.0.0.1', 3306, 'user', 'secret')
        engine.db_type = 'mysql'
        engine.context = {}
        with tempfile.TemporaryDirectory() as temp, \
             patch('modules.inspection.report_insights.build_rule_index',
                   side_effect=RuntimeError('fixture rule index failure')):
            output = os.path.join(temp, 'report.docx')
            result = engine._fallback_render(output)
            self.assertEqual(result, 'fallback')
            self.assertTrue(os.path.exists(output))
        self.assertTrue(any('规则索引' in item for item in engine._report_warnings))

    def test_generate_report_surfaces_inner_render_failure(self):
        engine = BaseInspectionEngine('10.0.0.1', 3306, 'user', 'secret')
        engine.db_type = 'mysql'
        engine.context = {}
        engine._load_word_template = lambda name: 'fixture-template'

        def fail_render(output, name):
            engine.last_report_error = '动态渲染失败 ValueError: fixture cell'
            return False

        engine._render_context = fail_render
        with tempfile.TemporaryDirectory() as temp:
            result = engine.generate_report(os.path.join(temp, 'missing.docx'))
        self.assertIsNone(result)
        self.assertIn('报告文件未生成', engine.last_report_error)
        self.assertIn('动态渲染失败 ValueError: fixture cell', engine.last_report_error)
        # 外壳与内部原因只拼接一次，重试/二次包装时不得重复堆叠。
        self.assertEqual(
            engine.last_report_error.count('动态渲染失败 ValueError: fixture cell'), 1)


if __name__ == '__main__':
    unittest.main()


class CliReportHelpersTest(unittest.TestCase):
    def test_cli_report_filename_is_safe(self):
        from modules.inspection import run
        name = run._report_filename(
            'MySQL巡检报告', {'label': '10.60.6.216:1433/主库'},
            '20261119_145535')
        for character in '<>:"/\\|?*':
            self.assertNotIn(character, name)
        self.assertTrue(name.endswith('.docx'))
        self.assertIn('20261119_145535', name)

    def test_cli_failure_includes_engine_reason(self):
        from modules.inspection import run

        class Target:
            last_report_error = 'OSError: [Errno 22] Invalid argument'

        with self.assertRaises(RuntimeError) as caught:
            run._raise_report_failure(Target())
        self.assertIn('OSError', str(caught.exception))
