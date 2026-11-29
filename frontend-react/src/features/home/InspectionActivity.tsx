// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import Column from '@ant-design/plots/es/components/column';
import Line from '@ant-design/plots/es/components/line';
import { ProCard } from '@ant-design/pro-components/card';
import { Alert, Button, Col, Empty, Flex, Row, Segmented, Skeleton, Typography } from 'antd';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { requestJson } from '../../api/client';
import { workspaceRoutes } from '../../app/routes';

interface Day {
  date: string;
  count: number;
  avg_score?: number | null;
  min_score?: number | null;
}

interface Calendar {
  ok: boolean;
  until: string;
  items: Day[];
  error_code?: string;
}

function dailySeries(calendar: Calendar, days: number) {
  const rows = new Map(calendar.items.map((row) => [row.date, row]));
  const end = Date.parse(calendar.until + 'T00:00:00Z');
  return Array.from({ length: days }, (_, index) => {
    const date = new Date(end - (days - index - 1) * 86_400_000).toISOString().slice(0, 10);
    return rows.get(date) ?? { date, count: 0 };
  });
}

const dateAxis = {
  title: false,
  labelAutoHide: true,
  labelAutoRotate: false,
  labelFormatter: (date: string) => date.slice(5),
  tickFilter: (_date: string, index: number, ticks: string[]) => index % Math.ceil(ticks.length / 6) === 0,
};
const scoreSeries = [
  { metric: 'avg_score', label: '平均评分' },
  { metric: 'min_score', label: '最低评分' },
] as const;

export default function InspectionActivity({ canViewTrends }: { canViewTrends: boolean }) {
  const [days, setDays] = useState(30);
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ calendar?: Calendar; error?: string }>();

  useEffect(() => {
    const controller = new AbortController();
    requestJson<Calendar>(`/api/home/inspection_calendar?days=${days}`, { signal: controller.signal })
      .then((calendar) => {
        if (controller.signal.aborted) return;
        if (calendar.ok && Array.isArray(calendar.items) && Number.isFinite(Date.parse(calendar.until + 'T00:00:00Z'))) {
          setResult({ calendar });
          return;
        }
        setResult({ error: calendar.error_code === 'SCORE_HISTORY_UNAVAILABLE'
          ? '巡检评分历史暂不可用' : '无法读取巡检趋势' });
      })
      .catch(() => {
        if (!controller.signal.aborted) setResult({ error: '无法读取巡检趋势' });
      });
    return () => controller.abort();
  }, [days, attempt]);

  const calendar = result?.calendar;
  const data = calendar ? dailySeries(calendar, days) : [];
  const hasActivity = data.some(({ count }) => count > 0);
  const scores = data.flatMap((row) => scoreSeries.map(({ metric, label }) => ({
    date: row.date,
    kind: label,
    score: typeof row[metric] === 'number' && Number.isFinite(row[metric]) ? row[metric] : null,
  })));

  return (
    <ProCard title="巡检活动趋势" extra={
      <Flex align="center" wrap gap="small">
        <Segmented value={days} options={[30, 90, 365].map((value) => ({ value, label: `近 ${value} 天` }))}
          onChange={(value) => { setResult(undefined); setDays(value); }} />
        {canViewTrends && <Link to={workspaceRoutes.trends}>按实例查看</Link>}
      </Flex>
    }>
      {!result ? <Skeleton active /> : result.error ? (
        <Alert type="warning" showIcon title={result.error} action={<Button size="small"
          onClick={() => { setResult(undefined); setAttempt((value) => value + 1); }}>重试</Button>} />
      ) : !hasActivity ? <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="所选时段暂无巡检记录" /> : (
        <Row gutter={[24, 20]}>
          <Col xs={24} lg={12} className="workbench-chart">
            <Typography.Text strong>每日巡检次数</Typography.Text>
            <Column height={240} autoFit data={data} xField="date" yField="count"
              axis={{ x: dateAxis, y: { title: false, tickFilter: (tick: number) => Number.isInteger(tick) } }}
              tooltip={{ items: [{ channel: 'y', name: '巡检次数' }] }}
              style={{ fill: '#1677ff' }} />
          </Col>
          <Col xs={24} lg={12} className="workbench-chart">
            <Typography.Text strong>巡检健康评分</Typography.Text>
            {scores.some(({ score }) => score !== null) ? (
              <Line height={240} autoFit data={scores} xField="date" yField="score" colorField="kind"
                scale={{ x: { type: 'point' }, y: { domain: [0, 100] } }}
                axis={{ x: dateAxis, y: { title: false } }}
                point={{ shapeField: 'circle', sizeField: 2 }} />
            ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="所选时段暂无健康评分" />}
          </Col>
        </Row>
      )}
    </ProCard>
  );
}
