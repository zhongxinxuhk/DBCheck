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


def run(root, archive):
    bundle = unpack(archive, root / 'client')
    cmd = command(bundle, 'windows-x86_64', 'web')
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
            browser = driver.chromium.launch(channel='chrome')
            page = browser.new_page(locale='zh-CN')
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
