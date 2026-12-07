// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { Button, Result } from 'antd';
import { Navigate, useLocation } from 'react-router-dom';

import { ApiError } from '../api/client';

export function RequestError({ error, retry }: { error: Error; retry: () => void }) {
  const { pathname, search } = useLocation();
  if (error instanceof ApiError && error.status === 401) {
    return <Navigate replace to={{ pathname: '/login', search: new URLSearchParams({ next: pathname, ...(search ? { nextSearch: search } : {}) }).toString() }} />;
  }
  if (error instanceof ApiError && error.status === 403) {
    return <Result status="403" title="没有访问权限" />;
  }
  return (
    <Result status="error" title="加载失败" subTitle={error.message}
      extra={<Button type="primary" onClick={retry}>重试</Button>} />
  );
}
