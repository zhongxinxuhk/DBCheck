// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import Column from '@ant-design/plots/es/components/column';
import Line from '@ant-design/plots/es/components/line';
import { ProCard } from '@ant-design/pro-components/card';
import { Alert, Button, Empty, Flex, Segmented, Tag } from 'antd';
import { memo, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { requestJson } from '../../api/client';
import { workspaceRoutes } from '../../app/routes';
import { chartColors } from '../chartColors';
import { activityRanges, ActivityPanels, ChartLoadingOverlay, ChartSkeleton } from './Loading';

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
  { metric: 'avg_score', label: '平均评分', color: chartColors.blue },
  { metric: 'min_score', label: '最低评分', color: chartColors.orange },
] as const;

const ActivityCharts = memo(function ActivityCharts({ calendar, days }: { calendar: Calendar; days: number }) {
  const data = dailySeries(calendar, days);
  const scores = data.flatMap((row) => scoreSeries.map(({ metric, label }) => ({
    date: row.date,
    kind: label,
    score: typeof row[metric] === 'number' && Number.isFinite(row[metric]) ? row[metric] : null,
  })));
  if (!data.some(({ count }) => count > 0)) {
    return <div className="workbench-panel-state"><Empty image={Empty.PRESENTED_IMAGE_SIMPLE}
      description="所选时段暂无巡检记录" /></div>;
  }

  const scored = data.filter(({ avg_score, count }) => Number.isFinite(avg_score) && count > 0);
  const minimums = data.flatMap(({ min_score }) => typeof min_score === 'number' && Number.isFinite(min_score) ? [min_score] : []);
  const total = scored.reduce((sum, { count }) => sum + count, 0);
  const average = total ? scored.reduce((sum, { count, avg_score }) => sum + count * (avg_score ?? 0), 0) / total : null;
  return <ActivityPanels
    scoreSummary={<>
      {average !== null && <Tag color={chartColors.blue}>平均 {average.toFixed(1)}</Tag>}
      {minimums.length > 0 && <Tag color={chartColors.orange}>最低 {Math.min(...minimums).toFixed(1)}</Tag>}
    </>}
    count={
      <Column height={240} autoFit animate={false} data={data} xField="date" yField="count"
        axis={{ x: dateAxis, y: { title: false, tickFilter: (tick: number) => Number.isInteger(tick) } }}
        tooltip={{ items: [{ channel: 'y', name: '巡检次数' }] }}
        style={{ fill: chartColors.cyan, radiusTopLeft: 3, radiusTopRight: 3 }} />
    }
    score={scores.some(({ score }) => score !== null) ? (
      <Line height={240} autoFit animate={false} data={scores} xField="date" yField="score" colorField="kind"
        scale={{
          x: { type: 'point' },
          y: { domain: [0, 100] },
          color: { domain: scoreSeries.map(({ label }) => label), range: scoreSeries.map(({ color }) => color) },
        }}
        axis={{ x: dateAxis, y: { title: false } }}
        point={{ shapeField: 'circle', sizeField: 2 }} />
    ) : (
      <div className="workbench-panel-state"><Empty image={Empty.PRESENTED_IMAGE_SIMPLE}
        description="所选时段暂无健康评分" /></div>
    )}
  />;
});

export default function InspectionActivity({ canViewTrends }: { canViewTrends: boolean }) {
  const [days, setDays] = useState(30);
  const [attempt, setAttempt] = useState(0);
  const [snapshot, setSnapshot] = useState<{ calendar: Calendar; days: number }>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string>();

  useEffect(() => {
    const controller = new AbortController();
    requestJson<Calendar>(`/api/home/inspection_calendar?days=${days}`, { signal: controller.signal })
      .then((calendar) => {
        if (controller.signal.aborted) return;
        if (calendar.ok && Array.isArray(calendar.items) && Number.isFinite(Date.parse(calendar.until + 'T00:00:00Z'))) {
          setSnapshot({ calendar, days });
          return;
        }
        setError(calendar.error_code === 'SCORE_HISTORY_UNAVAILABLE' ? '巡检评分历史暂不可用' : '无法读取巡检趋势');
      })
      .catch(() => {
        if (!controller.signal.aborted) setError('无法读取巡检趋势');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [days, attempt]);

  function startLoading() {
    setError(undefined);
    setLoading(true);
  }

  return (
    <ProCard className="workbench-activity" title="巡检活动趋势" extra={
      <Flex align="center" wrap gap="small">
        <Segmented value={days} options={activityRanges}
          onChange={(value) => {
            startLoading();
            setDays(value);
          }} />
        {canViewTrends && <Link to={workspaceRoutes.trends}>按实例查看</Link>}
      </Flex>
    }>
      <div className="workbench-activity-body" aria-busy={loading}>
        {snapshot ? (
          <div className="workbench-reveal" inert={loading || Boolean(error)}>
            <ActivityCharts calendar={snapshot.calendar} days={snapshot.days} />
          </div>
        ) : (
          loading && <ActivityPanels count={<ChartSkeleton />} score={<ChartSkeleton />} />
        )}
        {loading && snapshot && <ChartLoadingOverlay>正在加载近 {days} 天数据</ChartLoadingOverlay>}
        {error && <div className="workbench-chart-overlay">
          <Alert type="warning" showIcon title={error}
            description={snapshot && `当前保留近 ${snapshot.days} 天的结果`}
            action={<Button size="small" onClick={() => {
              startLoading();
              setAttempt((value) => value + 1);
            }}>重试</Button>} />
        </div>}
      </div>
    </ProCard>
  );
}
