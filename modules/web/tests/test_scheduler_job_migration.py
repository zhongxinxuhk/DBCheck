# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modules import access, pro
from modules.web import scheduler


@pytest.fixture
def legacy_task(monkeypatch):
    owner = access.Principal(id=7, tenant_id=1, roles=['operator'])
    admin = access.Principal(id=1, tenant_id=1, is_tenant_admin=True)
    job = {
        'id': 'legacy', 'name': '每日巡检', 'owner_user_id': owner.id,
        'owner_tenant_id': 1, 'enabled': False, 'cron': {'hour': 2, 'minute': 40},
        'inspector_name': 'Fixture DBA', 'notify_on_done': True, 'template_id': 24,
        'db_type': 'mysql',
        'db_info': {'host': '192.0.2.1', 'password': 'test-placeholder', 'ssh_password': 'test-ssh'},
    }
    state = [deepcopy(job)]
    sources = {'registered': {'id': 'registered', 'name': '登记的数据源', 'db_type': 'mysql'}}
    ownership = {'registered': {'owner_user_id': owner.id, 'owner_tenant_id': 1, 'scope': 'private'}}
    manager = object.__new__(scheduler.SchedulerManager)
    manager.scheduler = Mock()
    manager.scheduler.timezone = 'Asia/Shanghai'
    manager.scheduler.get_jobs.return_value = []
    manager.scheduler.get_job.return_value = None
    manager._config_mtime = None
    monkeypatch.setattr(scheduler, '_load_jobs', lambda: deepcopy(state))
    monkeypatch.setattr(scheduler, '_save_jobs', lambda jobs: state.__setitem__(slice(None), jobs))
    monkeypatch.setattr(scheduler, '_config_mtime', lambda: None)
    monkeypatch.setattr(access, 'get_owner', lambda kind, iid: ownership.get(iid))
    monkeypatch.setattr(access, 'get_principal', lambda user_id: owner if user_id == owner.id else None)
    monkeypatch.setattr(pro, 'get_instance_manager', lambda: SimpleNamespace(get_instance=sources.get))
    monkeypatch.setattr('modules.inspection.dal.get_template', lambda _: {'db_type': 'mysql'})
    return SimpleNamespace(manager=manager, state=state, original=job, sources=sources,
                           ownership=ownership, owner=owner, admin=admin)


def test_admin_migrates_in_place_and_stale_dispatch_reads_new_source(legacy_task, monkeypatch):
    fixture = legacy_task
    delayed = deepcopy(fixture.original)
    fixture.manager.migrate_job('legacy', fixture.admin, 'registered')
    expected = {**fixture.original, 'result_only': True,
                'db_info': {'datasource_id': 'registered', 'label': '登记的数据源'}}
    assert fixture.state == [expected]
    fixture.manager.scheduler.add_job.assert_not_called()
    fixture.manager.migrate_job('legacy', fixture.admin, 'registered')
    assert fixture.state == [expected]

    worker = Mock()
    monkeypatch.setattr(scheduler.threading, 'Thread', worker)
    try:
        fixture.manager._job_func('legacy', delayed['db_info'], 'DBA', False)
        args = worker.call_args.kwargs['args']
        assert args[1] == expected['db_info']
        assert args[2:4] == ('Fixture DBA', True)
        assert args[-1] == {'result_only': True, 'owner_user_id': 7, 'owner_tenant_id': 1, 'template_id': 24}
    finally:
        scheduler._unregister_run('legacy')


def test_migration_blocks_active_run_and_failed_reconfiguration(legacy_task, monkeypatch):
    fixture = legacy_task
    assert scheduler._register_run('legacy')
    try:
        with pytest.raises(scheduler.MigrationConflict, match='正在执行'):
            fixture.manager.migrate_job('legacy', fixture.owner, 'registered')
    finally:
        scheduler._unregister_run('legacy')
    assert fixture.state == [fixture.original]

    fixture.state[0]['enabled'] = True
    old = deepcopy(fixture.state)
    monkeypatch.setattr(fixture.manager, '_apply_schedule', Mock(side_effect=RuntimeError('fixture')))
    with pytest.raises(scheduler.MigrationConflict, match='无法保存'):
        fixture.manager.migrate_job('legacy', fixture.owner, 'registered')
    assert fixture.state == old


def test_requires_explicit_eligible_source_visible_to_task_owner(legacy_task):
    fixture = legacy_task
    cases = [
        (None, ValueError, '明确选择'),
        ('missing', PermissionError, '无权访问'),
    ]
    for source_id, error, message in cases:
        with pytest.raises(error, match=message):
            fixture.manager.migrate_job('legacy', fixture.owner, source_id)

    fixture.ownership['registered']['owner_user_id'] = 8
    with pytest.raises(PermissionError, match='任务归属用户无权'):
        fixture.manager.migrate_job('legacy', fixture.admin, 'registered')
    fixture.ownership['registered']['owner_user_id'] = fixture.owner.id

    fixture.sources['registered']['enabled'] = False
    with pytest.raises(ValueError, match='已停用'):
        fixture.manager.migrate_job('legacy', fixture.owner, 'registered')
    fixture.sources['registered'].update(enabled=True, db_type='pg')
    with pytest.raises(ValueError, match='同库型'):
        fixture.manager.migrate_job('legacy', fixture.owner, 'registered')
    assert fixture.state == [fixture.original]


def test_bound_unowned_task_keeps_registered_source_owner(legacy_task):
    fixture = legacy_task
    task = fixture.state[0]
    del task['owner_user_id']
    del task['owner_tenant_id']
    task['db_info'] = {'datasource_id': 'registered'}
    with pytest.raises(scheduler.MigrationConflict, match='已绑定数据源'):
        fixture.manager.migrate_job('legacy', fixture.admin, 'different')
    other_tenant = access.Principal(id=30, tenant_id=2, is_tenant_admin=True)
    with pytest.raises(PermissionError):
        fixture.manager.migrate_job('legacy', other_tenant)
    fixture.manager.migrate_job('legacy', fixture.admin)
    assert fixture.state[0]['owner_user_id'] == fixture.owner.id
    assert fixture.state[0]['owner_tenant_id'] == fixture.owner.tenant_id
    assert fixture.state[0]['result_only']
