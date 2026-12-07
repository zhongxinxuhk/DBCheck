// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import { PageContainer } from '@ant-design/pro-components/layout';
import { ProTable, type ProColumns } from '@ant-design/pro-components/table';
import { Alert, App, Button, Flex, Popconfirm, Tag, Typography } from 'antd';
import { useState } from 'react';

import { ApiError } from '../../api/client';
import { operationMessage, requestOperation, useManagementRows, writeOptions } from '../../api/management';
import { RequestError } from '../../app/RequestError';
import { legacyWorkspaceUrl } from '../../app/routes';
import JobEditor, { cronFields, jobsPath, type Job } from './JobEditor';

const legacyScheduler = legacyWorkspaceUrl + '#scheduler';

export default function Scheduler({ csrfToken, canWrite, admin, inspector }: {
  csrfToken: string;
  canWrite: boolean;
  admin: boolean;
  inspector: string;
}) {
  const { message } = App.useApp();
  const { rows, error, loading, refresh } = useManagementRows<Job>(jobsPath, 'jobs', 5000);
  const [editor, setEditor] = useState<{ job?: Job }>();
  const [busy, setBusy] = useState<string>();
  const [failure, setFailure] = useState<string>();

  async function act(key: string, path: string, method: string, success: string, payload?: object) {
    if (busy) return;
    setBusy(key);
    setFailure(undefined);
    try {
      await requestOperation(path, writeOptions(csrfToken, method, payload));
      void message.success(success);
      refresh();
    } catch (problem) {
      setFailure(operationMessage(problem, '操作失败，可刷新任务状态后重试。'));
    } finally {
      setBusy(undefined);
    }
  }

  const columns: ProColumns<Job>[] = [
    { title: '任务名称', dataIndex: 'name', ellipsis: true },
    {
      title: '数据源',
      render: (_, job) => job.db_info?.host || job.db_info?.label || job.db_info?.datasource_id || '—',
    },
    {
      title: '执行周期',
      render: (_, { cron }) => cron?.expression
        ? <Typography.Text code>{cron.expression}</Typography.Text>
        : cronFields.flatMap(([key, label]) => cron?.[key] != null ? [`${label} ${cron[key]}`] : []).join(' · ') || '—',
    },
    { title: '巡检人员', dataIndex: 'inspector_name', renderText: (value) => value || '—' },
    {
      title: '状态',
      render: (_, job) => (
        <Flex wrap gap={4}>
          <Tag color={job.running ? 'success' : 'default'}>
            {job.running ? '已调度' : job.enabled ? '未调度' : '已停用'}
          </Tag>
          {job.executing && <Tag color="processing">{job.executing_stage || '执行中'}</Tag>}
        </Flex>
      ),
    },
  ];

  if (canWrite) columns.push({
    title: '操作',
    valueType: 'option',
    render: (_, job) => {
      const path = `${jobsPath}/${encodeURIComponent(job.id)}`;
      const enabled = job.enabled !== false;
      return (
        <Flex wrap gap={4}>
          {job.db_info?.datasource_id
            ? <Button size="small" type="link" disabled={Boolean(busy) || job.executing}
                onClick={() => setEditor({ job })}>编辑</Button>
            : <Button size="small" type="link" href={legacyScheduler}>旧版配置</Button>}
          <Button size="small" type="link" aria-label={enabled ? '停用' : '启用'} loading={busy === path + '/toggle'} disabled={Boolean(busy)}
            onClick={() => void act(path + '/toggle', path + '/toggle', 'POST',
              enabled ? '任务已停用' : '任务已启用', { enabled: !enabled })}>{enabled ? '停用' : '启用'}</Button>
          {job.executing ? (
            <Popconfirm title="中止当前巡检并停用任务？" onConfirm={() => act(path + '/cancel', path + '/cancel', 'POST', '已请求中止')}>
              <Button size="small" type="link" danger disabled={Boolean(busy)}>中止</Button>
            </Popconfirm>
          ) : (
            <Popconfirm title="立即执行此巡检任务？" onConfirm={() => act(path + '/run', path + '/run', 'POST', '已提交巡检任务')}>
              <Button size="small" type="link" disabled={Boolean(busy)}>立即执行</Button>
            </Popconfirm>
          )}
          <Popconfirm title="删除此定时任务？" onConfirm={() => act(path, path, 'DELETE', '任务已删除')}>
            <Button size="small" type="link" danger disabled={Boolean(busy) || job.executing}>删除</Button>
          </Popconfirm>
        </Flex>
      );
    },
  });

  return (
    <PageContainer title="定时巡检">
      {failure && <Alert className="management-feedback" type="error" showIcon title={failure} />}
      {error && rows && <Alert className="management-feedback" type="warning" showIcon
        title="同步失败，当前显示上次加载的任务" />}
      {error && (!rows || (error instanceof ApiError && [401, 403].includes(error.status)))
        ? <RequestError error={error} retry={refresh} />
        : <ProTable<Job> className="management-table" rowKey="id" columns={columns} dataSource={rows ?? []} loading={loading}
          search={false} options={false} scroll={{ x: 860 }}
          locale={{ emptyText: '暂无定时巡检任务' }} pagination={{ pageSize: 10, hideOnSinglePage: true }}
          toolBarRender={() => [
            <Button key="refresh" icon={<ReloadOutlined />} onClick={refresh}>刷新</Button>,
            admin && <Popconfirm key="reload" title="从本地配置文件重载定时任务？"
              onConfirm={() => act('reload', '/api/scheduler/reload', 'POST', '定时配置已重载')}>
              <Button loading={busy === 'reload'} disabled={Boolean(busy)}>重载配置</Button>
            </Popconfirm>,
            canWrite && <Button key="add" type="primary" icon={<PlusOutlined />} disabled={Boolean(busy)}
              onClick={() => setEditor({})}>新建任务</Button>,
          ]} />}
      {editor && <JobEditor job={editor.job} inspector={inspector} csrfToken={csrfToken} close={() => setEditor(undefined)}
        saved={() => { setEditor(undefined); void message.success('任务已保存'); refresh(); }} />}
    </PageContainer>
  );
}
