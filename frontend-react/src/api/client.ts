// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

export class ApiError extends Error {
  constructor(readonly status: number, message: string, readonly detail?: string) {
    super(message);
  }
}

export async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set('Accept', 'application/json');
  const response = await fetch(path, { ...options, credentials: 'same-origin', headers });
  if (!response.ok) {
    const detail = response.headers.get('content-type')?.includes('application/json')
      ? await response.json().catch(() => undefined) : undefined;
    throw new ApiError(response.status, '请求失败，请稍后重试。', typeof detail?.error === 'string' ? detail.error : undefined);
  }
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new ApiError(500, '服务返回了无法识别的数据。');
  }
  return response.json() as Promise<T>;
}

export function clearEmbeddedLogin() {
  try {
    // The embedded UI can also authenticate with the legacy bearer token.
    localStorage.removeItem('token');
    localStorage.removeItem('user');
  } catch {
    // The Flask session remains usable when browser storage is unavailable.
  }
}
