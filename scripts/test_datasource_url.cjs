// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const template = fs.readFileSync(path.join(__dirname, '../web_templates/index.html'), 'utf8');
const start = template.indexOf('function parseDatasourceUrl(');
const end = template.indexOf('function applyDatasourceUrl()', start);
assert.ok(start >= 0 && end > start);
const parse = vm.runInNewContext(template.slice(start, end) + '\nparseDatasourceUrl', {URL});
const types = [
  'mysql', 'mariadb', 'tdsqlc_mysql', 'tidb', 'oceanbase', 'pg', 'hgdb', 'halodb',
  'ivorysql', 'kingbase', 'uxdb', 'vastbase', 'dm', 'oracle', 'oracle_jdbc', 'db2',
  'gbase', 'gbase8a', 'yashandb', 'sqlserver', 'sqlserver_jdbc', 'clickhouse',
  'redis', 'redis-cluster', 'mongodb'
];
for (const type of types) {
  const data = parse(type + '://user:p%40ss@db.example', type, 1234);
  assert.equal(data.host, 'db.example');
  assert.equal(data.port, 1234);
  assert.equal(data.user, 'user');
  assert.equal(data.password, 'p@ss');
}
assert.equal(parse('jdbc:yasdb://db:1688/', 'yashandb').port, 1688);
const sql = parse('jdbc:sqlserver://db:1433;databaseName=demo;encrypt=true;trustServerCertificate=false;', 'sqlserver_jdbc');
assert.equal(sql.database, 'demo');
assert.equal(sql.encrypt, true);
assert.equal(sql['trust-server-cert'], false);
assert.equal(parse('jdbc:oracle:thin:@db:1521:XE', 'oracle')['use-sid'], true);
assert.equal(parse('jdbc:oracle:thin:@//db:1521/pdb', 'oracle_jdbc')['service-name'], 'pdb');
assert.equal(parse('jdbc:gbasedbt-sqli://db:9088/demo:GBASEDBTSERVER=server;', 'gbase')['gbase-server'], 'server');
assert.equal(parse('jdbc:opengauss://db:5432/demo', 'vastbase').database, 'demo');
assert.equal(parse('postgresql://[::1]:5432/demo', 'pg').host, '::1');
assert.equal(parse('mongodb://db:27017/demo?authSource=admin&tls=true', 'mongodb').tls, true);
assert.throws(() => parse('redis://db:6379/1', 'redis-cluster'));
assert.equal(parse('redis://db:6379/0', 'redis-cluster').database, undefined);
assert.equal(parse('redis://db:6379/0', 'redis-cluster')['redis-seed-nodes'], 'db:6379');
for (const raw of ['mysql://host', 'sqlserver://db:0', 'sqlserver://db:65536',
  'sqlserver://db;encrypt=maybe', 'sqlserver://db;unknown=value', 'sqlserver://db;user=a;user=b',
  'sqlserver://a,b', 'sqlserver://a/%3Buser=x', 'sqlserver://user:%00@db']) {
  assert.throws(() => parse(raw, 'sqlserver', 1433));
}
console.log('Data source URL checks passed for ' + types.length + ' types');
