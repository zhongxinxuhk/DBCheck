// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import Line from '@ant-design/plots/es/components/line';
import { ProCard } from '@ant-design/pro-components/card';
import { PageContainer } from '@ant-design/pro-components/layout';
import { Alert, Button, Empty, Flex, Select, Skeleton, Table, Tag } from 'antd';
import { useEffect, useState } from 'react';

import { requestJson } from '../../api/client';
import { RequestError } from '../../app/RequestError';
import { legacyWorkspaceUrl } from '../../app/routes';
import { chartColors } from '../chartColors';
import { ChartSkeleton } from '../home/Loading';

interface Instance {
  key: string;
  label: string;
  db_type: string;
  host: string;
  port: string;
  snapshot_count: number;
}

interface TrendData {
  labels?: string[];
  metrics?: Record<string, (number | null)[]>;
  risk_counts?: (number | null)[];
}

interface Comparison {
  prev?: Record<string, number | null>;
  curr?: Record<string, number | null>;
  diff?: Record<string, number>;
  prev_ts?: string;
  curr_ts?: string;
}

interface Metric {
  key: string;
  label: string;
  unit?: string;
  color?: string;
  threshold?: number;
  source?: 'host' | 'db';
}

const metrics: Metric[] = [
  { key: 'mem_usage', label: '内存使用率', unit: '%', threshold: 80, source: 'host', color: chartColors.purple },
  { key: 'cpu_usage', label: 'CPU 使用率', unit: '%', threshold: 80, source: 'host', color: chartColors.blue },
  { key: 'disk_usage_max', label: '磁盘最大使用率', unit: '%', threshold: 80, source: 'host', color: chartColors.orange },
  { key: 'connections', label: '当前连接数', source: 'db', color: chartColors.teal },
  { key: 'cache_hit_ratio', label: '缓存命中率', unit: '%', threshold: 95, source: 'db', color: chartColors.green },
  { key: 'risk_count', label: '风险数量', threshold: 3, color: chartColors.rose },
  { key: 'max_used_connections', label: '历史最大连接数', source: 'db', color: chartColors.cyan },
];
const comparisonMetrics: Metric[] = [...metrics, { key: 'queries_total', label: '累计查询数' }];

function MetricComparison({ data }: { data: Comparison }) {
  if (!data.curr || !data.prev) return null;
  const rows = comparisonMetrics.flatMap(({ key, label, unit = '' }) => {
    const diff = data.diff?.[key];
    if (diff === undefined) return [];
    return [{
      key,
      label,
      prev: data.prev?.[key] == null ? '—' : `${data.prev[key]}${unit}`,
      curr: data.curr?.[key] == null ? '—' : `${data.curr[key]}${unit}`,
      diff,
      unit,
    }];
  });
  return (
    <ProCard title="最近两次巡检对比" subTitle={`${data.prev_ts ?? ''} → ${data.curr_ts ?? ''}`}>
      <Table size="small" dataSource={rows} pagination={false} locale={{ emptyText: '暂无可对比的指标' }}
        columns={[
          { title: '指标', dataIndex: 'label' },
          { title: '上次', dataIndex: 'prev' },
          { title: '本次', dataIndex: 'curr' },
          { title: '变化', dataIndex: 'diff', render: (diff: number, { key, unit }) => {
            const lowerIsBetter = ['risk_count', 'mem_usage', 'disk_usage_max'].includes(key);
            const color = diff === 0 ? 'default' : (lowerIsBetter ? diff < 0 : diff > 0) ? 'success' : 'error';
            return <Tag color={color}>{diff > 0 ? '+' : ''}{diff}{unit}</Tag>;
          } },
        ]} />
    </ProCard>
  );
}

function TrendCharts({ trend }: { trend: TrendData }) {
  const labels = trend.labels ?? [];
  if (!labels.length) return <Empty description="所选实例暂无巡检快照" />;

  const series = metrics.map((metric) => {
    const values = trend.metrics?.[metric.key] ?? (metric.key === 'risk_count' ? trend.risk_counts : undefined);
    const points = labels.map((time, index) => {
      const value = values?.[index];
      return { time, value: typeof value === 'number' && Number.isFinite(value) ? value : null };
    });
    return { metric, points, available: points.some(({ value }) => value !== null) };
  });
  const missingHost = series.filter(({ metric, available }) => !available && metric.source === 'host');
  const missingDb = series.filter(({ metric, available }) => !available && metric.source === 'db');

  return (
    <Flex vertical gap="middle">
      {(missingHost.length > 0 || missingDb.length > 0) && (
        <Alert type="info" showIcon title="部分巡检指标缺测" description={
          <Flex vertical gap={4}>
            {missingHost.length > 0 && <span>{missingHost.map(({ metric }) => metric.label).join('、')}需配置 SSH 主机采集。</span>}
            {missingDb.length > 0 && <span>{missingDb.map(({ metric }) => metric.label).join('、')}依赖相应统计视图及查询权限。</span>}
          </Flex>
        } />
      )}
      <div className="trend-charts">
        {series.filter(({ available }) => available).map(({ metric, points }) => (
          <ProCard key={metric.key} title={metric.label}>
            <Line
              data={points}
              xField="time"
              yField="value"
              height={200}
              autoFit
              animate={false}
              style={{ stroke: metric.color }}
              point={{ shapeField: 'circle', sizeField: 2, style: { fill: metric.color } }}
              interaction={{ tooltip: { shared: false } }}
              tooltip={{ items: [{ channel: 'y', name: metric.label, valueFormatter: (value: number) => `${value}${metric.unit ?? ''}` }] }}
              scale={{ x: { type: 'point' }, y: { nice: true } }}
              axis={{ x: { labelAutoHide: true, labelAutoRotate: true }, y: { labelFormatter: (value: number) => `${value}${metric.unit ?? ''}` } }}
              annotations={metric.threshold === undefined ? [] : [{
                type: 'lineY', data: [metric.threshold], style: { stroke: chartColors.slate, lineDash: [5, 4] },
              }]}
            />
          </ProCard>
        ))}
      </div>
    </Flex>
  );
}

export default function Trend() {
  const [instances, setInstances] = useState<Instance[]>();
  const [instanceKey, setInstanceKey] = useState<string>();
  const [request, setRequest] = useState<{ instance: Instance }>();
  const [data, setData] = useState<{ trend: TrendData; comparison?: Comparison }>();
  const [error, setError] = useState<Error>();
  const [attempt, setAttempt] = useState(0);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    requestJson<{ ok: boolean; instances: Instance[] }>('/api/history_instances', { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('无法读取巡检历史实例。');
        if (!controller.signal.aborted) {
          setInstances(response.instances);
          setInstanceKey(response.instances[0]?.key);
        }
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) setError(failure);
      });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => {
    if (!request) return;
    const controller = new AbortController();
    const { db_type, host, port } = request.instance;
    const query = new URLSearchParams({ db_type, host, port });
    requestJson<{ ok: boolean; trend: TrendData; comparison?: Comparison }>(
      `/api/trend?${query}`, { signal: controller.signal },
    ).then((response) => {
      if (!response.ok) throw new Error('无法读取所选实例的巡检趋势。');
      if (!controller.signal.aborted) setData(response);
    }).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure);
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [request]);

  const instance = instances?.find(({ key }) => key === instanceKey);
  return (
    <PageContainer title="巡检趋势" extra={<Button href={legacyWorkspaceUrl}>返回旧版工作台</Button>}>
      {instances && instances.length > 0 && (
        <ProCard>
          <Flex gap="small" wrap>
            <Select aria-label="巡检历史实例" value={instanceKey} className="trend-instance"
              options={instances.map(({ key, db_type, label, host, port, snapshot_count }) => ({
                value: key, label: `${db_type.toUpperCase()} · ${label || host} · ${host}:${port} · ${snapshot_count} 条`,
              }))}
              onChange={(key) => {
                setInstanceKey(key);
                setRequest(undefined);
                setLoading(false);
                setData(undefined);
                setError(undefined);
              }} />
            <Button type="primary" disabled={!instance} loading={loading ? { delay: 100 } : false}
              onClick={() => {
                if (instance) {
                  setError(undefined);
                  setLoading(true);
                  setRequest({ instance });
                }
              }}>加载趋势</Button>
          </Flex>
        </ProCard>
      )}
      {error ? <RequestError error={error} retry={() => {
        setError(undefined);
        if (request) {
          setLoading(true);
          setRequest({ ...request });
        } else {
          setAttempt((current) => current + 1);
        }
      }} /> : !instances ? <Skeleton active /> : instances.length === 0 ? <Empty description="暂无巡检历史" /> : null}
      {loading && !data && <ProCard className="trend-results" aria-busy="true">
        <div className="workbench-chart-surface"><ChartSkeleton /></div>
      </ProCard>}
      {data && !error && (
        <Flex vertical gap="middle" className="trend-results workbench-reveal" aria-busy={loading}>
          {data.comparison && <MetricComparison data={data.comparison} />}
          <TrendCharts trend={data.trend} />
        </Flex>
      )}
    </PageContainer>
  );
}
