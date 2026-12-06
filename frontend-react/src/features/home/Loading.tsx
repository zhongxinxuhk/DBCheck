// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { ProCard } from '@ant-design/pro-components/card';
import { Col, Flex, Row, Segmented, Spin, Typography } from 'antd';
import type { ReactNode } from 'react';

export function ChartSkeleton() {
  return <div className="workbench-chart-skeleton" aria-hidden="true" />;
}

export function ChartLoadingOverlay({ children }: { children: ReactNode }) {
  return (
    <div className="workbench-chart-overlay workbench-chart-loading" role="status">
      <span className="workbench-loading-pill"><Spin size="small" />{children}</span>
    </div>
  );
}

export function ActivityPanels({ count, score, scoreSummary }: { count: ReactNode; score: ReactNode; scoreSummary?: ReactNode }) {
  return (
    <Row gutter={[24, 20]}>
      <Col xs={24} lg={12} className="workbench-chart">
        <Typography.Text strong>每日巡检次数</Typography.Text>
        <div className="workbench-chart-surface">{count}</div>
      </Col>
      <Col xs={24} lg={12} className="workbench-chart">
        <Flex align="center" gap={8} wrap>
          <Typography.Text strong>巡检健康评分</Typography.Text>
          {scoreSummary}
        </Flex>
        <div className="workbench-chart-surface">{score}</div>
      </Col>
    </Row>
  );
}

export const activityRanges = [30, 90, 365].map((value) => ({ value, label: `近 ${value} 天` }));

export function ActivityFallback({ canViewTrends }: { canViewTrends: boolean }) {
  return (
    <ProCard title="巡检活动趋势" className="workbench-activity" aria-busy="true" extra={
      <Flex align="center" wrap gap="small">
        <Segmented disabled value={30} options={activityRanges} />
        {canViewTrends && <Typography.Text disabled>按实例查看</Typography.Text>}
      </Flex>
    }>
      <div className="workbench-activity-body">
        <ActivityPanels count={<ChartSkeleton />} score={<ChartSkeleton />} />
      </div>
    </ProCard>
  );
}

export function BreakdownFallback() {
  return (
    <Row gutter={[16, 16]}>
      {['实例类型分布', '巡检次数分布'].map((title) => (
        <Col key={title} xs={24} lg={12} className="workbench-chart">
          <ProCard title={title} aria-busy="true">
            <div className="workbench-breakdown"><ChartSkeleton /></div>
          </ProCard>
        </Col>
      ))}
    </Row>
  );
}

export const liveChartTitles = ['吞吐', '连接数', '响应延迟', '宿主资源'] as const;

export function LiveMetricsFallback() {
  return (
    <ProCard title="实时监控" aria-busy="true">
      <Row gutter={[16, 16]}>
        {liveChartTitles.map((title) => (
          <Col xs={24} lg={12} key={title}>
            <section className="workbench-live-panel">
              <Typography.Text strong>{title}</Typography.Text>
              <div className="workbench-live-chart"><ChartSkeleton /></div>
            </section>
          </Col>
        ))}
      </Row>
    </ProCard>
  );
}
