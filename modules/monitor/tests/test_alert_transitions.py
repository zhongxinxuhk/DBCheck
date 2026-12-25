# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

from modules.monitor import alert_notify


def test_pending_and_unsupported_samples_do_not_emit_recovery(monkeypatch):
    class ImmediateThread:
        def __init__(self, target, args=(), **kwargs):
            self.target = target
            self.args = args

        def start(self):
            self.target(*self.args)

    tracker = alert_notify.AlertTracker()
    notifications = []
    monkeypatch.setattr(alert_notify, '_cfg', lambda: {'enabled': True, 'min_level': 'warn'})
    monkeypatch.setattr(alert_notify.threading, 'Thread', ImmediateThread)
    monkeypatch.setattr(tracker, '_dispatch', lambda kind, iid, *_: notifications.append((kind, iid)))
    monkeypatch.setattr(tracker, '_dispatch_startup',
                        lambda snaps: notifications.append(('startup', [s['id'] for s in snaps])))

    for level in ('pending', 'down', 'down', 'pending', 'unsupported', 'ok', 'ok', 'warn'):
        tracker.update([{'id': 'a', 'status': level}])
    tracker.update([{'id': 'a', 'status': 'crit'}, {'id': 'b', 'status': 'down'}])
    tracker.update([{'id': 'b', 'status': 'down'}])

    assert notifications == [
        ('startup', ['a']), ('recover', 'a'), ('alert', 'a'), ('change', 'a'), ('alert', 'b'),
    ]


def test_saved_policy_group_confirmation_and_recovery(monkeypatch):
    from modules.notify import normalize_alert_policy
    policy = normalize_alert_policy({'events': ['down', 'recovery'], 'groups': ['default'],
                                     'down_confirm_count': 2})
    tracker = alert_notify.PolicyTracker()
    sent = []
    class Inline:
        def __init__(self, target, args, **kwargs):
            self.args = args

        def start(self):
            sent.append(self.args[:2])
    monkeypatch.setattr(alert_notify.threading, 'Thread', Inline)
    for state in ['down', 'down', 'unsupported', 'down', 'ok', 'ok']:
        tracker.update([{'id': 'a', 'status': state},
                        {'id': 'b', 'group': 'QA', 'status': state}], policy)
    assert sent == [('alert', 'a'), ('recover', 'a')]


def test_notifier_policy_save_errors(monkeypatch):
    from types import SimpleNamespace
    import ast
    from pathlib import Path
    from flask import Flask, g, jsonify, request

    # Avoid starting the real monitoring scheduler during a route test.
    app = Flask(__name__)
    source = Path(__file__).resolve().parents[2] / 'web' / 'app.py'
    route = next(node for node in ast.parse(source.read_text(encoding='utf-8')).body
                 if isinstance(node, ast.FunctionDef) and node.name == 'api_notifier_save')
    namespace = dict(app=app, jsonify=jsonify, request=request)
    exec(compile(ast.Module(body=[route], type_ignores=[]), str(source), 'exec'), namespace)
    api_notifier_save = namespace['api_notifier_save']
    from modules import notify

    writes = []
    monkeypatch.setattr(notify, '_load_config', lambda: {})
    monkeypatch.setattr(notify, '_save_config', lambda data: writes.append(data) or False)
    for admin, tenant, events, expected in [
        (False, 1, ['down'], 403), (True, 2, ['down'], 403),
        (True, 1, [], 400), (True, 1, ['down'], 500),
    ]:
        policy = {'events': events, 'groups': ['default', '业务库']}
        with app.test_request_context('/api/notifier/config', method='POST', json={'alert_policy': policy}):
            g.security_principal = SimpleNamespace(is_admin=admin, tenant_id=tenant)
            result, status = api_notifier_save()
            assert status == expected
            assert not result.get_json()['ok']
    assert len(writes) == 1
    assert writes[0]['alert_policy']['groups'] == ['default', '业务库']


def test_startup_digest_respects_repeat_interval():
    from unittest.mock import patch
    tracker = alert_notify.PolicyTracker()
    policy = {'events': ['down'], 'repeat_interval_s': 600}
    snapshots = [{'id': 'a', 'status': 'down'}]
    with patch.object(alert_notify.threading, 'Thread') as worker, patch.object(alert_notify, 'datetime') as clock:
        clock.datetime.now.return_value.timestamp.side_effect = [100, 101, 699, 700]
        for expected in (1, 1, 1, 2):
            tracker.update(snapshots, policy)
            assert worker.call_count == expected
        assert worker.call_args.kwargs['args'][0] == 'repeat'
