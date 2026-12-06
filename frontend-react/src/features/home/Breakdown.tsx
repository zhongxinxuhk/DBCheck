// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import Bar from '@ant-design/plots/es/components/bar';
import { ProCard } from '@ant-design/pro-components/card';
import { Alert, Button, Col, Empty, Row } from 'antd';
import { useEffect, useState } from 'react';

import { requestJson } from '../../api/client';
import { databaseColor } from '../chartColors';
import { ChartLoadingOverlay, ChartSkeleton } from './Loading';

interface DatabaseType {
  value: string;
  label: string;
}

function Distribution({ title, counts, labels, loading, retry }: {
  title: string;
  counts?: Record<string, number>;
  labels: Map<string, string>;
  loading: boolean;
  retry: () => void;
}) {
  const normalized = new Map<string, { database: string; count: number; color: string }>();
  for (const [rawType, count] of Object.entries(counts ?? {})) {
    if (!Number.isFinite(count) || count <= 0) continue;
    const key = rawType.trim().toLowerCase().replace(/_jdbc$/, '');
    const label = labels.get(key) || rawType.toUpperCase() || '未知库型';
    const row = normalized.get(key);
    normalized.set(key, { database: label, count: (row?.count ?? 0) + count, color: databaseColor(key) });
  }
  const data = [...normalized.values()]
    .sort((a, b) => b.count - a.count || a.database.localeCompare(b.database));

  return (
    <ProCard title={title} className="home-metric">
      <div className="workbench-breakdown" aria-busy={loading}>
        {loading && !counts ? <ChartSkeleton /> : !counts ? (
          <div className="workbench-panel-state workbench-reveal">
            <Alert type="warning" showIcon title="分布统计暂不可用"
              action={<Button size="small" onClick={retry}>重试</Button>} />
          </div>
        ) : !data.length ? (
          <div className="workbench-panel-state workbench-reveal">
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无统计记录" />
          </div>
        ) : (
          <div className="workbench-breakdown-scroll workbench-reveal" inert={loading}>
            <Bar
              height={Math.max(206, 40 + data.length * 29)}
              autoFit
              animate={false}
              data={data}
              xField="database"
              yField="count"
              axis={{ x: { title: false }, y: { title: false, tickFilter: (tick: number) => Number.isInteger(tick) } }}
              tooltip={{ items: [{ channel: 'y', name: '数量' }] }}
              colorField="database"
              scale={{ color: { domain: data.map(({ database }) => database), range: data.map(({ color }) => color) } }}
              style={{ radius: 4 }}
              legend={false}
            />
          </div>
        )}
        {loading && counts && <ChartLoadingOverlay>正在刷新统计</ChartLoadingOverlay>}
      </div>
    </ProCard>
  );
}

export default function Breakdown({ types, inspections, loading, retryOverview }: {
  types: DatabaseType[];
  inspections?: Record<string, number>;
  loading: boolean;
  retryOverview: () => void;
}) {
  const [sources, setSources] = useState<{ counts?: Record<string, number> }>();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    requestJson<{ ok: boolean; statistics?: { by_type: Record<string, number> } }>(
      '/api/pro/statistics', { signal: controller.signal },
    ).then(({ ok, statistics }) => {
      if (!controller.signal.aborted) setSources({ counts: ok ? statistics?.by_type : undefined });
    }).catch(() => {
      if (!controller.signal.aborted) setSources({});
    });
    return () => controller.abort();
  }, [attempt]);

  const labels = new Map(types.map(({ value, label }) => [value.toLowerCase(), label]));
  const retry = () => { setSources(undefined); setAttempt((value) => value + 1); };
  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} lg={12} className="workbench-chart">
        <Distribution title="实例类型分布" counts={sources?.counts} labels={labels}
          loading={!sources} retry={retry} />
      </Col>
      <Col xs={24} lg={12} className="workbench-chart">
        <Distribution title="巡检次数分布" counts={inspections} labels={labels}
          loading={loading} retry={retryOverview} />
      </Col>
    </Row>
  );
}
