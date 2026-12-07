# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modules.monitor import report_samples
from modules.pro.metrics_collector import MetricsCollector, MetricsStore
from modules.service_management import delivery_data


def test_report_uses_authorized_persisted_samples_at_cutoff(tmp_path, monkeypatch):
    path = tmp_path / 'pro_metrics.db'
    monkeypatch.setattr(report_samples, 'metrics_database', lambda: path)
    store = MetricsStore(str(path))
    cutoff = '2026-05-04T03:00:00+00:00'
    store.save_snapshot('chosen', '2026-05-04T09:00:00+08:00', {
        'available': True, 'rate_xact_commit': 10, 'rate_xact_rollback': 2,
        'numbackends': 11, 'latency_ms': 0, 'latency_source': 'db_connect',
        'host_cpu': 0, 'host_collector_source': 'local',
        'error': 'private-diagnostic', 'sql': 'private-query', 'host': 'private-host',
    })
    store.save_snapshot('chosen', cutoff, {'available': False, 'latency_ms': None})
    store.save_snapshot('chosen', '2026-05-04T02:00:00+00:00', {
        'available': False, 'status': 'cooldown',
    })
    store.save_snapshot('chosen', '2026-05-04T03:00:01+00:00', {'host_cpu': 522})
    store.save_snapshot('chosen', '2026-05-03T15:59:59+00:00', {'host_cpu': 533})
    store.save_snapshot('unselected', '2026-05-04T01:00:00+00:00', {'host_cpu': 599})
    asset = {'id': 'chosen', 'kind': 'asset', 'updated_at': '2026-05-03T00:00:00+00:00',
             'version': 1, 'asset_id': '', 'payload': {'asset_name': 'Sample', 'instance_id': 'chosen', 'db_type': 'pg'}}
    services = SimpleNamespace(reporting_records=lambda *_: [asset], asset_history=lambda *_: [],
                               include_legacy_history=False)
    archive = SimpleNamespace(observations=lambda *_: [{
        'id': 'past-inspection', 'asset_id': 'chosen',
        'observed_at': '2026-05-04T00:10:00+00:00',
        'source_results': {'parameters': {'rows': [{'name': 'parameter-marker'}]}},
    }])
    actor = {'id': 1, 'tenant_id': 1}
    catalog = {'requirements': []}
    request = {'source_ids': ['chosen'], 'period': 'week', 'date': '2026-05-04',
               'cutoff': cutoff, 'deliverables': ['D08', 'D09']}
    options = delivery_data.request_options(request, [asset])
    snapshot = delivery_data.build_snapshot(services, archive, actor, catalog, options)
    details = snapshot['sheets']['监控采集明细']
    before, skipped, failed = details
    assert before['事务/秒'] == 12
    assert before['探测延迟（ms）'] == 0
    assert before['宿主 CPU（%）'] == 0
    assert before['延迟来源'] == '数据库连接'
    assert skipped['探测结果'] == '冷却跳过'
    assert failed['探测结果'] == '探测失败'
    assert failed['观测时间'] == cutoff
    assert all(str(marker) not in repr(details) for marker in
               ['private-', 'parameter-marker', 522, 533, 599])
    [daily] = snapshot['sheets']['日运行监控']
    assert daily['采集批次'] == ['past-inspection']
    assert (daily['样本数'], daily['探测成功数'], daily['探测失败数'], daily['探测未判定数']) == (3, 1, 1, 1)
    assert snapshot['sheets']['月运行汇总'][0]['监控样本数'] == 3
    assert snapshot['coverage']['runs'] == 1
    assert snapshot['coverage']['monitor_samples'] == 3
    assert any(ref['id'] == 'monitor:chosen' for ref in snapshot['sources'])

    monkeypatch.setattr(delivery_data, 'MONITOR_DETAIL_LIMIT', 1)
    limited = delivery_data.build_snapshot(services, archive, actor, catalog, options)
    assert limited['history_notes']['monitor']['detail_truncated']
    assert limited['sheets']['监控采集明细'] == [failed]
    assert limited['sheets']['日运行监控'] == [daily]

    selected = delivery_data.request_options({
        **request, 'deliverables': ['RUN'], 'run_ids': ['past-inspection'],
    }, [asset])
    result_report = delivery_data.build_snapshot(services, archive, actor, catalog, selected)
    assert 'monitor_samples' not in result_report['coverage']
    assert len(result_report['selected_runs']) == 1

    mixed_options = delivery_data.request_options({
        **request, 'deliverables': ['RUN', 'D08'], 'run_ids': ['past-inspection'],
    }, [asset])
    mixed = delivery_data.build_snapshot(services, archive, actor, catalog, mixed_options)
    assert mixed['selected_runs'] == result_report['selected_runs']
    assert mixed['start'] == mixed_options['start']
    assert mixed['coverage']['monitor_samples'] == 3
    with pytest.raises(ValueError, match='请合并'):
        delivery_data.request_options({**request, 'deliverables': ['RUN', 'D08'],
                                       'run_ids': ['past-inspection'], 'split_runs': True}, [asset])
    with pytest.raises(ValueError, match='仅使用已保存结果'):
        delivery_data.request_options({**request, 'collect_first': True}, [asset])


def test_missing_monitor_store_is_not_created_by_report(tmp_path, monkeypatch):
    path = tmp_path / 'pro_metrics.db'
    monkeypatch.setattr(report_samples, 'metrics_database', lambda: path)
    start = datetime(2026, 5, 4, tzinfo=timezone.utc)
    samples, note = report_samples.stored_samples(['chosen'], start, start)
    assert samples == {}
    assert note == '暂无监控采集库'
    assert not path.exists()


def test_report_archive_survives_raw_rotation_and_avoids_duplicate_rows(tmp_path, monkeypatch):
    path = tmp_path / 'pro_metrics.db'
    monkeypatch.setattr(report_samples, 'metrics_database', lambda: path)
    store = MetricsStore(str(path), max_points=2)
    stamps = ('2026-05-04T01:00:00+00:00', '2026-05-04T01:01:00+00:00',
              '2026-06-01T01:01:00+00:00', '2026-06-01T01:02:00+00:00')
    for index, stamp in enumerate(stamps):
        store.save_snapshot('chosen', stamp, {'host_cpu': index, 'name': 'private-name'})
    store.save_snapshot('chosen', stamps[0], {'host_cpu': 99})
    convert = datetime.fromisoformat
    samples, _ = report_samples.stored_samples(['chosen'], convert(stamps[0]), convert(stamps[-1]))
    archived, raw_a, raw_b = samples['chosen']
    assert archived['宿主 CPU（%）'] == 0
    assert archived['采样间隔（分钟）'] == 15
    assert 'private-name' not in repr(archived)
    assert [r['观测时间'] for r in (raw_a, raw_b)] == list(stamps[-2:])
    assert '采样间隔（分钟）' not in raw_a
    store.save_snapshot('chosen', '2026-09-01T00:00:00+00:00', {'host_cpu': 8})
    samples, _ = report_samples.stored_samples(['chosen'], convert(stamps[0]), convert(stamps[1]))
    assert not samples['chosen']


def test_live_monitor_skips_disabled_datasources(tmp_path, monkeypatch):
    from modules import pro

    enabled, disabled = {'id': 'live'}, {'id': 'disabled', 'enabled': False}
    monkeypatch.setattr(pro, 'get_instance_manager', lambda: SimpleNamespace(
        get_all_instances_decrypted=lambda: [disabled, enabled]))
    collector = MetricsCollector(db_path=str(tmp_path / 'metrics.db'))
    collector._executor = Mock()
    collector._executor.run.return_value = ({}, {}, None)
    collector.tick()
    assert collector._executor.run.call_args.args[0] == [enabled]
