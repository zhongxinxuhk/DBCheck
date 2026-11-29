// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

export const workspaceRoutes = {
  home: '/',
  inventory: '/operations/inventory',
  trends: '/inspection/trends',
  knowledge: '/intelligence/knowledge',
} as const;

export const legacyWorkspaceUrl = import.meta.env.DEV ? '/legacy/' : '/';
