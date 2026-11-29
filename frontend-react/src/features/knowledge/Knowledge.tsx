// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { Bubble, Sender, XProvider } from '@ant-design/x';
import { XMarkdown } from '@ant-design/x-markdown';
import '@ant-design/x-markdown/themes/light.css';
import { ProCard } from '@ant-design/pro-components/card';
import { PageContainer } from '@ant-design/pro-components/layout';
import { Alert, Button, Empty, Flex, Select, Skeleton, Tag } from 'antd';
import { useEffect, useRef, useState } from 'react';

import { ApiError, requestJson } from '../../api/client';
import { RequestError } from '../../app/RequestError';
import { legacyWorkspaceUrl } from '../../app/routes';

interface KnowledgeConfig {
  enabled: boolean;
  has_key: boolean;
  enable_masking?: boolean;
  default_dbtype?: string;
}

interface Answer {
  ok: boolean;
  result?: string;
  error?: string;
  error_code?: string;
}

interface Turn {
  id: number;
  question: string;
  answer?: string;
}

const databaseOptions = Object.entries({
  '': '自动', mysql: 'MySQL', postgresql: 'PostgreSQL', oracle: 'Oracle', sqlserver: 'SQL Server',
  mariadb: 'MariaDB', dm8: '达梦 DM8', hgdb: 'HGDB', kingbase: 'Kingbase',
  mongodb: 'MongoDB', other: '其他',
}).map(([value, label]) => ({ value, label }));

function knowledgeMarkdown(content: string) {
  // The service also returns section titles as plain text on their own line.
  const section = /^\s*(现象解读|根因排序|定位命令|处置建议)\s*[:：]?\s*$/;
  let fence: string | undefined;
  return content.split(/\r?\n/).map((line) => {
    const delimiter = /^\s*(`{3,}|~{3,})/.exec(line)?.[1];
    if (delimiter) {
      if (!fence) fence = delimiter;
      else if (delimiter[0] === fence[0] && delimiter.length >= fence.length) fence = undefined;
    }
    return fence ? line : line.replace(section, '\n### $1\n');
  }).join('\n');
}

const bubbleRoles = {
  ai: {
    placement: 'start' as const,
    contentRender: (content: string) => (
      <XMarkdown
        content={knowledgeMarkdown(content) || '（无内容）'}
        className="x-markdown-light"
        openLinksInNewTab
        dompurifyConfig={{
          ALLOWED_TAGS: ['p', 'br', 'pre', 'code', 'strong', 'em', 'del', 'blockquote', 'ul', 'ol', 'li',
            'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'a', 'hr'],
          ALLOWED_ATTR: ['href', 'title', 'target', 'rel'],
          ALLOW_DATA_ATTR: false,
        }}
      />
    ),
  },
  user: { placement: 'end' as const },
};

export default function Knowledge({ csrfToken }: { csrfToken: string }) {
  const [config, setConfig] = useState<KnowledgeConfig>();
  const [database, setDatabase] = useState('');
  const [content, setContent] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState<number>();
  const [error, setError] = useState<Error>();
  const [sendError, setSendError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const requestRef = useRef<AbortController>(null);
  const nextId = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    requestJson<KnowledgeConfig>('/api/bicqa/config', { signal: controller.signal })
      .then((response) => {
        if (!controller.signal.aborted) {
          setConfig(response);
          setDatabase(response.default_dbtype ?? '');
        }
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) setError(failure);
      });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => () => requestRef.current?.abort(), []);

  async function send(input: string) {
    const question = input.trim();
    if (!question || requestRef.current || !config?.enabled || !config.has_key) return;
    const controller = new AbortController();
    requestRef.current = controller;
    const id = nextId.current++;
    setPending(id);
    setSendError('');
    setTurns((previous) => [...previous, { id, question }]);
    try {
      const response = await requestJson<Answer>('/api/bicqa/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken },
        body: JSON.stringify({ question, dbtype: database, mask: config.enable_masking !== false }),
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      if (!response.ok) {
        setSendError([response.error || 'BIC-QA 调用失败。', response.error_code].filter(Boolean).join(' · '));
        return;
      }
      setTurns((previous) => previous.map((turn) => turn.id === id ? { ...turn, answer: response.result ?? '' } : turn));
      setContent('');
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) setError(failure);
      else setSendError(failure instanceof ApiError && failure.status === 403
        ? '当前账号没有发送权限，或会话已失效。'
        : '请求失败，请稍后重试。');
    } finally {
      if (requestRef.current === controller) {
        requestRef.current = null;
        setPending(undefined);
      }
    }
  }

  const ready = Boolean(config?.enabled && config.has_key);
  const items = turns.flatMap(({ id, question, answer }) => [
    { key: `${id}-question`, role: 'user', content: question },
    ...(answer !== undefined || id === pending
      ? [{ key: `${id}-answer`, role: 'ai', content: answer ?? '', loading: id === pending }]
      : []),
  ]);

  return (
    <PageContainer title="BIC-QA 知识对话" extra={<Button href={legacyWorkspaceUrl}>返回旧版工作台</Button>}>
      {error ? <RequestError error={error} retry={() => {
        setError(undefined);
        setAttempt((current) => current + 1);
      }} /> : !config ? <Skeleton active /> : (
        <XProvider>
          <ProCard>
            <Flex vertical gap="middle">
              <Flex gap="small" align="center" wrap>
                <Select aria-label="数据库类型" value={database} options={databaseOptions}
                  onChange={setDatabase} className="knowledge-database" />
                <Tag color={ready ? 'success' : 'default'}>{ready ? '已启用' : '未启用'}</Tag>
                <Tag>{config.enable_masking !== false ? '外发脱敏已开启' : '外发脱敏已关闭'}</Tag>
                <Button onClick={() => setAttempt((current) => current + 1)}>刷新配置</Button>
              </Flex>
              {!ready && <Alert type="warning" showIcon title="请在旧版工作台的 BIC-QA 知识库中启用并配置服务。" />}
              {turns.length ? <Bubble.List className="knowledge-history" items={items} role={bubbleRoles} />
                : <Empty description="暂无对话" />}
              {sendError && <Alert type="error" showIcon title={sendError} />}
              <Sender
                placeholder="输入数据库运维问题"
                value={content}
                onChange={setContent}
                disabled={!ready}
                readOnly={pending !== undefined}
                loading={pending !== undefined}
                suffix={pending !== undefined ? false : undefined}
                onSubmit={(value) => void send(value)}
                autoSize={{ minRows: 3, maxRows: 8 }}
              />
            </Flex>
          </ProCard>
        </XProvider>
      )}
    </PageContainer>
  );
}
