# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""SQL Server regression checks for a disposable DBPulse home and test database."""
import base64
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from urllib.parse import quote

from playwright.sync_api import sync_playwright


def login_failures():
    """Only count server-side auth errors. Do not publish raw Docker logs."""
    result = subprocess.run(['wsl.exe', '-d', 'QA', '-u', 'root', '--exec', 'docker', 'exec', 'dbpulse',
                             'cat', '/var/opt/mssql/log/errorlog'],
                            capture_output=True, check=True, timeout=20)
    log = result.stdout.replace(b'\x00', b'')
    assert b'ready for client connections' in log
    count = log.count(b'Error: 18456')
    print('Database 18456 count', count)
    return count


def verify(base, port, password, database, baseline, failures=login_failures):
    from cryptography.fernet import Fernet

    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel='chrome')
        page = browser.new_page(locale='zh-CN')
        page.set_default_timeout(15000)
        api = page.request
        assert api.post(base + '/api/um/auth/login', data=dict(
            username='admin', password='admin123')).json()['code'] == 0
        page.goto(base + '/')
        page.wait_for_function("typeof showAddDatasourceModal==='function'")
        prefix = base + '/api/pro/datasources'

        def with_budget(request):
            for delay in (1, 2, 4, None):
                response = request()
                if '该数据库已有巡检、监控或连接测试在执行' not in str(response.json()):
                    return response
                if delay is None:
                    raise AssertionError('Database session still in use')
                time.sleep(delay)

        def action(name, suffix, method='POST', success=True):
            def submit():
                with page.expect_response(lambda r: r.url == prefix + suffix
                                          and r.request.method == method, timeout=90000) as event:
                    page.evaluate(name + '()')
                return event.value

            response = with_budget(submit)
            result = response.json()
            if not result.get('ok'):
                categories = ('18456', '认证阶段', '解密', 'timeout', 'timed out', '超时',
                              'refused', 'TCP/IP', 'TLS', 'SSL', 'driver', 'JVM', '网络', '拒绝')
                print('Connection diagnostics', [k for k in categories if k.lower() in str(result).lower()])
            assert bool(result.get('ok')) == success, (name, response.status)
            if not success:
                assert all(s not in response.text() for s in (password, 'jdbc:sqlserver:', 'qa_monitor'))
            if name == 'saveDatasource':
                page.locator('#datasource-modal-backdrop').wait_for(state='detached')
            return result

        def edit(iid):
            page.evaluate('id => editDatasource(id)', iid)
            page.wait_for_function("document.querySelector('#ds-user')?.value === 'qa_monitor'")
            assert not page.input_value('#ds-password')

        for kind in ('sqlserver', 'sqlserver_jdbc'):
            print(kind, 'starting', flush=True)
            page.evaluate('showAddDatasourceModal()')
            page.select_option('#ds-db-type', kind)
            page.fill('#ds-label', 'QA-URL-' + kind)
            url = (f'sqlserver://qa_monitor:{quote(password, safe="")}@127.0.0.1:{port}/master'
                   if kind == 'sqlserver' else
                   f'jdbc:sqlserver://127.0.0.1:{port};databaseName=master;user=qa_monitor;'
                   f'password={quote(password, safe="")};encrypt=false;trustServerCertificate=true')
            page.locator('details:has(#ds-url) summary').click()
            page.fill('#ds-url', url)
            page.get_by_text('解析并填入', exact=True).click()
            assert not page.input_value('#ds-url')
            assert page.input_value('#ds-password') == password
            action('testDsConnInModal', '/test-connection')
            iid = action('saveDatasource', '')['instance_id']
            print(kind, 'URL tested and saved', flush=True)
            edit(iid)
            action('testDsConnInModal', '/test-connection')
            # An edited URL may omit credentials; keep the saved password.
            page.locator('details:has(#ds-url) summary').click()
            page.fill('#ds-url', f'sqlserver://127.0.0.1:{port}/master')
            page.get_by_text('解析并填入', exact=True).click()
            assert not page.input_value('#ds-url') and not page.input_value('#ds-password')
            action('testDsConnInModal', '/test-connection')
            before = failures()
            page.fill('#ds-password', password + '-invalid')
            action('testDsConnInModal', '/test-connection', success=False)
            time.sleep(1)
            assert failures() > before, 'Expected server-side 18456 for explicit bad password'
            page.fill('#ds-password', '')
            action('testDsConnInModal', '/test-connection')
            action('saveDatasource', '/' + iid, 'PUT')
            edit(iid)
            action('testDsConnInModal', '/test-connection')
            action('saveDatasource', '/' + iid, 'PUT')
            print(kind, 'blank edit, failure, recovery and reload passed', flush=True)
            headers = {'X-CSRF-Token': page.locator('meta[name="csrf-token"]').get_attribute('content')}

            def read_form():
                return api.get(prefix + '/' + iid + '/decrypt')

            def saved_test():
                return with_budget(lambda: api.post(
                    prefix + '/' + iid + '/test', headers=headers, timeout=90000)).json()

            def stored():
                with closing(sqlite3.connect(database, timeout=15)) as db:
                    return db.execute('SELECT password FROM instances WHERE id=?', (iid,)).fetchone()[0]

            def seed(value):
                with closing(sqlite3.connect(database, timeout=15)) as db, db:
                    db.execute('UPDATE instances SET password=? WHERE id=?', (value, iid))

            current = stored()
            assert password not in current and current.startswith('Z0FBQUF')
            legacy = base64.b64decode(current).decode('ascii')
            seed(legacy)
            try:
                edit(iid)
                action('testDsConnInModal', '/test-connection')
                action('saveDatasource', '/' + iid, 'PUT')
                assert stored() == legacy and saved_test()['ok']
                print(kind, 'legacy encrypted password retained')
                foreign = Fernet(Fernet.generate_key()).encrypt(b'fixture').decode('ascii')
                for mode, invalid in [('wrong-key', foreign), ('damaged', 'Z0FBQUF-malformed')]:
                    before = failures()
                    seed(invalid)
                    form = read_form()
                    if baseline and mode == 'damaged':
                        assert form.status == 500
                        print(kind, 'original edit failure reproduced')
                        continue
                    assert form.ok and form.json()['password_decrypted'] is False
                    assert not form.json()['datasource']['password']
                    rejected = saved_test()
                    assert not rejected['ok']
                    time.sleep(1)
                    if baseline:
                        assert failures() > before, 'Original did not reproduce database login rejection'
                        assert '解密' not in str(rejected)
                        print(kind, 'original missing credential guard reproduced')
                        continue
                    assert '解密' in str(rejected)
                    edit(iid)
                    page.evaluate('testDsConnInModal()')
                    assert '解密' in page.inner_text('#ds-save-msg')
                    page.evaluate('saveDatasource()')
                    assert stored() == invalid and failures() == before
                    page.fill('#ds-password', password)
                    action('testDsConnInModal', '/test-connection')
                    action('saveDatasource', '/' + iid, 'PUT')
                    assert stored() != invalid and saved_test()['ok']
                    print(kind, mode, 'blocked, preserved and recovered')
            finally:
                seed(current)
            assert saved_test()['ok']
        browser.close()


def run():
    if (not __debug__ or os.getenv('RUNNER_OS') != 'Windows'
            or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted'):
        raise SystemExit('Disposable hosted Windows only')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'build'))
    from release_pipeline import command, unpack
    from verify_windows_live import BASE, wait_for
    import urllib.request
    import urllib.error

    password = os.environ.pop('QA_LOGIN')
    os.environ.pop('QA_SQL', None)
    with tempfile.TemporaryDirectory(dir=os.environ['RUNNER_TEMP']) as folder:
        bundle = unpack(Path(sys.argv[1]), Path(folder) / 'client')
        cmd = command(bundle, 'windows-x86_64', 'web')
        env = os.environ.copy()
        for key in ('JAVA_HOME', 'PYTHONHOME', 'PYTHONPATH', 'CLASSPATH'):
            env.pop(key, None)
        env.update(DBPULSE_PORTABLE_HOME=str(bundle), PATH=os.environ['SystemRoot'] + r'\System32')
        subprocess.run(['pwsh', '-NoProfile', '-Command', '''
            $ErrorActionPreference = 'Stop'
            if (Get-NetFirewallProfile | Where-Object Enabled -ne True) { throw 'Firewall disabled' }
            Get-ChildItem -Recurse -Filter *.exe | ForEach-Object {
                New-NetFirewallRule -DisplayName "DBPulse SQL QA $($_.Name)" -Direction Outbound -Action Block -Program $_.FullName -RemoteAddress '0.0.0.0-126.255.255.255','128.0.0.0-255.255.255.255','::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff' | Out-Null
            }
        '''], cwd=bundle, check=True, timeout=120)
        with (Path(folder) / 'server.log').open('wb') as log:
            server = subprocess.Popen(cmd, cwd=bundle, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                def ready():
                    assert server.poll() is None
                    try:
                        with urllib.request.urlopen(BASE, timeout=3) as response:
                            return response.status < 500
                    except urllib.error.URLError:
                        return False

                wait_for(ready)
                verify(BASE, 51433, password, bundle / 'data/pro_data/instances.db',
                       os.environ['BUILD_RUN'] == '51818138268')
            finally:
                if server.poll() is None:
                    subprocess.run(['taskkill', '/PID', str(server.pid), '/T', '/F'], timeout=30)
                    server.wait(timeout=30)


if __name__ == '__main__':
    if os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted' or os.getenv('RUNNER_OS') != 'Windows':
        raise SystemExit('Hosted Windows only')
    # A foreground Linux process keeps the WSL VM and its localhost forwarding active.
    keepalive = subprocess.Popen(['wsl.exe', '-d', 'QA', '-u', 'root', '--exec',
                                  'docker', 'wait', 'dbpulse'], stdout=subprocess.DEVNULL)
    try:
        run()
        assert keepalive.poll() is None
    finally:
        keepalive.terminate()
        keepalive.wait(timeout=15)
