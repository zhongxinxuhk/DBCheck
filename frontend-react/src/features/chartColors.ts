// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

export const chartColors = {
  blue: '#4c59ad',
  teal: '#328184',
  orange: '#a8664b',
  purple: '#7866a3',
  rose: '#a45579',
  cyan: '#497eac',
  green: '#627b48',
  ochre: '#927438',
  slate: '#56647b',
} as const;

const databaseColors = new Map<string, string>([
  ['mysql', chartColors.blue],
  ['pg', chartColors.teal],
  ['postgresql', chartColors.teal],
  ['oracle', chartColors.orange],
  ['sqlserver', chartColors.purple],
  ['dm', chartColors.rose],
  ['dm8', chartColors.rose],
  ['gbase8a', chartColors.ochre],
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
