// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { ArrowRightOutlined, DesktopOutlined, RadarChartOutlined, SearchOutlined } from '@ant-design/icons';
import { ProCard } from '@ant-design/pro-components/card';
import { PageContainer } from '@ant-design/pro-components/layout';
import { Alert, Button, Col, Flex, Row, Skeleton, Statistic, Typography } from 'antd';
import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

import wordmark from '../../../../assets/web/dbpulse_logo_horizontal_light.png';
import { requestJson } from '../../api/client';
import { legacyWorkspaceUrl } from '../../app/routes';

interface Counts {
  datasource_total: number;
  inspection_total: number;
  baseline_total: number;
  rule_engine_total: number;
  scheduled_jobs: number;
}

interface WorkspaceItem {
  path: string;
  name: string;
  icon: ReactNode;
}

function Overview() {
  const [counts, setCounts] = useState<Partial<Counts>>();
  const [databaseTypes, setDatabaseTypes] = useState<number>();
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    Promise.allSettled([
      requestJson<{ success: boolean; stats?: Counts }>('/api/home_stats', options),
      requestJson<{ value: string }[]>('/api/db_types', options),
    ]).then(([overview, types]) => {
      if (controller.signal.aborted) return;
      setCounts(overview.status === 'fulfilled' && overview.value.success ? overview.value.stats : undefined);
      const databaseTypes = types.status === 'fulfilled' && Array.isArray(types.value) ? types.value : undefined;
      setDatabaseTypes(databaseTypes && new Set(databaseTypes.map(({ value }) => value.replace(/_jdbc$/, ''))).size);
      setLoading(false);
    });
    return () => controller.abort();
  }, [attempt]);

  const metrics = [
    { title: '已接入数据源', value: counts?.datasource_total },
    { title: '支持数据库类型', value: databaseTypes },
    { title: '累计巡检次数', value: counts?.inspection_total },
    { title: '基线数', value: counts?.baseline_total },
    { title: '规则数', value: counts?.rule_engine_total },
    { title: '定时巡检任务', value: counts?.scheduled_jobs },
  ];
  return (
    <Flex vertical gap="small">
      <Row gutter={[16, 16]}>
        {metrics.map(({ title, value }) => (
          <Col key={title} xs={12} md={8} xl={4}>
            <ProCard className="home-metric">
              <Skeleton loading={loading} active title={false} paragraph={{ rows: 1 }}>
                <Statistic title={title} value={value ?? '—'} />
              </Skeleton>
            </ProCard>
          </Col>
        ))}
      </Row>
      {!loading && metrics.some(({ value }) => value === undefined) && (
        <Alert type="info" showIcon title="部分概览数据暂不可用" action={
          <Button size="small" onClick={() => { setLoading(true); setAttempt((current) => current + 1); }}>重试</Button>
        } />
      )}
    </Flex>
  );
}

export default function Home({ routes, permissions }: {
  routes: WorkspaceItem[];
  permissions: ReadonlySet<string>;
}) {
  return (
    <PageContainer title="运维工作台">
      <Flex vertical gap={20}>
        <ProCard className="home-welcome">
          <Flex justify="space-between" align="center" gap="large" wrap>
            <div>
              <img className="home-wordmark" src={wordmark} alt="DBPulse" width="720" height="220" />
              <Typography.Title level={4} className="home-heading">数据库智能巡检系统</Typography.Title>
            </div>
            <Flex gap="small" wrap>
              {permissions.has('wizard') && (
                <Button type="primary" icon={<SearchOutlined />} href={legacyWorkspaceUrl + '#wizard'}>立即巡检</Button>
              )}
              {permissions.has('intelligence') && (
                <Button icon={<RadarChartOutlined />} href={legacyWorkspaceUrl + '#intelligence'}>智能诊断</Button>
              )}
              <Button icon={<DesktopOutlined />} href="/monitor-screen">监控大屏</Button>
            </Flex>
          </Flex>
        </ProCard>
        <Overview />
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
    </PageContainer>
  );
}
