// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { ProCard } from '@ant-design/pro-components/card';
import { Alert, Button, Col, Empty, Flex, Row, Skeleton, Statistic, Tag, Typography } from 'antd';
import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

import { requestJson } from '../../api/client';
import { workspaceRoutes } from '../../app/routes';

interface Job {
  id: string;
  name?: string;
  enabled?: boolean;
  running?: boolean;
  executing?: boolean;
}

interface Document {
  db_type?: string;
  chunk_count?: number;
}

function SummaryCard<T>({ title, to, field, endpoint, children }: {
  title: string;
  to: string;
  endpoint: string;
  field: string;
  children: (rows: T[]) => ReactNode;
}) {
  const [rows, setRows] = useState<T[]>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    requestJson<{ ok: boolean } & Record<string, unknown>>(endpoint, { signal: controller.signal })
      .then((response) => {
        const data = response[field];
        if (!response.ok || !Array.isArray(data)) throw new Error();
        if (!controller.signal.aborted) setRows(data);
      }).catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [endpoint, field, attempt]);

  return (
    <ProCard title={title} className="home-metric" extra={<Link to={to}>查看详情</Link>}>
      {rows ? <div className="workbench-reveal">{children(rows)}</div> : failed ? (
        <Alert type="warning" showIcon title={`${title}统计暂不可用`} action={
          <Button size="small" onClick={() => { setFailed(false); setAttempt((value) => value + 1); }}>重试</Button>
        } />
      ) : <Skeleton active title={false} paragraph={{ rows: 3 }} aria-busy="true" />}
    </ProCard>
  );
}

export default function ServiceOverview({ scheduler, knowledge }: { scheduler: boolean; knowledge: boolean }) {
  if (!scheduler && !knowledge) return null;
  const span = scheduler && knowledge ? 12 : 24;
  return (
    <Row gutter={[16, 16]}>
      {scheduler && <Col xs={24} lg={span}>
        <SummaryCard<Job> title="定时巡检" to={workspaceRoutes.scheduler} endpoint="/api/scheduler/jobs" field="jobs">
          {(jobs) => {
            const executing = jobs.filter((job) => job.executing);
            const scheduled = jobs.filter((job) => job.running);
            return <>
              <Row gutter={[12, 8]}>
                <Col span={8}><Statistic title="任务总数" value={jobs.length} /></Col>
                <Col span={8}><Statistic title="已调度" value={scheduled.length} /></Col>
                <Col span={8}><Statistic title="执行中" value={executing.length} /></Col>
              </Row>
              {jobs.length ? (
                <div className="workbench-service-list">
                  {[...jobs].sort((a, b) => Number(Boolean(b.executing)) - Number(Boolean(a.executing))
                    || Number(Boolean(b.running)) - Number(Boolean(a.running))).slice(0, 3).map((job) => (
                    <Flex align="center" justify="space-between" gap="small" key={job.id}>
                      <Typography.Text ellipsis={{ tooltip: job.name }}>{job.name || '定时巡检'}</Typography.Text>
                      <Tag color={job.executing ? 'processing' : job.running ? 'success' : 'default'}>
                        {job.executing ? '执行中' : job.running ? '已调度' : job.enabled ? '未调度' : '已停用'}
                      </Tag>
                    </Flex>
                  ))}
                </div>
              ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无定时巡检任务" />}
            </>;
          }}
        </SummaryCard>
      </Col>}
      {knowledge && <Col xs={24} lg={span}>
        <SummaryCard<Document> title="知识库" to={workspaceRoutes.library} endpoint="/api/rag/documents" field="documents">
          {(docs) => {
            const chunks = docs.reduce((total, doc) => total + (doc.chunk_count ?? 0), 0);
            const sources = new Map<string, number>();
            for (const doc of docs) {
              const type = doc.db_type?.trim().toLowerCase().replace(/_jdbc$/, '');
              if (type && type !== 'general') sources.set(type, (sources.get(type) ?? 0) + 1);
            }
            return <>
              <Row gutter={[12, 8]}>
                <Col span={8}><Statistic title="有效文档" value={docs.length} /></Col>
                <Col span={8}><Statistic title="知识分块" value={chunks} /></Col>
                <Col span={8}><Statistic title="覆盖库型" value={sources.size} /></Col>
              </Row>
              {sources.size > 0 && <Flex gap={6} wrap className="workbench-service-list">
                {[...sources].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([type, count]) => (
                  <Tag key={type}>{type.toUpperCase()} · {count}</Tag>
                ))}
              </Flex>}
              {!docs.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无有效文档" />}
            </>;
          }}
        </SummaryCard>
      </Col>}
    </Row>
  );
}
