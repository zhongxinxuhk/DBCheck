# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Run on a disposable Windows Actions host with Chrome and PostgreSQL installed."""
import io
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote
import xml.etree.ElementTree as ET
import zipfile

from playwright.sync_api import Error as PlaywrightError, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'build'))
from release_pipeline import command, unpack

BASE = 'http://127.0.0.1:5003'


def wait_for(probe, timeout=150):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = probe()
        if result:
            return result
        time.sleep(2)
    raise TimeoutError(probe.__name__)


def office(blob, member):
    with zipfile.ZipFile(io.BytesIO(blob)) as package:
        assert package.testzip() is None
        xml = ET.fromstring(package.read(member))
        assert ''.join(xml.itertext()).strip()
    print(member, len(blob), 'bytes verified')


def verify(page, password):
    api = page.request
    login = api.post(BASE + '/api/um/auth/login', data=dict(username='admin', password='admin123'))
    assert login.ok and login.json()['code'] == 0, login.status
    # Hold the cold-start request until the user has asked to open the dialog.
    pending = []
    page.route('**/api/db_types', lambda route: pending.append(route))
    page.goto(BASE + '/', wait_until='domcontentloaded')
    page.wait_for_function("typeof showAddDatasourceModal === 'function'")
    types = api.get(BASE + '/api/db_types')
    assert types.ok, types.status
    print('Registered types', [x['value'] for x in types.json()])
    page.wait_for_function("typeof loadingDbTypes !== 'undefined'")
    page.evaluate("() => { window.opening = showAddDatasourceModal(); }")
    assert not page.locator('#ds-db-type').count()
    # Other panels can independently fetch the same endpoint.
    assert page.evaluate('loadDbTypes() === loadingDbTypes')
    assert pending
    for route in pending:
        route.continue_()
    page.unroute('**/api/db_types')
    page.evaluate('window.opening')
    page.wait_for_selector('#ds-db-type option[value="pg"]', state='attached')
    print('Cold-start dialog loaded after delayed response')
    headers = {'X-CSRF-Token': page.locator('meta[name="csrf-token"]').get_attribute('content')}

    def post(path, **data):
        response = api.post(BASE + path, data=data, headers=headers)
        assert response.ok, (path, response.status)
        return response.json()

    def get(path):
        response = api.get(BASE + path, timeout=90000)
        assert response.ok, response.status
        return response

    page.select_option('#ds-db-type', 'pg')
    page.fill('#ds-label', 'QA-PG')
    page.locator('details:has(#ds-url) summary').click()
    page.fill('#ds-url', f'postgresql://dbpulse:{password}@127.0.0.1:55439/postgres')
    page.get_by_text('解析并填入', exact=True).click()
    assert not page.input_value('#ds-url')
    for action, suffix in [('testDsConnInModal', '/test-connection'), ('saveDatasource', '')]:
        with page.expect_response(lambda r: r.url == BASE + '/api/pro/datasources' + suffix
                                  and r.request.method == 'POST', timeout=90000) as result:
            page.evaluate(action + '()')
        data = result.value.json()
        assert data['ok'], action
        print(action, 'passed')
    iid = data['instance_id']
    # A previous save must only close its own dialog after the success message.
    page.evaluate('showAddDatasourceModal()')
    page.select_option('#ds-db-type', 'mysql')
    page.locator('details:has(#ds-url) summary').click()
    page.fill('#ds-url', 'mysql://localhost')
    assert page.evaluate('applyDatasourceUrl()')
    page.select_option('#ds-db-type', 'oracle_jdbc')
    page.evaluate('''() => {
        document.querySelector('#ds-jdbc-url').value = 'jdbc:oracle:thin:@//localhost:1521/demo';
    }''')
    assert page.evaluate('prepareDatasourceForm()')
    page.wait_for_timeout(1000)  # Cross the 800 ms delayed close of the previous dialog.
    assert page.input_value('#ds-db-type') == 'oracle_jdbc'
    page.locator('#datasource-modal-backdrop').evaluate('(dialog) => dialog.remove()')
    task = post('/api/start_inspection', datasource_id=iid, inspection_timeout=120,
                inspector_name='Windows QA')['task_id']

    def inspection():
        status = get('/api/task_status/' + task).json()
        assert status['status'] not in ('failed', 'error', 'cancelled'), status['status']
        return status.get('report_name') if status['status'] == 'done' else None

    name = wait_for(inspection, 180)
    print('Inspection completed')
    doc = get('/api/download/' + task).body()
    office(doc, 'word/document.xml')
    assert get('/api/download_file?name=' + quote(name)).body() == doc
    pdf = get('/api/download_pdf/' + task).body()
    assert pdf.startswith(b'%PDF') and b'%%EOF' in pdf[-1024:]
    print('PDF verified', len(pdf))
    job_id = post('/api/report-center/history-xlsx', filename=name)['job']['id']

    def exported():
        job = get('/api/report-center/jobs/' + job_id).json()['job']
        assert job['state'] in ('queued', 'generating', 'published'), job['state']
        if job['state'] == 'published':
            return job['artifacts'][0]['artifact_id']

    artifact = wait_for(exported)
    xlsx = get(f'/api/report-center/{job_id}/download?artifact_id={artifact}').body()
    office(xlsx, 'xl/worksheets/sheet1.xml')

    def monitored():
        detail = get('/api/dashboard/instance/' + iid).json()
        node = detail.get('info') or {}
        return (detail['ok'] and not node.get('err') and not node.get('collection_pending')
                and (node.get('conn') or {}).get('total') is not None
                and node.get('qps') is not None)

    wait_for(monitored)
    print('Monitoring connection count and query rate verified')


    verify_features(page)


def verify_features(page):
    sql = "SELECT '中文 <b> & '," + "123," * 110 + "\n42 FROM example"
    page.route('**/api/monitor/slow-queries*', lambda route: route.fulfill(json={
        'ok': True, 'items': [dict(source='QA', db_type='mysql', instance_id='x',
                                   sql_text=sql, avg_time_s=5, sample_kind='running')],
        'sources': [dict(source='QA', instance_id='x', db_type='mysql')], 'status': {}}))
    page.evaluate("showPage('monitor-slow')")
    button = page.locator('.mon-sql-copy').first
    button.hover()
    preview = page.locator('#slow-sql-preview pre')
    assert preview.text_content() == sql
    button.click()
    page.wait_for_function("async sql => (await navigator.clipboard.readText()).replaceAll(String.fromCharCode(13), '') === sql", arg=sql)
    page.keyboard.press('Escape')
    preview.wait_for(state='hidden')
    page.select_option('#mon-slow-window', '15')
    print('SQL preview and clipboard verified with multiline fixture')

    page.evaluate("showPage('notifier')")
    page.get_by_role('button', name='告警策略', exact=True).click()
    page.locator('.policy-group-cb[value="default"]').check()
    page.locator('.policy-preset-btn[data-preset="down_only"]').click()
    page.locator('#alert-policy-card .btn-row button').first.click()
    page.wait_for_function("document.querySelector('#policy-msg').textContent.includes('已保存')")
    page.evaluate("showPage('report-center')")
    page.wait_for_selector('#rc-deliverables input', state='attached')
    doc = page.locator('#report-center input[value=docx]')
    page.select_option('#rc-combination', 'month')
    doc.check()
    page.click('#rc-save-style')
    doc.uncheck()
    page.select_option('#rc-combination', 'quarter')
    page.click('#rc-use-style')
    assert not doc.is_checked()
    page.select_option('#rc-combination', 'month')
    page.click('#rc-use-style')
    assert doc.is_checked()
    page.click('#rc-remove-style')
    print('Alert policy and report preferences verified')

    page.goto(BASE + '/monitor-screen')
    page.click('#vm-vr')
    ready = "VR.isReady() && document.querySelectorAll('.vr-label').length > 0"
    page.wait_for_function(ready)
    for selector in ['#vr-decor-btn', '#vr-hud button:nth-child(2)', '#vm-topo', '#vm-matrix', '#vm-vr']:
        page.click(selector)
    page.wait_for_function(ready)
    page.click('#screen-options summary')
    page.locator('#screen-options input').first.uncheck()
    page.reload()
    page.wait_for_function(ready)
    assert page.locator('#k-online').is_hidden()
    print('3D scene, mode changes and preferences verified')


def verify_running_sql(context, psql, password):
    sql = 'SELECT pg_sleep(60) /* DBPulseQA ' + 'x' * 350 + ' */'
    page = context.new_page()
    with subprocess.Popen([psql, '-h', '127.0.0.1', '-p', '55439', '-U', 'dbpulse',
                           '-d', 'postgres', '-w', '-c', sql],
                          env=dict(os.environ, PGPASSWORD=password, PGCONNECT_TIMEOUT='5')) as query:
        try:
            def collected():
                assert query.poll() is None, query.returncode
                data = page.request.get(BASE + '/api/monitor/slow-queries').json()
                return any(item['sql_text'] == sql for item in data['items'])

            wait_for(collected, 45)
            page.goto(BASE + '/#monitor-slow')
            button = page.locator('.mon-sql-copy').filter(has_text='DBPulseQA').first
            button.hover()
            assert page.locator('#slow-sql-preview pre').text_content() == sql
            button.click()
            page.wait_for_function('async sql => await navigator.clipboard.readText() === sql', arg=sql)
            print('Live PostgreSQL slow query copied in full')
        finally:
            if query.poll() is None:
                query.terminate()
            page.close()


def verify_update_prompt(launcher):
    """Exercise the shipped no-update callback without network or installation."""
    import marshal
    import types
    from unittest.mock import Mock
    from PyInstaller.archive.readers import CArchiveReader

    def nested(code):
        yield code
        for item in code.co_consts:
            if isinstance(item, types.CodeType):
                yield from nested(item)

    archive = CArchiveReader(str(launcher))
    code = marshal.loads(archive.extract('windows_launcher'))
    callback, = (item for item in nested(code) if item.co_name == 'show_online_release')
    dialog = Mock()
    context = dict(root=object(), quitting=False, closing=Mock(), messagebox=dialog)
    context['closing'].is_set.return_value = False
    closure = tuple(types.CellType(context.get(key)) for key in callback.co_freevars)
    show = types.FunctionType(callback, context, closure=closure)
    show((object(), None))
    dialog.showinfo.assert_called_once_with('在线更新', '已经是最新版', parent=context['root'])
    print('Packaged no-update callback verified with simulated check result')


def verify_replication_and_ssh(page, pg, root, password, ssh_password):
    """Compare persisted collector samples with WAL state on a disposable pair."""
    env = dict(os.environ, PGPASSWORD=password, PGCONNECT_TIMEOUT='5')
    primary, standby = '55439', '55440'
    replica = root / 'standby'

    def sql(port, statement):
        return subprocess.check_output(
            [pg / 'psql.exe', '-XAtw', '-h', '127.0.0.1', '-p', port, '-U', 'dbpulse',
             '-d', 'postgres', '-v', 'ON_ERROR_STOP=1', '-c', statement],
            env=env, text=True, timeout=20).strip()

    subprocess.run([pg / 'pg_basebackup.exe', '-h', '127.0.0.1', '-p', primary,
                    '-U', 'dbpulse', '-w', '-D', replica, '-X', 'stream', '-c', 'fast'],
                   env=env, check=True, timeout=120)
    (replica / 'standby.signal').touch()
    # Ephemeral credentials stay in the runner's private database directory.
    with (replica / 'postgresql.auto.conf').open('a', encoding='ascii') as cfg:
        cfg.write(f"\nprimary_conninfo = 'host=127.0.0.1 port={primary} user=dbpulse password={password}'\n")
    ctl = [pg / 'pg_ctl.exe', '-D', replica, '-w']
    subprocess.run(ctl + ['-l', root / 'replica.log', '-o', f'-h 127.0.0.1 -p {standby}', 'start'],
                   check=True, timeout=90)
    try:
        def streaming():
            return sql(standby, "SELECT status FROM pg_stat_wal_receiver") == 'streaming'

        wait_for(streaming, 45)
        sql(primary, 'CREATE TABLE qa_replay(id integer)')
        page.goto(BASE + '/')
        csrf = page.locator('meta[name="csrf-token"]').get_attribute('content')
        response = page.request.post(BASE + '/api/pro/datasources', headers={'X-CSRF-Token': csrf},
            data=dict(name='QA-Standby', db_type='pg', host='127.0.0.1', port=int(standby),
                      user='dbpulse', password=password, database='postgres', group='default',
                      ssh_enabled=True, ssh_host='127.0.0.1', ssh_port=52222,
                      ssh_user='dbpulseqa', ssh_password=ssh_password, ssh_tunnel=False))
        assert response.ok and response.json()['ok']
        iid = response.json()['instance_id']

        def samples():
            result = page.request.get(BASE + '/api/pro/metrics/' + iid, timeout=10000).json()
            assert result['ok']
            return [s['metrics'] for s in result['series']]

        def lag_matches(caught_up):
            rows = samples()
            if not rows:
                return False
            lag = rows[-1].get('replay_lag_sec')
            if lag is None or (lag == 0) != caught_up:
                return False
            assert lag >= 0 and streaming()
            actual = sql(standby, 'SELECT pg_last_wal_receive_lsn() = pg_last_wal_replay_lsn()')
            assert actual == ('t' if caught_up else 'f')
            print('Replay verified', 'caught up' if caught_up else 'backlogged', lag)
            return True

        wait_for(lambda: lag_matches(True))
        try:
            sql(standby, 'SELECT pg_wal_replay_pause()')
            wait_for(lambda: sql(standby, 'SELECT pg_is_wal_replay_paused()') == 't', 15)
            sql(primary, 'INSERT INTO qa_replay VALUES (1)')
            wait_for(lambda: lag_matches(False))
        finally:
            sql(standby, 'SELECT pg_wal_replay_resume()')
        wait_for(lambda: lag_matches(True))
        assert sql(standby, 'SELECT id FROM qa_replay') == '1'
        summary = page.request.get(BASE + '/api/pro/metrics/summary').json()
        master = next(x['metrics'] for x in summary['instances'] if x['name'] == 'QA-PG')
        assert 'numbackends' in master and 'replay_lag_sec' not in master
        rows = samples()
        for row in rows[-2:]:
            assert row.get('host_collector_source') == 'powershell', str(row.get('host_error'))[:150]
            assert row['host_os'] == 'windows' and row['host_services_running'] > 0
            assert row['host_mem_total'] > 0 and row['host_cpu_count'] > 0
        print('Frozen Windows SSH metrics and PostgreSQL history verified')
    finally:
        subprocess.run(ctl + ['-m', 'fast', 'stop'], check=True, timeout=90)


def run(root, archive):
    ssh_password = os.environ.pop('QA_PASSWORD')
    bundle = unpack(archive, root / 'client')
    cmd = command(bundle, 'windows-x86_64', 'web')
    verify_update_prompt(Path(cmd[0]).with_name('DBPulse.exe'))
    pg = max(Path(os.environ['ProgramFiles']).glob('PostgreSQL/*/bin/initdb.exe'),
             key=lambda p: int(p.parents[1].name)).parent
    password = secrets.token_hex(20)
    # initdb drops the Administrators SID. Grant only this runner's user SID.
    pg_root = root / 'postgres'
    pg_root.mkdir()
    sid = subprocess.check_output(['whoami', '/user', '/fo', 'csv', '/nh'],
                                  text=True).strip().split(',')[-1].strip('"')
    subprocess.run(['icacls', pg_root, '/grant', f'*{sid}:(OI)(CI)M'], check=True)
    pwfile = pg_root / 'pgpw'
    pwfile.write_text(password, encoding='ascii')
    cluster = pg_root / 'cluster'
    subprocess.run([pg / 'initdb.exe', '-D', cluster, '-U', 'dbpulse', '-A', 'scram-sha-256',
                    '--pwfile', pwfile, '--locale=C', '-E', 'UTF8'], check=True, timeout=90)
    pwfile.unlink()
    ctl = [pg / 'pg_ctl.exe', '-D', cluster, '-w']
    subprocess.run(ctl + ['-l', pg_root / 'pg.log', '-o', '-h 127.0.0.1 -p 55439', 'start'],
                   check=True, timeout=90)
    env = os.environ.copy()
    for key in ('JAVA_HOME', 'PYTHONHOME', 'PYTHONPATH', 'CLASSPATH'):
        env.pop(key, None)
    env.update(DBPULSE_PORTABLE_HOME=str(bundle), PATH=os.environ['SystemRoot'] + r'\System32')
    try:
        subprocess.run(['pwsh', '-NoProfile', '-Command', '''
            $ErrorActionPreference = 'Stop'
            if (Get-NetFirewallProfile | Where-Object Enabled -ne True) { throw 'Firewall disabled' }
            Get-ChildItem -Recurse -Filter *.exe | ForEach-Object {
                New-NetFirewallRule -DisplayName "DBPulse QA $($_.Name)" -Direction Outbound -Action Block -Program $_.FullName -RemoteAddress '0.0.0.0-126.255.255.255','128.0.0.0-255.255.255.255','::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff' | Out-Null
            }
        '''], cwd=bundle, check=True, timeout=120)
        print('External traffic blocked for bundled executables')
        with (root / 'server.log').open('wb') as log, sync_playwright() as driver:
            browser = driver.chromium.launch(channel='chrome', args=['--enable-unsafe-swiftshader'])
            context = browser.new_context(locale='zh-CN', permissions=['clipboard-read', 'clipboard-write'])
            page = context.new_page()
            server = subprocess.Popen(cmd, cwd=bundle, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                def ready():
                    assert server.poll() is None, server.returncode
                    try:
                        return page.request.get(BASE, timeout=3000).status < 500
                    except PlaywrightError:
                        return False

                wait_for(ready)
                print('Frozen web server ready')
                verify(page, password)
                verify_running_sql(context, pg / 'psql.exe', password)
                verify_replication_and_ssh(page, pg, pg_root, password, ssh_password)
            finally:
                browser.close()
                if server.poll() is None:
                    subprocess.run(['taskkill', '/PID', str(server.pid), '/T', '/F'], timeout=30)
                    server.wait(timeout=30)
    finally:
        subprocess.run(ctl + ['-m', 'fast', 'stop'], check=True, timeout=90)


if __name__ == '__main__':
    if not __debug__ or os.getenv('RUNNER_OS') != 'Windows' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise SystemExit('Requires a disposable hosted Windows runner with assertions enabled')
    with tempfile.TemporaryDirectory(dir=os.environ['RUNNER_TEMP']) as folder:
        run(Path(folder), Path(sys.argv[1]))
