// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { Alert, Button, Col, Collapse, Drawer, Flex, Form, Input, InputNumber, Row, Select, Space, Switch, Typography } from 'antd';
import { useEffect, useState } from 'react';

import { requestJson } from '../../api/client';
import { operationMessage, requestOperation, writeOptions } from '../../api/management';
import { cronFields, cycleOptions, scheduleCron, scheduleFields, scheduleLabel, weekdays, type Cron, type ScheduleFields } from './schedule';

export const jobsPath = '/api/scheduler/jobs';

export interface Job {
  id: string;
  name: string;
  inspector_name?: string;
  notify_on_done?: boolean;
  result_only?: boolean;
  cron?: Cron;
  template_id?: number;
  enabled?: boolean;
  running?: boolean;
  executing?: boolean;
  executing_stage?: string;
  next_run_time?: string | null;
  db_info?: { datasource_id?: string; host?: string; db_type?: string; label?: string };
}

interface Source { id: string; name: string; db_type: string; enabled?: boolean }
interface Template { id: number; template_name: string }

interface FormValues extends ScheduleFields {
  name?: string;
  inspector_name: string;
  datasource_id: string;
  template_id?: number;
  notify_on_done: boolean;
  enabled: boolean;
}

export default function JobEditor({ job, migrate = false, inspector, csrfToken, close, saved }: {
  job?: Job;
  migrate?: boolean;
  inspector: string;
  csrfToken: string;
  close: () => void;
  saved: (enabled?: boolean) => void;
}) {
  const [form] = Form.useForm<FormValues>();
  const selectedId = Form.useWatch('datasource_id', form);
  const initial = scheduleFields(job?.cron);
  const draft = Form.useWatch((values: FormValues) => values, { form, preserve: true });
  const cycle = draft?.cycle ?? initial.cycle;
  const [advanced, setAdvanced] = useState(job?.template_id ? ['options'] : []);
  const [sources, setSources] = useState<Source[]>();
  const [sourceError, setSourceError] = useState(false);
  const [sourceAttempt, setSourceAttempt] = useState(0);
  const [catalog, setCatalog] = useState<{ type: string; templates?: Template[] }>();
  const [templateAttempt, setTemplateAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();
  const selected = sources?.find((source) => source.id === selectedId);
  const type = selected?.db_type;
  const templates = catalog?.type === type ? catalog?.templates : undefined;
  const templateFailed = Boolean(type && catalog?.type === type && !templates);

  useEffect(() => {
    const controller = new AbortController();
    requestOperation<{ ok: boolean; datasources: Source[] }>('/api/pro/datasources', { signal: controller.signal })
      .then(({ datasources }) => {
        if (!Array.isArray(datasources)) throw new Error();
        if (!controller.signal.aborted) setSources(datasources);
      }).catch(() => { if (!controller.signal.aborted) setSourceError(true); });
    return () => controller.abort();
  }, [sourceAttempt]);

  useEffect(() => {
    if (!type || migrate) return;
    const controller = new AbortController();
    requestJson<{ success: boolean; data: Template[] }>(
      `/api/inspection/templates?db_type=${encodeURIComponent(type)}`, { signal: controller.signal },
    ).then(({ success, data }) => {
      if (!success || !Array.isArray(data)) throw new Error();
      if (!controller.signal.aborted) setCatalog({ type, templates: data });
    }).catch(() => { if (!controller.signal.aborted) setCatalog({ type }); });
    return () => controller.abort();
  }, [type, templateAttempt, migrate]);

  async function save(values: FormValues) {
    if (saving || !selected || selected.enabled === false) return;
    const cron = scheduleCron(values);
    if (!migrate && values.cycle === 'fields' && !Object.values(cron).some((value) => value !== '*')) {
      setError('请至少填写一个有具体值的时间字段。');
      return;
    }
    const name = values.name?.trim() || `${selected.name || selected.id}巡检`;
    setSaving(true);
    setError(undefined);
    try {
      if (migrate && job) {
        await requestOperation(`${jobsPath}/${encodeURIComponent(job.id)}/migrate`,
          writeOptions(csrfToken, 'POST', { datasource_id: values.datasource_id }));
        saved();
        return;
      }
      const result = await requestOperation<{ ok: boolean; enabled?: boolean }>(job ? `${jobsPath}/${encodeURIComponent(job.id)}` : jobsPath,
        writeOptions(csrfToken, job ? 'PUT' : 'POST', {
          name,
          label: name,
          datasource_id: values.datasource_id,
          result_only: true,
          inspector_name: values.inspector_name?.trim(),
          notify_on_done: values.notify_on_done,
          template_id: values.template_id ?? null,
          cron,
          ...(!job && { enabled: values.enabled }),
        }));
      saved(result.enabled);
    } catch (failure) {
      setError(operationMessage(failure, migrate ? '迁移失败，请确认数据源和权限后重试。' : '保存失败，请确认巡检周期、数据源和权限后重试。'));
    } finally {
      setSaving(false);
    }
  }

  const currentSource = job?.db_info?.datasource_id;
  const sourceOptions = (sources ?? []).map(({ id, name, db_type, enabled }) => ({
    value: id, label: `${name || id} · ${db_type}${enabled === false ? '（已停用）' : ''}`, disabled: enabled === false,
  }));
  if (currentSource && !sourceOptions.some(({ value }) => value === currentSource)) {
    sourceOptions.push({ value: currentSource, label: `${job?.db_info?.host || currentSource}（当前不可用）`, disabled: true });
  }
  const templateOptions = (templates ?? []).map(({ id, template_name }) => ({ value: id, label: template_name }));
  if (job?.template_id && selectedId === currentSource && !templateOptions.some(({ value }) => value === job.template_id)) {
    templateOptions.push({ value: job.template_id, label: `模板 #${job.template_id}` });
  }

  const limitedSources = sources && !sources.some(({ enabled }) => enabled !== false);
  const showHour = cycle === 'daily' || cycle === 'weekly' || cycle === 'monthly';
  const showMinute = showHour || cycle === 'hourly' || cycle === 'hourInterval';
  const knownCycle = cycle !== 'fields' && cycle !== 'expression';
  const currentSchedule = { ...initial, ...draft };
  const hasClearedNumber = Object.values(currentSchedule).some((value) => value === null);
  const preview = knownCycle && !hasClearedNumber ? scheduleLabel(scheduleCron(currentSchedule)) : undefined;

  return (
    <Drawer open title={migrate ? '迁移到结果入库' : job ? '编辑巡检任务' : '新建巡检任务'} size={600} styles={{ wrapper: { maxWidth: '100vw' } }}
      onClose={close} closable={!saving} keyboard={!saving} mask={{ closable: false }}
      footer={<Flex gap={8} justify="end">
        <Button onClick={close} disabled={saving}>取消</Button>
        <Button type="primary" loading={saving} disabled={!sources || Boolean(limitedSources)}
          onClick={() => form.submit()}>{migrate ? '确认迁移' : job ? '保存修改' : '创建任务'}</Button>
      </Flex>}>
      <Form form={form} layout="vertical" onFinish={() => void save(form.getFieldsValue(true))}
        disabled={saving} scrollToFirstError
        initialValues={{
          ...initial, name: job?.name, datasource_id: currentSource,
          inspector_name: job?.inspector_name ?? inspector,
          template_id: job?.template_id ?? undefined, notify_on_done: job?.notify_on_done ?? true, enabled: true,
        }}>
        {error && <Alert type="error" showIcon title={error} className="management-feedback" />}
        {sourceError && <Alert className="management-feedback" title="数据源加载失败" type="warning" showIcon action={
          <Button size="small" onClick={() => { setSourceError(false); setSourceAttempt((value) => value + 1); }}>重试</Button>
        } />}
        {limitedSources && <Alert className="management-feedback" type="info" showIcon
          title="暂无可用于巡检的已启用数据源"
          action={<Button href="/#datasources" target="_blank" rel="noreferrer">管理数据源</Button>} />}
        {migrate && <Alert className="management-feedback" type="info" title={job?.name}
          description="保留巡检周期、启用状态、模板和历史报告。迁移后可在报告中心按需导出。" showIcon />}
        <Form.Item name="datasource_id" label="巡检哪个数据源？" rules={[{ required: true, message: '请选择一个已启用的数据源' }, {
          validator: (_, value) => !value || sources?.some(({ id, enabled }) => id === value && enabled !== false)
            ? Promise.resolve() : Promise.reject(new Error('此数据源不可用，请重新选择')),
        }]}>
          <Select aria-label="数据源" placeholder="选择已保存的数据源" showSearch optionFilterProp="label"
            options={sourceOptions} loading={!sources && !sourceError} disabled={migrate && Boolean(currentSource)}
            onChange={() => form.setFieldValue('template_id', undefined)} />
        </Form.Item>
        {!migrate && <>
        <Form.Item name="cycle" label="多久执行一次？">
          <Select aria-label="执行周期" options={cycleOptions.map(([value, label]) => ({ value, label }))} />
        </Form.Item>
        <Row gutter={12}>
          {cycle === 'weekly' && <Col xs={24} sm={8}>
            <Form.Item name="weekday" label="星期" rules={[{ required: true }]}>
              <Select aria-label="星期" options={weekdays.map(([value, label]) => ({ value, label }))} />
            </Form.Item>
          </Col>}
          {cycle === 'monthly' && <Col xs={24} sm={8}>
            <Form.Item name="day" label="日期" rules={[{ required: true }]} extra="当月没有该日期时跳过">
              <InputNumber min={1} max={31} precision={0} addonAfter="日" />
            </Form.Item>
          </Col>}
          {showHour && <Col span={showMinute ? 8 : 12}>
            <Form.Item name="hour" label="小时" rules={[{ required: true, type: 'integer', min: 0, max: 23 }]}>
              <InputNumber min={0} max={23} precision={0} addonAfter="点" />
            </Form.Item>
          </Col>}
          {cycle === 'minuteInterval' && <Col span={12}>
            <Form.Item name="minuteInterval" label="间隔分钟数" rules={[{ required: true, type: 'integer', min: 1, max: 59 }]}>
              <InputNumber min={1} max={59} precision={0} addonAfter="分钟" />
            </Form.Item>
          </Col>}
          {cycle === 'hourInterval' && <Col span={12}>
            <Form.Item name="hourInterval" label="间隔小时数" rules={[{ required: true, type: 'integer', min: 1, max: 23 }]}>
              <InputNumber min={1} max={23} precision={0} addonAfter="小时" />
            </Form.Item>
          </Col>}
          {showMinute && <Col span={8}>
            <Form.Item name="minute" label="分钟" rules={[{ required: true, type: 'integer', min: 0, max: 59 }]}>
              <InputNumber min={0} max={59} precision={0} addonAfter="分" />
            </Form.Item>
          </Col>}
        </Row>
        {cycle === 'expression' && <Form.Item name={['cron', 'expression']} label="Cron 表达式"
          extra="分 时 日 月 周，例如 0 2 * * mon"
          rules={[{ required: true, whitespace: true, message: '请输入 Cron 表达式' }, {
            validator: (_, value) => !value || [5, 6, 7].includes(value.trim().split(/\s+/).length)
              ? Promise.resolve() : Promise.reject(new Error('请输入 5、6 或 7 段 Cron 表达式')),
          }]}>
          <Input aria-label="Cron 表达式" />
        </Form.Item>}
        {cycle === 'fields' && <Row gutter={12}>
          {cronFields.map(([key, label]) => (
            <Col span={8} key={key}>
              <Form.Item name={['cron', key]} label={label}>
                <Input placeholder={key === 'day_of_week' ? '例如 mon-fri' : '留空使用默认值'} />
              </Form.Item>
            </Col>
          ))}
        </Row>}
        <Alert className="management-feedback" type="info" showIcon
          title={preview || (knownCycle ? '请填写完整的执行时间' : '按自定义周期执行')} description="按北京时间（UTC+8）调度。巡检结束后保存结果，可在报告中心按需导出。" />
        <Form.Item name="name" label="任务名称">
          <Input placeholder={selected ? `${selected.name || selected.id}巡检` : '可选，默认根据数据源命名'} />
        </Form.Item>
        {!job && <Form.Item label="创建后启用自动巡检" extra="关闭时只保存配置，可以之后启用或手动运行一次。">
          <Form.Item name="enabled" valuePropName="checked" noStyle>
            <Switch aria-label="创建后启用自动巡检" />
          </Form.Item>
        </Form.Item>}
        <Collapse activeKey={advanced} onChange={setAdvanced} items={[{
          key: 'options', label: '模板与通知',
          forceRender: true,
          children: <>
            {templateFailed && <Alert title="模板加载失败" type="warning" showIcon action={
              <Button size="small" onClick={() => { setCatalog(undefined); setTemplateAttempt((value) => value + 1); }}>重试</Button>
            } />}
            <Form.Item name="template_id" label="巡检模板">
              <Select aria-label="巡检模板" showSearch optionFilterProp="label" allowClear options={templateOptions}
                loading={Boolean(type && !templates && !templateFailed)}
                disabled={!type} placeholder="使用默认模板" />
            </Form.Item>
            <Form.Item name="inspector_name" label="巡检人员"><Input /></Form.Item>
            <Space>
              <Form.Item name="notify_on_done" valuePropName="checked" noStyle>
                <Switch aria-label="完成后通知" />
              </Form.Item>
              <Typography.Text>完成后通知</Typography.Text>
            </Space>
          </>,
        }]} />
        </>}
      </Form>
    </Drawer>
  );
}
