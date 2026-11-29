// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

export const chartColors = {
  blue: '#2563eb',
  teal: '#0f766e',
  orange: '#b45309',
  purple: '#7c3aed',
  rose: '#be185d',
  cyan: '#0e7490',
  green: '#4d7c0f',
  slate: '#475569',
} as const;

const databaseColors = new Map<string, string>([
  ['mysql', chartColors.blue],
  ['pg', chartColors.teal],
  ['postgresql', chartColors.teal],
  ['oracle', chartColors.orange],
  ['sqlserver', chartColors.purple],
  ['dm', chartColors.rose],
  ['dm8', chartColors.rose],
  ['redis', chartColors.slate],
  ['tidb', chartColors.cyan],
  ['mongodb', chartColors.green],
]);
const fallbackColors = Object.values(chartColors);

export function databaseColor(type: string) {
  const known = databaseColors.get(type);
  if (known) return known;
  let hash = 0;
  for (const character of type) {
    hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  }
  return fallbackColors[hash % fallbackColors.length];
}
