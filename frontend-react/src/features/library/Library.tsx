// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { PlusOutlined, ReloadOutlined, UploadOutlined } from '@ant-design/icons';
import { PageContainer } from '@ant-design/pro-components/layout';
import { ProTable, type ProColumns } from '@ant-design/pro-components/table';
import { Alert, App, Button, Form, Input, Modal, Popconfirm, Progress, Select, Tag, Upload } from 'antd';
import { useEffect, useState } from 'react';

import { ApiError } from '../../api/client';
import { operationMessage, requestOperation, useManagementRows, writeOptions } from '../../api/management';
import { RequestError } from '../../app/RequestError';

const documentsPath = '/api/rag/documents';
const types = [
  { value: 'mysql', label: 'MySQL' }, { value: 'pg', label: 'PostgreSQL' }, { value: 'oracle', label: 'Oracle' },
  { value: 'sqlserver', label: 'SQL Server' }, { value: 'dm', label: 'DM8' }, { value: 'tidb', label: 'TiDB' },
];
const databaseName = new Map(types.map(({ value, label }) => [value, label]));
const accept = '.txt,.md,.pdf,.docx,.html';
const allowed = new Set(accept.split(','));
const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });

interface Document {
  doc_id: string;
  db_type: string;
  title: string;
  file_size: number;
  chunk_count: number;
  created_at: string;
}

interface UploadProgress {
  ok: boolean;
  status: 'running' | 'done' | 'error';
  progress?: number;
  stage?: string;
  error?: string;
  message?: string;
}

export default function Library({ csrfToken, canWrite }: { csrfToken: string; canWrite: boolean }) {
  const { message } = App.useApp();
  const { rows, error, loading, refresh } = useManagementRows<Document>(documentsPath, 'documents');
  const [filter, setFilter] = useState<string>();
  const [editor, setEditor] = useState(false);
  const [busy, setBusy] = useState<string>();
  const [failure, setFailure] = useState<string>();
  const [checking, setChecking] = useState(false);
  const [embedding, setEmbedding] = useState<{ ok: boolean; text: string }>();
  const [job, setJob] = useState<{ id: string; title: string }>();
  const [progress, setProgress] = useState<UploadProgress>();
  const [progressError, setProgressError] = useState<string>();
  const [attempt, setAttempt] = useState(0);
  const jobId = job?.id;
  const otherTypes = [...new Set((rows ?? []).map((doc) => doc.db_type))]
    .filter((type) => type && !databaseName.has(type));
  const databaseFilters = [...types, ...otherTypes.map((type) => ({ value: type, label: type }))];
  const settled = progress?.status === 'done' || progress?.status === 'error';

  useEffect(() => {
    if (!jobId) return;
    const id = jobId;
    const controller = new AbortController();
    const deadline = Date.now() + 10 * 60_000;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const result = await requestOperation<UploadProgress>(`/api/rag/upload-progress/${encodeURIComponent(id)}`,
          { signal: controller.signal });
        if (controller.signal.aborted) return;
        setProgress(result);
        if (result.status === 'running' && Date.now() < deadline) {
          timer = setTimeout(() => void poll(), 1500);
        } else if (result.status === 'running') {
          setProgressError('等待时间较长，可继续查询导入进度。');
        } else if (result.status !== 'done' && result.status !== 'error') {
          setProgressError('服务返回的导入状态无法识别。');
        }
      } catch {
        if (!controller.signal.aborted) setProgressError('进度查询失败，可继续查询。');
      }
    }
    void poll();
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [jobId, attempt]);

  useEffect(() => {
    if (progress?.status === 'done') refresh();
  }, [progress?.status, refresh]);

  async function checkEmbedding() {
    setChecking(true);
    try {
      const data = await requestOperation<{ ok: boolean; model?: string; backend?: string }>('/api/rag/ollama-status');
      const detail = [data.backend, data.model].filter(Boolean).join(' · ');
      setEmbedding({ ok: true, text: detail ? `Embedding 已连接 · ${detail}` : 'Embedding 已连接' });
    } catch {
      setEmbedding({ ok: false, text: 'Embedding 检查失败，请确认服务配置或稍后重试。' });
    } finally {
      setChecking(false);
    }
  }

  async function remove(doc: Document) {
    if (busy) return;
    setBusy(doc.doc_id);
    setFailure(undefined);
    try {
      await requestOperation(`${documentsPath}/${encodeURIComponent(doc.doc_id)}`, writeOptions(csrfToken, 'DELETE'));
      void message.success('文档已删除');
      refresh();
    } catch (problem) {
      setFailure(operationMessage(problem, '删除失败，请刷新文档列表后重试。'));
    } finally {
      setBusy(undefined);
    }
  }

  const columns: ProColumns<Document>[] = [
    { title: '文档标题', dataIndex: 'title', ellipsis: true },
    { title: '数据库类型', render: (_, doc) => <Tag>{databaseName.get(doc.db_type) ?? doc.db_type}</Tag> },
    { title: '分块数', dataIndex: 'chunk_count' },
    { title: '文件大小', render: (_, doc) => Number.isFinite(doc.file_size) ? `${(doc.file_size / 1024).toFixed(1)} KB` : '—' },
    {
      title: '导入时间',
      render: (_, doc) => {
        const time = Date.parse(doc.created_at);
        return Number.isFinite(time) ? dateFormat.format(time) : doc.created_at || '—';
      },
    },
  ];

  if (canWrite) columns.push({
    title: '操作', valueType: 'option',
    render: (_, doc) => (
      <Popconfirm title="删除此文档及其知识分块？" onConfirm={() => remove(doc)}>
        <Button danger type="link" size="small" disabled={Boolean(busy)} loading={busy === doc.doc_id}>删除</Button>
      </Popconfirm>
    ),
  });

  return (
    <PageContainer title="知识库">
      {embedding && <Alert className="management-feedback" type={embedding.ok ? 'success' : 'warning'} showIcon
        title={embedding.text} />}
      {failure && <Alert className="management-feedback" type="error" showIcon title={failure} />}
      {error && rows && <Alert className="management-feedback" type="warning" showIcon title="文档列表刷新失败" />}
      {job && <Alert className="management-feedback"
        type={progress?.status === 'error' ? 'error' : progressError ? 'warning' : settled ? 'success' : 'info'}
        title={job.title}
        description={<>
          <Progress percent={progress?.status === 'done' ? 100 : progress?.progress ?? 0}
            status={progress?.status === 'error' ? 'exception' : settled ? 'success' : 'active'} />
          <div role="status">{progressError || progress?.error || progress?.message || progress?.stage || '等待处理'}</div>
        </>}
        action={progressError && <Button size="small" onClick={() => {
          setProgressError(undefined);
          setAttempt((value) => value + 1);
        }}>继续查询</Button>}
        closable={settled ? { onClose: () => { setJob(undefined); setProgress(undefined); } } : false}
      />}
      {error && (!rows || (error instanceof ApiError && [401, 403].includes(error.status)))
        ? <RequestError error={error} retry={refresh} />
        : <ProTable<Document> className="management-table" rowKey="doc_id" columns={columns} loading={loading} search={false} options={false}
          dataSource={filter ? (rows ?? []).filter((doc) => doc.db_type === filter) : rows ?? []}
          scroll={{ x: 670 }} locale={{ emptyText: '暂无知识库文档' }}
          pagination={{ pageSize: 10, hideOnSinglePage: true }}
          toolBarRender={() => [
            <Select key="type" aria-label="筛选数据库类型" value={filter} onChange={setFilter}
              placeholder="全部数据库类型" allowClear options={databaseFilters} style={{ minWidth: 155 }} />,
            <Button key="check" onClick={() => void checkEmbedding()} loading={checking}>检查 Embedding</Button>,
            <Button key="refresh" icon={<ReloadOutlined />} onClick={refresh}>刷新</Button>,
            canWrite && <Button key="add" type="primary" icon={<PlusOutlined />}
              disabled={Boolean(job && !settled)} onClick={() => setEditor(true)}>导入文档</Button>,
          ]} />}
      {editor && <UploadDialog csrfToken={csrfToken} close={() => setEditor(false)}
        start={(id, title) => {
          setProgress(undefined);
          setProgressError(undefined);
          setJob({ id, title });
          setEditor(false);
        }} />}
    </PageContainer>
  );
}

function UploadDialog({ csrfToken, close, start }: {
  csrfToken: string;
  close: () => void;
  start: (id: string, title: string) => void;
}) {
  const [form] = Form.useForm<{ db_type: string; title?: string }>();
  const [file, setFile] = useState<File>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();

  async function submit({ db_type, title }: { db_type: string; title?: string }) {
    if (!file || saving) return;
    setSaving(true);
    setError(undefined);
    const name = title?.trim() || file.name;
    const body = new FormData();
    body.set('file', file);
    body.set('db_type', db_type);
    body.set('title', name);
    try {
      const response = await requestOperation<{ ok: boolean; task_id?: string }>(
        documentsPath, writeOptions(csrfToken, 'POST', body));
      if (!response.task_id) throw new Error('服务未返回导入编号，请先刷新文档列表确认结果。');
      start(response.task_id, name);
    } catch (problem) {
      setError(problem instanceof ApiError && problem.status === 413
        ? '文件超过当前服务的上传大小限制。'
        : operationMessage(problem, '提交导入失败，请稍后重试。'));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal open title="导入知识库文档" okText="开始导入" onOk={() => form.submit()} onCancel={close}
      closable={!saving} mask={{ closable: !saving }} cancelButtonProps={{ disabled: saving }}
      confirmLoading={saving} okButtonProps={{ disabled: !file }}>
      <Form form={form} layout="vertical" disabled={saving} onFinish={(values) => void submit(values)}>
        {error && <Alert className="management-feedback" type="error" showIcon title={error} />}
        <Form.Item label="文档文件" required extra="支持 TXT、Markdown、PDF、DOCX 和 HTML">
          <Upload accept={accept} maxCount={1} fileList={file ? [{ uid: 'selected', name: file.name }] : []}
            beforeUpload={(selected) => {
              const ext = selected.name.slice(selected.name.lastIndexOf('.')).toLowerCase();
              if (!allowed.has(ext)) {
                setError('请选择支持的文档格式。');
              } else {
                setError(undefined);
                setFile(selected);
              }
              return false;
            }} onRemove={() => setFile(undefined)}>
            <Button icon={<UploadOutlined />} disabled={saving}>选择文件</Button>
          </Upload>
        </Form.Item>
        <Form.Item name="db_type" label="适用数据库" rules={[{ required: true }]}>
          <Select aria-label="适用数据库" options={types} />
        </Form.Item>
        <Form.Item name="title" label="文档标题"><Input placeholder="默认使用文件名" /></Form.Item>
      </Form>
    </Modal>
  );
}
