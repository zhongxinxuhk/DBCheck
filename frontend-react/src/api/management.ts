// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { useCallback, useEffect, useState } from 'react';

import { ApiError, requestJson } from './client';

type Operation = { ok: boolean; error?: string; msg?: string };

export async function requestOperation<T extends Operation>(path: string, options?: RequestInit) {
  const result = await requestJson<T>(path, options);
  if (!result.ok) throw new Error(result.error || result.msg || '服务未能完成操作。');
  return result;
}

export function writeOptions(csrfToken: string, method: string, data?: FormData | object): RequestInit {
  const headers = new Headers({ 'X-CSRF-Token': csrfToken });
  if (data === undefined || data instanceof FormData) return { method, headers, body: data };
  headers.set('Content-Type', 'application/json');
  return { method, headers, body: JSON.stringify(data) };
}

export function operationMessage(error: unknown, fallback: string) {
  if (error instanceof ApiError) {
    if (error.status === 401) return '会话已失效，请重新登录。';
    if (error.status === 403) return '当前账号无权执行此操作。';
    return fallback;
  }
  return error instanceof Error && error.message ? error.message : fallback;
}

export function useManagementRows<T>(path: string, key: string, pollMs = 0) {
  const [rows, setRows] = useState<T[]>();
  const [error, setError] = useState<Error>();
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;

    async function load() {
      let shouldPoll = Boolean(pollMs);
      try {
        const response = await requestOperation<Operation & Record<string, unknown>>(path, {
          signal: controller.signal,
        });
        const data = response[key];
        if (!Array.isArray(data)) throw new Error('服务返回的列表格式无法识别。');
        if (!controller.signal.aborted) {
          setRows(data);
          setError(undefined);
        }
      } catch (failure) {
        if (failure instanceof ApiError && [401, 403].includes(failure.status)) shouldPoll = false;
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure : new Error('列表加载失败。'));
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
          if (shouldPoll) timer = setTimeout(() => void load(), pollMs);
        }
      }
    }
    void load();
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [path, key, attempt, pollMs]);

  const refresh = useCallback(() => {
    setLoading(true);
    setError(undefined);
    setAttempt((value) => value + 1);
  }, []);
  return { rows, error, loading, refresh };
}
