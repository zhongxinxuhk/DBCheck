// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { ArrowRightOutlined } from '@ant-design/icons';
import { ProCard } from '@ant-design/pro-components/card';
import { Alert, Button, Col, Flex, Row, Statistic } from 'antd';
import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

import { requestJson } from '../../api/client';
import { ActivityFallback, BreakdownFallback } from './Loading';

const Breakdown = lazy(() => import('./Breakdown'));
const InspectionActivity = lazy(() => import('./InspectionActivity'));

interface Counts {
  datasource_total: number;
  inspection_total: number;
  baseline_total: number;
  rule_engine_total: number;
  scheduled_jobs: number;
  inspection_by_db?: Record<string, number>;
}

interface WorkspaceItem {
  path: string;
  name: string;
  icon: ReactNode;
}

function useOverview() {
  const [counts, setCounts] = useState<Partial<Counts>>();
  const [types, setTypes] = useState<{ value: string; label: string }[]>();
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    Promise.allSettled([
      requestJson<{ success: boolean; stats?: Counts }>('/api/home_stats', options),
      requestJson<{ value: string; label: string }[]>('/api/db_types', options),
    ]).then(([overview, types]) => {
      if (controller.signal.aborted) return;
      setCounts(overview.status === 'fulfilled' && overview.value.success ? overview.value.stats : undefined);
      setTypes(types.status === 'fulfilled' && Array.isArray(types.value) ? types.value : undefined);
      setLoading(false);
    });
    return () => controller.abort();
  }, [attempt]);

  const databaseTypes = types && new Set(types.map(({ value }) => value.replace(/_jdbc$/, ''))).size;
  const metrics = [
    { title: '已接入数据源', value: counts?.datasource_total },
    { title: '支持数据库类型', value: databaseTypes },
    { title: '累计巡检次数', value: counts?.inspection_total },
    { title: '基线数', value: counts?.baseline_total },
    { title: '规则数', value: counts?.rule_engine_total },
    { title: '定时巡检任务', value: counts?.scheduled_jobs },
  ];
  const retry = () => {
    setLoading(true);
    setAttempt((current) => current + 1);
  };
  return { counts, types, metrics, loading, retry };
}

export default function Home({ routes, canViewTrends }: { routes: WorkspaceItem[]; canViewTrends: boolean }) {
  const { counts, types, metrics, loading, retry } = useOverview();
  return (
    <Flex vertical gap={20} className="workbench-home">
      <Row gutter={[16, 16]}>
        {metrics.map(({ title, value }) => (
          <Col key={title} xs={12} md={8} xl={4}>
            <ProCard className="home-metric">
              <Statistic title={title} value={value ?? '—'} loading={loading && value === undefined}
                aria-busy={loading && value === undefined}
                classNames={{ content: 'workbench-reveal' }} />
            </ProCard>
          </Col>
        ))}
      </Row>
      {!loading && metrics.some(({ value }) => value === undefined) && (
        <Alert type="info" showIcon title="部分概览数据暂不可用" action={
          <Button size="small" onClick={retry}>重试</Button>
        } />
      )}
      <Suspense fallback={<ActivityFallback canViewTrends={canViewTrends} />}>
        <InspectionActivity canViewTrends={canViewTrends} />
      </Suspense>
      <Suspense fallback={<BreakdownFallback />}>
        <Breakdown types={types ?? []} inspections={counts?.inspection_by_db}
          loading={loading} retryOverview={retry} />
      </Suspense>
      <Row gutter={[16, 16]}>
        {routes.map(({ path, name, icon }) => (
          <Col key={path} xs={24} md={12} xl={8}>
            <ProCard className="home-entry" title={
              <Flex align="center" gap="small"><span className="home-entry-icon">{icon}</span>{name}</Flex>
            } extra={<Link to={path} aria-label={`打开${name}`}><ArrowRightOutlined /></Link>} />
          </Col>
        ))}
      </Row>
    </Flex>
  );
}
