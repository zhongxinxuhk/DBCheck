// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { ReloadOutlined } from '@ant-design/icons';
import Line from '@ant-design/plots/es/components/line';
import { ProCard } from '@ant-design/pro-components/card';
import { Alert, Button, Col, Empty, Flex, Row, Select, Tag, Typography } from 'antd';
import { memo, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { workspaceRoutes } from '../../app/routes';

import { requestJson } from '../../api/client';
import { chartColors } from '../chartColors';
import { ChartLoadingOverlay, ChartSkeleton, LiveMetricsFallback, liveChartTitles } from './Loading';

type Metrics = Record<string, unknown>;

interface Sample {
  ts: string;
  metrics: Metrics;
}

interface Instance {
  instance_id: string;
  name?: string;
  db_type?: string;
}

interface Summary {
  ok: boolean;
  running: boolean;
  instances: Instance[];
}

interface MetricSeries {
  label: string;
  color: string;
  value(metrics: Metrics): number | null;
}

function numberMetric(metrics: Metrics, keys: readonly string[]) {
  for (const key of keys) {
    const value = metrics[key];
    if (typeof value === 'number' && Number.isFinite(value)) return value;
  }
  return null;
}

function metric(label: string, color: string, ...keys: string[]): MetricSeries {
  return { label, color, value: (metrics) => numberMetric(metrics, keys) };
}

const throughput: MetricSeries[] = [
  metric('查询 / 秒', chartColors.blue, 'rate_ob_qps', 'rate_queries', 'rate_mongodb_opcounters_query'),
  {
    label: '事务 / 秒',
    color: chartColors.teal,
    value(metrics) {
      const commit = numberMetric(metrics, ['rate_xact_commit']);
      const rollback = numberMetric(metrics, ['rate_xact_rollback']);
      if (commit !== null && rollback !== null) return commit + rollback;
      return numberMetric(metrics, ['rate_ob_tps', 'rate_mssql_transactions']);
    },
  },
  metric('批请求 / 秒', chartColors.purple, 'rate_mssql_batch_requests'),
  metric('用户调用 / 秒', chartColors.orange, 'rate_ora_user_calls'),
  metric('提交 / 秒', chartColors.rose, 'rate_ora_user_commits', 'rate_xact_commit'),
  metric('回滚 / 秒', chartColors.slate, 'rate_xact_rollback'),
];

const connections = [
  metric('当前连接', chartColors.blue, 'total_connections', 'total_sessions', 'threads_connected',
    'numbackends', 'user_sessions', 'mongodb_connections_current'),
  metric('活跃会话', chartColors.teal, 'threads_running', 'sessions_running', 'active_sessions'),
];

const latencySources = [
  ['tcp_probe', 'TCP 探测', chartColors.blue],
  ['tunnel_connect', 'SSH 隧道连接', chartColors.purple],
  ['db_connect', '数据库连接', chartColors.teal],
  ['oceanbase_rpc', 'OceanBase RPC', chartColors.orange],
] as const;
const latency: MetricSeries[] = [
  ...latencySources.map(([source, label, color]) => ({
    label, color, value: (metrics: Metrics) => metrics.latency_source === source
      ? numberMetric(metrics, ['latency_ms']) : null,
  })),
  {
    label: '其他采样',
    color: chartColors.slate,
    value: (metrics) => latencySources.some(([source]) => metrics.latency_source === source)
      ? null : numberMetric(metrics, ['latency_ms']),
  },
];

const host = [
  metric('CPU', chartColors.blue, 'host_cpu'),
  metric('内存', chartColors.teal, 'host_mem'),
  metric('交换空间', chartColors.purple, 'host_swap_pct'),
  metric('CPU I/O 等待', chartColors.orange, 'host_cpu_iowait'),
];

const chartGroups = [throughput, connections, latency, host];

const timeLabel = new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const sampleLabel = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
});

const MetricChart = memo(function MetricChart({ samples, series, unit, percent }: {
  samples: Sample[];
  series: MetricSeries[];
  unit: string;
  percent: boolean;
}) {
  const data = series.flatMap(({ label, value }) => {
    const points = samples.map(({ ts, metrics }) => ({ time: Date.parse(ts), value: value(metrics), label }))
      .filter(({ time }) => Number.isFinite(time));
    return points.some(({ value }) => value !== null) ? points : [];
  });
  if (!data.length) {
    return <div className="workbench-panel-state"><Empty image={Empty.PRESENTED_IMAGE_SIMPLE}
      description="该实例暂无此指标的采样" /></div>;
  }
  const currentSeries = series.filter(({ label }) => data.some((point) => point.label === label));
  return <Line height={228} autoFit animate={false} data={data}
    xField="time" yField="value" colorField="label"
    scale={{
      x: { type: 'time', tickCount: 5 },
      y: percent ? { domain: [0, 100] } : { domainMin: 0 },
      color: { domain: currentSeries.map(({ label }) => label), range: currentSeries.map(({ color }) => color) },
    }}
    axis={{
      x: { title: false, labelFormatter: (time: number | Date) => timeLabel.format(new Date(time)) },
      y: { title: false, labelFormatter: (value: number) => `${value}${unit === '%' ? '%' : ''}` },
    }}
    point={{ shapeField: 'circle', sizeField: 2 }}
    style={{ lineWidth: 2 }}
    tooltip={{ title: (row: { time: number }) => sampleLabel.format(row.time),
      items: [{ channel: 'y', valueFormatter: (value: number) => `${value} ${unit}` }] }}
  />;
});

const units = ['次/秒', '个', 'ms', '%'];

export default function LiveMetrics({ canViewReports }: { canViewReports: boolean }) {
  const [summary, setSummary] = useState<Summary>();
  const [summaryError, setSummaryError] = useState(false);
  const [loadingSummary, setLoadingSummary] = useState(true);
  const [selected, setSelected] = useState<string>();
  const [refresh, setRefresh] = useState(0);
  const [history, setHistory] = useState<{ id: string; samples: Sample[] }>();
  const [failure, setFailure] = useState<string>();
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    requestJson<Summary>('/api/pro/metrics/summary', { signal: controller.signal })
      .then((response) => {
        if (!response.ok || !Array.isArray(response.instances)) throw new Error();
        if (!controller.signal.aborted) {
          setSummary(response);
          setSummaryError(false);
        }
      }).catch(() => {
        if (!controller.signal.aborted) setSummaryError(true);
      }).finally(() => {
        if (!controller.signal.aborted) setLoadingSummary(false);
      });
    return () => controller.abort();
  }, [refresh]);

  const id = summary?.instances.find(({ instance_id }) => instance_id === selected)?.instance_id
    ?? summary?.instances[0]?.instance_id;
  const running = summary?.running === true;
  const samples = history && history.id === id ? history.samples : undefined;
  const loadFailed = Boolean(id && failure === id);
  const loading = Boolean(id && running && !samples && !loadFailed);
  const refreshingHistory = running && refreshing;

  useEffect(() => {
    if (!id || !running) return;
    const instanceId = id;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const response = await requestJson<{ ok: boolean; series: Sample[] }>(
          `/api/pro/metrics/${encodeURIComponent(instanceId)}?limit=120`, { signal: controller.signal },
        );
        if (!response.ok || !Array.isArray(response.series)) throw new Error();
        if (!controller.signal.aborted) {
          setHistory({ id: instanceId, samples: response.series });
          setFailure(undefined);
        }
      } catch {
        if (!controller.signal.aborted) setFailure(instanceId);
      } finally {
        if (!controller.signal.aborted) {
          setRefreshing(false);
          timer = setTimeout(() => void load(), 30_000);
        }
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [id, running, refresh]);

  const last = samples?.at(-1);
  const hostStats = last && [
    [last.metrics.host_load1, '1 分钟负载', ''],
    [last.metrics.host_disk_read_mb_s, '磁盘读', ' MiB/s'],
    [last.metrics.host_disk_write_mb_s, '磁盘写', ' MiB/s'],
  ] as const;

  if (!summary && !summaryError) {
    return <LiveMetricsFallback />;
  }

  return (
    <ProCard title="实时监控" extra={<Tag color={running ? 'success' : 'default'}>
      {summary ? (running ? '采集器运行中' : '采集器未运行') : '采集器状态未知'}
    </Tag>}>
      <Flex align="center" wrap gap="small" className="workbench-live-toolbar">
        <Select className="workbench-live-picker" aria-label="监控实例" placeholder="监控实例"
          value={id} disabled={!summary?.instances.length}
          options={summary?.instances.map(({ instance_id, name, db_type }) => ({
            value: instance_id, label: [name || instance_id, db_type].filter(Boolean).join(' · '),
          }))}
          onChange={(value) => { setSelected(value); setFailure(undefined); setRefreshing(false); }} />
        <Button icon={<ReloadOutlined />} loading={loadingSummary || refreshingHistory} onClick={() => {
          setLoadingSummary(true);
          setRefreshing(running && Boolean(id));
          setFailure(undefined);
          setRefresh((value) => value + 1);
        }}>刷新</Button>
        {canViewReports && <Link to={{
          pathname: workspaceRoutes.reportCenter,
          search: new URLSearchParams({ mode: 'monitor', ...(id ? { source_id: id } : {}) }).toString(),
        }}>导出监控报告</Link>}
        {last && Number.isFinite(Date.parse(last.ts)) && <Typography.Text type="secondary">
          最近采样 {sampleLabel.format(new Date(last.ts))}
        </Typography.Text>}
      </Flex>
      {summaryError && <Alert className="workbench-live-feedback" type="warning" showIcon title="实例列表暂不可用，可点击刷新重试" />}
      {loadFailed && <Alert className="workbench-live-feedback" type="warning" showIcon title="监控数据刷新失败" description={samples?.length
        ? '保留上次成功获取的采样，可点击刷新重试' : '可点击刷新重试'} />}
      {summary && !id && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无可查看的监控实例" />}
      {id && (
        <Row gutter={[16, 16]} aria-busy={loading || refreshingHistory}>
          {liveChartTitles.map((title, index) => (
            <Col key={title} xs={24} lg={12} className="workbench-chart">
              <section className="workbench-live-panel" aria-label={title}>
                <Flex gap={6} align="center" wrap>
                  <Typography.Text strong>{title}</Typography.Text>
                  <Typography.Text type="secondary">{units[index]}</Typography.Text>
                  {index === 3 && hostStats?.map(([value, label, unit]) =>
                    typeof value === 'number' && <Tag key={label}>{label} {value}{unit}</Tag>
                  )}
                </Flex>
                <div className="workbench-live-chart">
                  {loading ? <ChartSkeleton /> : samples?.length ? (
                    <div className="workbench-reveal" inert={refreshingHistory}>
                      <MetricChart samples={samples} series={chartGroups[index]} unit={units[index]}
                        percent={index === 3} />
                    </div>
                  ) : (
                    <div className="workbench-panel-state"><Empty image={Empty.PRESENTED_IMAGE_SIMPLE}
                      description={loadFailed ? '采样读取失败' : running ? '等待首批采样' : '采集器未运行'} /></div>
                  )}
                  {refreshingHistory && Boolean(samples?.length) && <ChartLoadingOverlay>正在刷新采样</ChartLoadingOverlay>}
                </div>
              </section>
            </Col>
          ))}
        </Row>
      )}
    </ProCard>
  );
}
