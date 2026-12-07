# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Bridge existing inventory and completed inspections into report observations."""

from modules.core.data_security import redact
from .delivery_data import sources_from_context
from pathlib import Path


def capture_inspection(task, context, *, summary=None):
    from modules.access import get_principal
    from .report_sources import sources_for
    from .delivery_store import DeliveryStore

    instance_id = task.get('datasource_id')
    principal = get_principal(task.get('owner_user_id'))
    if not instance_id or principal is None or principal.tenant_id != task.get('owner_tenant_id'):
        return None
    identity = {'id': principal.id, 'tenant_id': principal.tenant_id, 'admin': principal.is_admin}
    records = sources_for(identity)
    records.get(identity, instance_id)
    sources = sources_from_context(context)
    sources['inspection_issues'] = {'status': 'collected', 'scope': 'selected_inspection_template',
                                    'rows': redact(context.get('auto_analyze') or [], mask_identity=True)}
    if summary is not None:
        sources['inspection_summary'] = {'status': 'collected', 'scope': 'selected_inspection_template',
                                         'rows': [summary]}
    archive = DeliveryStore(records)
    observation = archive.observe(identity, instance_id, sources, run_id=task.get('id'))
    if task.get('report_path'):
        link_inspection_report(observation, principal.id, task['report_path'])
    return observation


def link_inspection_report(observation, user_id, report_path):
    """Link a legacy artifact after generation, without rewriting inspection evidence."""
    from modules.access import get_principal
    from modules.core import paths
    from .delivery_store import DeliveryStore, digest
    from .report_sources import sources_for

    principal = get_principal(user_id)
    if principal is None or principal.tenant_id != observation['tenant']:
        raise PermissionError('巡检报告归属已变化')
    identity = {'id': principal.id, 'tenant_id': principal.tenant_id, 'admin': principal.is_admin}
    report = Path(report_path).resolve()
    if report.parent != paths.REPORTS_DIR.resolve() or not report.is_file():
        raise ValueError('巡检报告路径不在报告目录')
    records = sources_for(identity)
    archive = DeliveryStore(records)
    archive.link_inspection_report(identity, report.name, observation,
                                   records.get(identity, observation['asset_id']), digest(report.read_bytes()))
