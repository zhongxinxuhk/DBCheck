// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

export const workspaceRoutes = {
  home: '/',
  inventory: '/operations/inventory',
  reportCenter: '/reports/center',
  scheduler: '/inspection/scheduler',
  library: '/intelligence/library',
  trends: '/inspection/trends',
  knowledge: '/intelligence/knowledge',
} as const;

export const legacyWorkspaceUrl = '/';
