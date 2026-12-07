// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { Alert, Button, Col, Form, Input, Modal, Radio, Row, Select, Switch } from 'antd';
import { useEffect, useState } from 'react';

import { requestJson } from '../../api/client';
import { operationMessage, requestOperation, writeOptions } from '../../api/management';

export const jobsPath = '/api/scheduler/jobs';

export interface Job {
  id: string;
  name: string;
  inspector_name?: string;
  notify_on_done?: boolean;
  cron?: Record<string, string | number | null>;
  template_id?: number;
  enabled?: boolean;
  running?: boolean;
  executing?: boolean;
  executing_stage?: string;
  db_info?: { datasource_id?: string; host?: string; db_type?: string; label?: string };
}

interface Source { id: string; name: string; db_type: string; enabled?: boolean }
interface Template { id: number; template_name: string }

export const cronFields = [
  ['second', '秒'], ['minute', '分'], ['hour', '时'], ['day', '日'], ['month', '月'], ['day_of_week', '周'],
] as const;

interface FormValues {
  name: string;
  inspector_name: string;
  datasource_id: string;
  template_id?: number;
  notify_on_done: boolean;
  mode: 'fields' | 'expression';
  cron: Record<string, string | number | null>;
}

export default function JobEditor({ job, inspector, csrfToken, close, saved }: {
  job?: Job;
  inspector: string;
  csrfToken: string;
  close: () => void;
  saved: () => void;
}) {
  const [form] = Form.useForm<FormValues>();
  const selectedId = Form.useWatch('datasource_id', form);
  const mode = Form.useWatch('mode', form);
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
    if (!type) return;
    const controller = new AbortController();
    requestJson<{ success: boolean; data: Template[] }>(
      `/api/inspection/templates?db_type=${encodeURIComponent(type)}`, { signal: controller.signal },
    ).then(({ success, data }) => {
      if (!success || !Array.isArray(data)) throw new Error();
      if (!controller.signal.aborted) setCatalog({ type, templates: data });
    }).catch(() => { if (!controller.signal.aborted) setCatalog({ type }); });
    return () => controller.abort();
  }, [type, templateAttempt]);

  async function save(values: FormValues) {
    if (saving || !selected || selected.enabled === false) return;
    const cron = values.mode === 'expression'
      ? { expression: String(values.cron.expression ?? '').trim() }
      : Object.fromEntries(cronFields.flatMap(([field]) => {
        const value = String(values.cron[field] ?? '').trim();
        return value ? [[field, value]] : [];
      }));
    if (values.mode === 'fields' && !Object.values(cron).some((value) => value !== '*')) {
      setError('请至少填写一个有具体值的时间字段。');
      return;
    }
    setSaving(true);
    setError(undefined);
    try {
      await requestOperation(job ? `${jobsPath}/${encodeURIComponent(job.id)}` : jobsPath,
        writeOptions(csrfToken, job ? 'PUT' : 'POST', {
          name: values.name.trim(),
          label: values.name.trim(),
          datasource_id: values.datasource_id,
          inspector_name: values.inspector_name?.trim(),
          notify_on_done: values.notify_on_done,
          template_id: values.template_id ?? null,
          cron,
        }));
      saved();
    } catch (failure) {
      setError(operationMessage(failure, '保存失败，请确认巡检周期、数据源和权限后重试。'));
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

  return (
    <Modal open title={job ? '编辑定时任务' : '新建定时任务'} okText="保存任务"
      onOk={() => form.submit()} onCancel={close} closable={!saving} mask={{ closable: !saving }}
      confirmLoading={saving} cancelButtonProps={{ disabled: saving }}
      okButtonProps={{ disabled: !selected || selected.enabled === false }}>
      <Form form={form} layout="vertical" onFinish={(values) => void save(values)} disabled={saving}
        initialValues={{
          name: job?.name,
          datasource_id: currentSource,
          inspector_name: job?.inspector_name ?? inspector,
          template_id: job?.template_id ?? undefined,
          notify_on_done: job?.notify_on_done ?? true,
          mode: job?.cron?.expression ? 'expression' : 'fields',
          cron: job?.cron ?? { hour: '2', minute: '0' },
        }}>
        {error && <Alert type="error" showIcon title={error} className="management-feedback" />}
        <Form.Item name="name" label="任务名称" rules={[{ required: true, whitespace: true }]}>
          <Input />
        </Form.Item>
        {sourceError && <Alert title="数据源加载失败" type="warning" showIcon action={
          <Button size="small" onClick={() => { setSourceError(false); setSourceAttempt((value) => value + 1); }}>重试</Button>
        } />}
        <Form.Item name="datasource_id" label="数据源" rules={[{ required: true }]}>
          <Select aria-label="数据源" showSearch optionFilterProp="label" options={sourceOptions} loading={!sources && !sourceError}
            onChange={() => form.setFieldValue('template_id', undefined)} />
        </Form.Item>
        {templateFailed && <Alert title="模板加载失败" type="warning" showIcon action={
          <Button size="small" onClick={() => { setCatalog(undefined); setTemplateAttempt((value) => value + 1); }}>重试</Button>
        } />}
        <Form.Item name="template_id" label="巡检模板">
          <Select aria-label="巡检模板" showSearch optionFilterProp="label" allowClear options={templateOptions}
            loading={Boolean(type && !templates && !templateFailed)}
            disabled={!type} placeholder="使用默认模板" />
        </Form.Item>
        <Form.Item name="inspector_name" label="巡检人员"><Input /></Form.Item>
        <Form.Item name="mode" label="执行周期" extra="按北京时间（UTC+8）执行">
          <Radio.Group options={[{ value: 'fields', label: '按时间字段' }, { value: 'expression', label: 'Cron 表达式' }]} />
        </Form.Item>
        {mode === 'expression' ? (
          <Form.Item name={['cron', 'expression']} label="Cron 表达式"
            rules={[{ required: true, whitespace: true, message: '请输入 Cron 表达式' }]}>
            <Input aria-label="Cron 表达式" placeholder="例如 0 2 * * mon" />
          </Form.Item>
        ) : (
          <Row gutter={12}>
            {cronFields.map(([key, label]) => (
              <Col span={8} key={key}>
                <Form.Item name={['cron', key]} label={label}>
                  <Input placeholder={key === 'day_of_week' ? '例如 mon-fri' : '留空使用默认值'} />
                </Form.Item>
              </Col>
            ))}
          </Row>
        )}
        <Form.Item name="notify_on_done" label="完成后通知" valuePropName="checked"><Switch /></Form.Item>
      </Form>
    </Modal>
  );
}
