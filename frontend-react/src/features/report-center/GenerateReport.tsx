// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { Alert, Button, Card, Checkbox, Col, Collapse, ConfigProvider, Empty, Flex, Input, Row, Segmented, Select, Statistic, Table, Typography } from 'antd';
import { useState } from 'react';

import { requestOperation, writeOptions } from '../../api/management';
import { coverageLabels, loadReportInputs, reportError, reportsApi, type Format, type Job, type Period, type Preview } from './reportApi';

const periods = [
  { value: 'week', label: '周度' }, { value: 'month', label: '月度' },
  { value: 'quarter', label: '季度' }, { value: 'year', label: '年度' },
];
const combinations = [
  ...periods.map(({ value, label }) => ({ value, label: label + '报告包' })),
  { value: 'monitor', label: '监控报告' }, { value: 'register', label: '七类台账' },
  { value: 'custom', label: '自选交付物' },
];
const localDate = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' }).format();

export function GenerateReport({ inputs, csrfToken, created }: {
  inputs: Awaited<ReturnType<typeof loadReportInputs>>;
  csrfToken: string;
  created: (job: Job) => void;
}) {
  const [mode, setMode] = useState<string>(inputs.initialMode);
  const [selectedRuns, setSelectedRuns] = useState(inputs.selection);
  const [sourceIds, setSourceIds] = useState(inputs.initialSource);
  const [preset, setPreset] = useState<string>(inputs.initialReport);
  const [deliverables, setDeliverables] = useState(inputs.combinations[inputs.initialReport] ?? []);
  const [period, setPeriod] = useState<Period>(inputs.initialReport === 'monitor' ? 'week' : 'month');
  const [date, setDate] = useState(localDate);
  const [cutoff, setCutoff] = useState('');
  const [formats, setFormats] = useState<Format[]>(['xlsx']);
  const [layout, setLayout] = useState('combined');
  const [sheets, setSheets] = useState<string[]>([]);
  const [attachMonitor, setAttachMonitor] = useState(false);
  const [split, setSplit] = useState(false);
  const [filter, setFilter] = useState('');
  const [pending, setPending] = useState<'preview' | 'jobs'>();
  const [error, setError] = useState<string>();
  const [preview, setPreview] = useState<Preview>();
  const isRuns = mode === 'runs';
  const withPeriod = !isRuns || attachMonitor;
  const sourceNames = new Map(inputs.sources.map((source) => [source.id, source.asset_name]));
  const selected = new Set(selectedRuns);
  const resultSources = [...new Set(inputs.results.filter((row) => selected.has(row.id)).flatMap((row) => row.sourceIds))];
  const reportTypes = isRuns ? ['RUN', ...(attachMonitor ? [period === 'week' ? 'D08' : 'D09'] : [])] : deliverables;
  const names = [...new Set(inputs.deliverables.filter((item) => reportTypes.includes(item.id)).flatMap((item) => item.sheets))];
  const filteredResults = inputs.results.filter((row) =>
    [row.id, row.date, ...row.sourceIds.map((id) => sourceNames.get(id))].join(' ').toLowerCase().includes(filter.trim().toLowerCase()));
  const ready = Boolean(formats.length && reportTypes.length && date && (isRuns ? selectedRuns.length : sourceIds.length));

  async function submit(action: 'preview' | 'jobs') {
    if (!ready || pending) return;
    setPending(action);
    setError(undefined);
    if (action === 'preview') setPreview(undefined);
    try {
      const body = {
        source_ids: isRuns ? resultSources : sourceIds,
        ...(isRuns ? { run_ids: selectedRuns, split_runs: split && !attachMonitor } : { split_sources: split }),
        deliverables: reportTypes,
        period, date, cutoff: cutoff ? new Date(cutoff).toISOString() : undefined,
        formats, layout, sheets: sheets.filter((name) => names.includes(name)),
      };
      const options = writeOptions(csrfToken, 'POST', body);
      if (action === 'preview') setPreview(await requestOperation<Preview>(reportsApi + '/preview', options));
      else created((await requestOperation<{ ok: boolean; job: Job }>(reportsApi + '/jobs', options)).job);
    } catch (failure) {
      setError(reportError(failure, '报告请求失败，请重试。'));
    } finally {
      setPending(undefined);
    }
  }

  function choosePreset(value: string) {
    setPreset(value);
    setPreview(undefined);
    if (value !== 'custom') setDeliverables(inputs.combinations[value] ?? []);
    const cycle = periods.find((item) => item.value === value);
    if (cycle || value === 'monitor') setPeriod(cycle ? cycle.value as Period : 'week');
  }

  return <ConfigProvider componentDisabled={Boolean(pending)}><Flex vertical gap={16}>
    {error && <Alert type="error" title={error} showIcon />}
    {inputs.batch && <Alert showIcon type="info" title={inputs.batch.name}
      description={`本批次可选 ${inputs.results.length} 条结果${inputs.batch.unavailable ? '，部分结果已不可访问' : ''}。`} />}
    {inputs.sourceScope && isRuns && <Alert type="info" showIcon title={'数据源 · ' + inputs.sourceScope} />}
    {inputs.missingRun && <Alert type="warning" showIcon title="链接中的巡检结果已不可访问，请选择可用结果。" />}
    <Card>
      <Flex vertical gap={14}>
        {!inputs.batch && <Segmented value={mode} options={[{ label: '按巡检结果', value: 'runs' }, { label: '按数据源和周期', value: 'period' }]}
          onChange={(value) => { setMode(value); setSplit(false); setPreview(undefined); }} />}
        {isRuns ? <>
          <Flex wrap gap={12} align="center">
            <Input.Search aria-label="筛选巡检结果" placeholder="按数据源、时间或结果编号筛选"
              allowClear value={filter} onChange={(event) => setFilter(event.target.value)} style={{ maxWidth: 320 }} />
            <Typography.Text type="secondary">已选 {selectedRuns.length} / 30 条</Typography.Text>
            {selectedRuns.length > 0 && <Button type="link" onClick={() => { setSelectedRuns([]); setPreview(undefined); }}>清空选择</Button>}
          </Flex>
          <Table rowKey="id" size="small" pagination={{ pageSize: 8, showSizeChanger: false }}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无可选巡检结果" /> }}
            dataSource={filteredResults} scroll={{ x: 530 }}
            rowSelection={{ selectedRowKeys: selectedRuns, preserveSelectedRowKeys: true, hideSelectAll: true,
              onChange: (keys) => { setSelectedRuns(keys.map(String)); setPreview(undefined); },
              getCheckboxProps: (row) => ({ disabled: selectedRuns.length >= 30 && !selected.has(row.id),
                'aria-label': '选择巡检结果 ' + row.id }) }}
            columns={[
              { title: '数据源', key: 'sources', render: (_, row) => row.sourceIds.map((id) => sourceNames.get(id)).join('、') },
              { title: '观测时间', dataIndex: 'date', width: 185, render: (value: string) => new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) },
              { title: '结果编号', dataIndex: 'id', ellipsis: true, width: 235 },
            ]} />
          <Checkbox checked={attachMonitor} onChange={(event) => {
            setAttachMonitor(event.target.checked); setSplit(false); setPreview(undefined);
          }}>同时附上所选数据源的周期监控</Checkbox>
        </> : <>
          <Flex vertical gap={6}>
            <Typography.Text strong>数据源</Typography.Text>
            <Select mode="multiple" aria-label="数据源" placeholder="选择一个或多个数据源" value={sourceIds}
              onChange={(ids) => { setSourceIds(ids); setPreview(undefined); }} optionFilterProp="label"
              options={inputs.sources.map((source) => ({ value: source.id, label: [source.asset_name, source.db_type, source.environment].filter(Boolean).join(' · ') }))}
              notFoundContent="暂无可访问的数据源" />
            {inputs.clusters.length > 0 && <Select aria-label="添加集群成员" placeholder="添加集群成员" value={undefined}
              onChange={(id: string) => {
                setSourceIds([...new Set([...sourceIds, ...(inputs.clusters.find((item) => item.id === id)?.source_ids ?? [])])]);
                setPreview(undefined);
              }}
              options={inputs.clusters.map((item) => ({ value: item.id, label: item.name }))} />}
          </Flex>
          <Flex vertical gap={6}>
            <Typography.Text strong>报告类型</Typography.Text>
            <Select aria-label="报告类型" value={preset} options={combinations} onChange={choosePreset} />
            <Select aria-label="交付物" mode="multiple" placeholder="选择交付物" value={deliverables}
              optionFilterProp="label" options={inputs.deliverables.map((item) => ({ value: item.id, label: item.title }))}
              onChange={(items) => { setDeliverables(items); setPreset('custom'); setPreview(undefined); }} />
          </Flex>
        </>}
      </Flex>
    </Card>

    <Card title="导出设置">
      <Flex vertical gap={14}>
        {withPeriod && <Row gutter={[16, 12]}>
          <Col xs={24} sm={12}><Flex vertical gap={6}>
            <label htmlFor="react-report-period">统计周期</label>
            <Select id="react-report-period" value={period} options={periods}
              onChange={(value) => { setPeriod(value as Period); setPreview(undefined); }} />
          </Flex></Col>
          <Col xs={24} sm={12}><Flex vertical gap={6}>
            <label htmlFor="react-report-date">周期内日期（北京时间）</label>
            <Input id="react-report-date" type="date" value={date} onChange={(event) => { setDate(event.target.value); setPreview(undefined); }} />
          </Flex></Col>
        </Row>}
        <Checkbox.Group<Format> aria-label="文件格式" value={formats}
          options={[{ label: 'Excel', value: 'xlsx' }, { label: 'Word', value: 'docx' }]} onChange={setFormats} />
        <Flex wrap gap={16} align="center">
          {formats.includes('xlsx') && <Select aria-label="Excel 文件组织" value={layout} onChange={setLayout}
            options={[{ value: 'combined', label: '合并为综合工作簿' }, { value: 'separate', label: '按交付物拆分' }]} />}
          <Checkbox checked={split} disabled={isRuns && attachMonitor} onChange={(event) => setSplit(event.target.checked)}>
            {isRuns ? '逐条导出巡检结果' : '按数据源拆分'}
          </Checkbox>
        </Flex>
        <Collapse items={[{ key: 'details', label: '截止时间与工作表', children: <Flex vertical gap={12}>
          <label>截止时间（浏览器本地时间）<Input type="datetime-local" value={cutoff}
            onChange={(event) => { setCutoff(event.target.value); setPreview(undefined); }} /></label>
          <Select aria-label="工作表" mode="multiple" placeholder="留空时导出完整表组" value={sheets.filter((name) => names.includes(name))}
            options={names.map((name) => ({ value: name, label: name }))}
            onChange={(items) => { setSheets(items); setPreview(undefined); }} />
        </Flex> }]} />
        <Flex gap={8} wrap>
          <Button disabled={!ready || Boolean(pending)} loading={pending === 'preview'} onClick={() => void submit('preview')}>预览覆盖情况</Button>
          <Button type="primary" disabled={!ready || Boolean(pending)} loading={pending === 'jobs'} onClick={() => void submit('jobs')}>生成报告</Button>
        </Flex>
      </Flex>
    </Card>

    {preview && <Card title="覆盖预览">
      <Row gutter={[16, 12]}>
        {Object.entries(preview.coverage).map(([key, value]) => <Col key={key} xs={12} sm={8} lg={6}>
          <Statistic title={coverageLabels[key] || key} value={value} />
        </Col>)}
      </Row>
      {preview.monitoring?.status && <Alert type="info" title={preview.monitoring.status} showIcon />}
      {preview.monitoring?.detail_truncated && <Alert type="warning" showIcon
        title={`监控明细仅列出最近 ${preview.monitoring.detail_limit} 条样本。`} />}
    </Card>}
  </Flex></ConfigProvider>;
}
