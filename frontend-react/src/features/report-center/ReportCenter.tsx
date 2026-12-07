// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { PageContainer } from '@ant-design/pro-components/layout';
import { Alert, App, Button, Card, Descriptions, Empty, Flex, Input, Popconfirm, Select, Skeleton, Table, Tabs, Tag, Typography } from 'antd';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

import { useManagementRows, requestOperation, writeOptions } from '../../api/management';
import { RequestError } from '../../app/RequestError';
import { workspaceRoutes } from '../../app/routes';
import { GenerateReport } from './GenerateReport';
import { downloadUrl, loadReportInputs, reportError, reportsApi, reportStates, type Job, type Verification } from './reportApi';

const terminal = (job: Job) => job.state === 'published' || job.state === 'draft';
const generating = (job: Job) => job.state === 'queued' || job.state === 'generating';
const stateColors = { queued: 'default', generating: 'processing', published: 'success', draft: 'gold', failed: 'error' } as const;

function Records({ records, loading, canWrite, active, action }: {
  records: Job[]; loading: boolean; canWrite: boolean; active?: string;
  action: (job: Job, kind: 'retry' | 'publish') => Promise<void>;
}) {
  const [search, setSearch] = useState('');
  const needle = search.trim().toLowerCase();
  const filtered = records.filter((job) => [job.report_id, job.created_at, ...job.artifacts.map((item) => item.name)]
    .some((value) => value?.toLowerCase().includes(needle)));
  return <Card>
    <Flex vertical gap={12}>
      <Input.Search aria-label="搜索报告记录" placeholder="按报告编号、文件名或日期筛选"
        style={{ maxWidth: 360 }} value={search} onChange={(event) => setSearch(event.target.value)} allowClear />
      <Table rowKey="id" size="middle" dataSource={filtered} loading={loading} scroll={{ x: 780 }}
        pagination={{ pageSize: 8, showSizeChanger: false }}
        locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={search ? '没有匹配的报告' : '暂无报告记录'} /> }}
        columns={[
          { title: '报告与版本', key: 'report', render: (_, job) => <Flex vertical gap={2}>
            <Typography.Text copyable>{job.report_id}</Typography.Text>
            <Typography.Text type="secondary">第 {job.revision} 版 · {job.created_at ? new Date(job.created_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) : '—'}</Typography.Text>
          </Flex> },
          { title: '状态', key: 'state', width: 155, render: (_, job) => <Flex vertical align="start" gap={4}>
            <Tag color={stateColors[job.state]}>{reportStates[job.state]}</Tag>
            {job.error && <Typography.Text type="danger">{job.error}</Typography.Text>}
          </Flex> },
          { title: '文件与操作', key: 'actions', render: (_, job) => <Flex wrap gap={8}>
            {terminal(job) && <>
              <Button href={downloadUrl(job)} size="small">下载交付包</Button>
              {job.artifacts.map((artifact) => <Button type="link" href={downloadUrl(job, artifact)} size="small"
                key={artifact.artifact_id} style={{ whiteSpace: 'normal', height: 'auto', textAlign: 'left', maxWidth: '100%' }}>{artifact.name}</Button>)}
            </>}
            {canWrite && (job.state === 'failed' || (generating(job) && Date.now() - Date.parse(job.updated_at) > 20 * 60000))
              && <Button size="small" loading={active === job.id} onClick={() => void action(job, 'retry')}>重试生成</Button>}
            {canWrite && job.state === 'draft' && <Popconfirm title="确认签发此版本？" onConfirm={() => action(job, 'publish')}>
              <Button size="small" loading={active === job.id}>签发</Button>
            </Popconfirm>}
          </Flex> },
        ]} />
    </Flex>
  </Card>;
}

function VerifyReport({ records, csrfToken }: { records: Job[]; csrfToken: string }) {
  const [jobId, setJobId] = useState<string>();
  const [artifactId, setArtifactId] = useState<string>();
  const [file, setFile] = useState<File>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string>();
  const [result, setResult] = useState<Verification>();
  const available = records.filter(terminal);
  const job = available.find((entry) => entry.id === jobId);

  async function verify() {
    if (!job || !file || pending) return;
    setError(undefined);
    setResult(undefined);
    if (file.size > 8 * 1024 * 1024) {
      setError('在线校验支持 8 MB 以内的文件。');
      return;
    }
    setPending(true);
    const form = new FormData();
    form.set('job_id', job.id);
    form.set('file', file);
    if (artifactId) form.set('artifact_id', artifactId);
    try {
      setResult((await requestOperation<{ ok: boolean; result: Verification }>(
        reportsApi + '/verify', writeOptions(csrfToken, 'POST', form),
      )).result);
    } catch (failure) {
      setError(reportError(failure, '校验失败，请重试。'));
    } finally {
      setPending(false);
    }
  }

  const show = (value: unknown) => value == null ? '—' : typeof value === 'object' ? JSON.stringify(value) : String(value);
  return <Card title="校验收到的报告">
    <Flex vertical gap={14}>
      {!available.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无可用于对照的报告" />}
      <Select aria-label="对照报告" placeholder="选择归档报告" value={jobId} disabled={pending}
        options={available.map((entry) => ({ value: entry.id, label: entry.report_id + ' · 第 ' + entry.revision + ' 版' }))}
        onChange={(value) => { setJobId(value); setArtifactId(undefined); setResult(undefined); }} />
      <Select aria-label="对照原件" placeholder="自动识别水印或交付包" allowClear value={artifactId} disabled={!job || pending}
        options={job?.artifacts.map((item) => ({ value: item.artifact_id, label: item.name }))}
        onChange={(value) => { setArtifactId(value); setResult(undefined); }} />
      <label>待校验文件<Input type="file" accept=".xlsx,.docx,.zip" disabled={pending} onChange={(event) => {
        setFile(event.target.files?.[0]); setResult(undefined);
      }} /></label>
      <Flex><Button type="primary" disabled={!job || !file} loading={pending} onClick={() => void verify()}>开始校验</Button></Flex>
      {error && <Alert type="error" showIcon title={error} />}
      {result && <>
        <Alert type={result.matches_original ? 'success' : 'info'} title={result.message} description={result.diff_reason} showIcon />
        <Descriptions size="small" bordered column={1} items={
          [
            ['原件匹配', result.matches_original], ['签名有效', result.signature_valid],
            ['水印匹配', result.watermark_matches], ['差异数', result.total], ['SHA-256', result.sha256],
          ].map(([label, value]) => ({ label: String(label), children: value == null ? '—' : typeof value === 'boolean' ? value ? '是' : '否' : String(value) }))
        } />
        {Boolean(result.differences?.length) && <Table size="small" dataSource={result.differences}
          pagination={{ pageSize: 8 }} rowKey="位置" columns={[
            { title: '位置', dataIndex: '位置' }, { title: '归档值', dataIndex: '原值', render: show },
            { title: '待校验值', dataIndex: '当前值', render: show },
          ]} />}
      </>}
    </Flex>
  </Card>;
}

function ReportInputs({ query, csrfToken, created }: { query: string; csrfToken: string; created: (job: Job) => void }) {
  const [inputs, setInputs] = useState<Awaited<ReturnType<typeof loadReportInputs>>>();
  const [error, setError] = useState<Error>();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    loadReportInputs(query, controller.signal).then((data) => {
      if (!controller.signal.aborted) setInputs(data);
    }).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure);
    });
    return () => controller.abort();
  }, [query, attempt]);
  if (error) return <RequestError error={error} retry={() => { setError(undefined); setAttempt((value) => value + 1); }} />;
  if (!inputs) return <Card aria-busy="true"><Skeleton active paragraph={{ rows: 5 }} /></Card>;
  return <GenerateReport inputs={inputs} csrfToken={csrfToken} created={created} />;
}

export default function ReportCenter({ csrfToken, canWrite }: { csrfToken: string; canWrite: boolean }) {
  const { message } = App.useApp();
  const { search } = useLocation();
  const navigate = useNavigate();
  const [tab, setTab] = useState(canWrite ? 'generate' : 'records');
  const [active, setActive] = useState<string>();
  const [actionError, setActionError] = useState<string>();
  const { rows, loading, error, refresh } = useManagementRows<Job>(reportsApi + '/jobs', 'jobs');
  const jobs = rows ?? [];
  const hasPending = jobs.some(generating);

  useEffect(() => {
    if (!hasPending || loading || error) return;
    const timer = setTimeout(refresh, 3500);
    return () => clearTimeout(timer);
  }, [hasPending, loading, error, refresh]);

  useEffect(() => { if (search && canWrite) setTab('generate'); }, [search, canWrite]);

  function created(job: Job) {
    void message.success(generating(job) ? '报告任务已提交' : reportStates[job.state]);
    refresh();
    setTab('records');
  }

  async function action(job: Job, kind: 'retry' | 'publish') {
    if (active) return;
    setActive(job.id);
    setActionError(undefined);
    try {
      const response = await requestOperation<{ ok: boolean; job: Job }>(
        reportsApi + '/jobs/' + encodeURIComponent(job.id) + '/' + kind,
        writeOptions(csrfToken, 'POST', kind === 'publish' ? { version: job.version } : {}),
      );
      created(response.job);
    } catch (failure) {
      setActionError(reportError(failure, '操作失败，请重试。'));
    } finally {
      setActive(undefined);
    }
  }

  const records = error && !rows ? <RequestError error={error} retry={refresh} /> : <Flex vertical gap={12}>
    {error && <Alert type="warning" showIcon title="刷新失败，当前显示上次加载的报告。" action={<Button onClick={refresh}>重试</Button>} />}
    {actionError && <Alert type="error" title={actionError} showIcon />}
    <Records records={jobs} loading={loading} canWrite={canWrite} active={active} action={action} />
  </Flex>;

  return <PageContainer title="报告中心" extra={[
    <Button key="legacy" href="/reports/center">事件资料与报告修订</Button>,
    ...(search ? [<Button key="clear" onClick={() => { navigate(workspaceRoutes.reportCenter); setTab('generate'); }}>清除预选范围</Button>] : []),
    ...(tab === 'records' ? [<Button key="refresh" loading={loading} onClick={refresh}>刷新记录</Button>] : []),
  ]}>
    <Tabs activeKey={tab} onChange={setTab} items={[
      ...(canWrite ? [{ key: 'generate', label: '生成与导出', children: <ReportInputs key={search} query={search} csrfToken={csrfToken} created={created} /> }] : []),
      { key: 'records', label: '报告记录', children: records },
      ...(canWrite ? [{ key: 'verify', label: '报告校验', children: <VerifyReport records={jobs} csrfToken={csrfToken} /> }] : []),
    ]} />
  </PageContainer>;
}
