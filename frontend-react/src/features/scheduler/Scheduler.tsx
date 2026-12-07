// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { EditOutlined, EllipsisOutlined, PlayCircleOutlined, PlusOutlined, ReloadOutlined, SearchOutlined } from '@ant-design/icons';
import { PageContainer } from '@ant-design/pro-components/layout';
import { Alert, App, Button, Card, Dropdown, Empty, Flex, Input, Pagination, Popconfirm, Segmented, Skeleton, Switch, Tag, Typography } from 'antd';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { workspaceRoutes } from '../../app/routes';

import { ApiError } from '../../api/client';
import { operationMessage, requestOperation, useManagementRows, writeOptions } from '../../api/management';
import { RequestError } from '../../app/RequestError';
import { legacyWorkspaceUrl } from '../../app/routes';
import JobEditor, { jobsPath, type Job } from './JobEditor';
import { scheduleLabel } from './schedule';

const legacyScheduler = legacyWorkspaceUrl + '#scheduler';
const shanghaiFormat: Intl.DateTimeFormatOptions = {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', weekday: 'short',
  hour: '2-digit', minute: '2-digit',
};
const shanghaiTime = new Intl.DateTimeFormat('zh-CN', shanghaiFormat);
const shanghaiTimeWithSeconds = new Intl.DateTimeFormat('zh-CN', { ...shanghaiFormat, second: '2-digit' });
const filters = ['全部任务', '自动启用', '自动停用', '执行中'] as const;
type Filter = typeof filters[number];
const pageSize = 8;
const executionStages: Record<string, string> = { queued: '等待执行', running: '正在巡检', finishing: '正在收尾' };

function sourceName(job: Job) {
  return job.db_info?.host || job.db_info?.label || job.db_info?.datasource_id || '未关联数据源';
}

function nextRunLabel(job: Job) {
  if (job.enabled === false) return '已停用';
  if (!job.running) return '等待调度';
  const timestamp = Date.parse(job.next_run_time ?? '');
  if (!Number.isFinite(timestamp)) return '暂无时间';
  return (timestamp % 60_000 === 0 ? shanghaiTime : shanghaiTimeWithSeconds).format(timestamp);
}

export default function Scheduler({ csrfToken, canWrite, admin, inspector, canViewReports }: {
  csrfToken: string;
  canWrite: boolean;
  admin: boolean;
  inspector: string;
  canViewReports: boolean;
}) {
  const { message, modal } = App.useApp();
  const { rows, error, loading, refresh } = useManagementRows<Job>(jobsPath, 'jobs', 5000);
  const [editor, setEditor] = useState<{ job?: Job; migrate?: boolean }>();
  const [busy, setBusy] = useState<string>();
  const [failure, setFailure] = useState<string>();
  const [filter, setFilter] = useState<Filter>('全部任务');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);

  async function act(key: string, path: string, method: string, success: string, payload?: object) {
    if (busy) return;
    setBusy(key);
    setFailure(undefined);
    try {
      const response = await requestOperation<{ ok: boolean; msg?: string }>(path, writeOptions(csrfToken, method, payload));
      void message.success(key.endsWith('/cancel') && response.msg ? response.msg : success);
      refresh();
    } catch (problem) {
      setFailure(operationMessage(problem, '操作失败，可刷新任务状态后重试。'));
    } finally {
      setBusy(undefined);
    }
  }

  const jobs = rows ?? [];
  const search = query.trim().toLowerCase();
  const filtered = jobs.filter((job) =>
    (filter !== '自动启用' || job.enabled !== false)
    && (filter !== '自动停用' || job.enabled === false)
    && (filter !== '执行中' || job.executing)
    && (!search || `${job.name} ${sourceName(job)}`.toLowerCase().includes(search)));
  const currentPage = Math.min(page, Math.max(1, Math.ceil(filtered.length / pageSize)));

  const forbidden = error instanceof ApiError && [401, 403].includes(error.status);
  const create = () => setEditor({});
  const reload = () => {
    modal.confirm({
      title: '重新读取本地调度配置？',
      content: '适用于手工修改过调度配置文件的情况。',
      okText: '重载配置',
      onOk: () => act('reload', '/api/scheduler/reload', 'POST', '定时配置已重载'),
    });
  };

  function renderJob(job: Job) {
    const path = `${jobsPath}/${encodeURIComponent(job.id)}`;
    const enabled = job.enabled !== false;
    const editable = Boolean(job.db_info?.datasource_id);
    const schedule = scheduleLabel(job.cron);

    return (
      <Card key={job.id} size="small" className="scheduler-job">
        <div className="scheduler-job-grid">
          <div className="scheduler-job-name">
            <Flex wrap align="center" gap={8}>
              {canWrite && editable ? <Button type="link" className="scheduler-edit-title" icon={<EditOutlined />}
                aria-label={`编辑 ${job.name}`} disabled={Boolean(busy) || job.executing}
                onClick={() => setEditor({ job })}>{job.name}</Button>
                : <Typography.Text strong>{job.name}</Typography.Text>}
              {job.executing && <Tag color="processing">{executionStages[job.executing_stage ?? ''] || '执行中'}</Tag>}
              {!editable && <Tag>内联连接</Tag>}
            </Flex>
            <Flex wrap gap={8}>
              <Typography.Text type="secondary">{sourceName(job)}</Typography.Text>
              {job.result_only && canViewReports && <Link to={{
                pathname: workspaceRoutes.reportCenter,
                search: job.db_info?.datasource_id ? new URLSearchParams({ source_id: job.db_info.datasource_id, mode: 'runs' }).toString() : '?mode=runs',
              }}>报告中心</Link>}
            </Flex>
          </div>
          <div>
            <Typography.Text className="scheduler-field-label" type="secondary">执行周期</Typography.Text>
            <Typography.Text>{schedule}</Typography.Text>
          </div>
          <div>
            <Typography.Text className="scheduler-field-label" type="secondary">下次运行（北京时间）</Typography.Text>
            <Typography.Text>{nextRunLabel(job)}</Typography.Text>
          </div>
          <Flex align="center" gap={8} className="scheduler-job-actions" wrap>
            {canWrite ? <>
              <Switch aria-label={`${job.name}自动巡检`} checked={enabled} loading={busy === path + '/toggle'}
                disabled={Boolean(busy)}
                onChange={(value) => void act(path + '/toggle', path + '/toggle', 'POST',
                  value ? '已启用自动巡检' : '已停用自动巡检，当前执行不受影响', { enabled: value })} />
              <Typography.Text type="secondary">自动巡检</Typography.Text>
              {job.executing ? (
                <Popconfirm key="cancel" title="中止本次巡检？" description="此操作也会停用自动巡检。"
                  okText="中止并停用" onConfirm={() => act(path + '/cancel', path + '/cancel', 'POST', '已请求中止')}>
                  <Button danger disabled={Boolean(busy)}>中止</Button>
                </Popconfirm>
              ) : (
                <Popconfirm key="run" title={`立即执行「${job.name}」？`} description="将手动运行一次，自动巡检状态保持当前设置。"
                  okText="运行一次" onConfirm={() => act(path + '/run', path + '/run', 'POST', '已发起巡检，可在任务列表查看执行状态')}>
                  <Button aria-label="运行一次" icon={<PlayCircleOutlined />} disabled={Boolean(busy)}>运行一次</Button>
                </Popconfirm>
              )}
              <Dropdown trigger={['click']} menu={{
                items: [
                  ...(!job.result_only ? [{ key: 'migrate', label: '迁移到结果入库', disabled: Boolean(busy) || job.executing }] : []),
                  ...(!editable ? [{ key: 'legacy', label: <a href={legacyScheduler}>维护内联连接</a> }] : []),
                  { key: 'delete', label: '删除任务', danger: true, disabled: Boolean(busy) || job.executing },
                ],
                onClick: ({ key }) => {
                  if (key === 'migrate') setEditor({ job, migrate: true });
                  if (key === 'delete') modal.confirm({
                    title: `删除「${job.name}」？`,
                    content: '删除后将移除此任务的周期配置。',
                    okText: '删除任务', okButtonProps: { danger: true },
                    onOk: () => act(path, path, 'DELETE', '任务已删除'),
                  });
                },
              }}>
                <Button aria-label={`${job.name}更多操作`} icon={<EllipsisOutlined />} />
              </Dropdown>
            </> : <Tag>{enabled ? '自动巡检已启用' : '自动巡检已停用'}</Tag>}
          </Flex>
        </div>
      </Card>
    );
  }

  return (
    <PageContainer title="定时巡检">
      {failure && <Alert className="management-feedback" type="error" showIcon title={failure} />}
      {error && rows && !forbidden && <Alert className="management-feedback" type="warning" showIcon
        title="同步失败，当前显示上次加载的任务" />}
      {error && (!rows || forbidden) ? <RequestError error={error} retry={refresh} /> : (
        <Flex vertical gap={16} aria-busy={loading}>
          <Flex align="center" justify="space-between" wrap gap={12}>
            <Input allowClear prefix={<SearchOutlined />} value={query} aria-label="搜索定时任务"
              placeholder="搜索任务或数据源" className="scheduler-search"
              onChange={(event) => { setQuery(event.target.value); setPage(1); }} />
            <Flex align="center" wrap gap={8}>
              <Button aria-label="刷新任务" title="刷新任务" icon={<ReloadOutlined />} loading={loading} onClick={refresh} />
              {admin && <Dropdown trigger={['click']} menu={{
                items: [{ key: 'reload', label: '重载本地配置', disabled: Boolean(busy) }],
                onClick: reload,
              }}>
                <Button aria-label="调度设置" title="调度设置" icon={<EllipsisOutlined />} />
              </Dropdown>}
              {canWrite && <Button type="primary" icon={<PlusOutlined />} disabled={Boolean(busy)} onClick={create}>新建任务</Button>}
            </Flex>
          </Flex>
          {jobs.length > 0 && <Segmented<Filter> className="scheduler-filters"
            value={filter} options={[...filters]} onChange={(value) => { setFilter(value); setPage(1); }} />}
          {!rows && loading ? <Card><Skeleton active /></Card> : filtered.length > 0 ? (
            <Flex vertical gap={10}>
              {filtered.slice((currentPage - 1) * pageSize, currentPage * pageSize).map(renderJob)}
              {filtered.length > pageSize && <Pagination current={currentPage} onChange={setPage}
                total={filtered.length} pageSize={pageSize} showSizeChanger={false} />}
            </Flex>
          ) : <Card><Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={jobs.length ? '没有符合条件的任务' : '暂无定时巡检任务'} /></Card>}
        </Flex>
      )}
      {editor && <JobEditor job={editor.job} migrate={editor.migrate} inspector={inspector} csrfToken={csrfToken} close={() => setEditor(undefined)}
        saved={(enabled) => {
          if (!editor.job) { setFilter('全部任务'); setQuery(''); setPage(1); }
          const creation = enabled === true ? '任务已创建，自动巡检已启用' : enabled === false
            ? '任务已创建，自动巡检已停用' : '任务已创建，可在列表查看自动巡检状态';
          void message.success(editor.migrate ? '任务已迁移到结果入库' : editor.job ? '修改已保存' : creation);
          setEditor(undefined);
          refresh();
        }} />}
    </PageContainer>
  );
}
