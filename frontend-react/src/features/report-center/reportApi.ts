// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { ApiError } from '../../api/client';
import { requestOperation } from '../../api/management';

export const reportsApi = '/api/report-center';

export type Period = 'week' | 'month' | 'quarter' | 'year';
export type Format = 'xlsx' | 'docx';
export type ReportState = 'queued' | 'generating' | 'failed' | 'draft' | 'published';

export interface Source {
  id: string;
  asset_name: string;
  db_type?: string;
  environment?: string;
}
export interface Inspection { id: string; asset_id: string; observed_at: string }
export interface Deliverable { id: string; title: string; sheets: string[] }
export interface Artifact { artifact_id: string; name: string }
export interface Job {
  id: string;
  report_id: string;
  state: ReportState;
  revision: number;
  version: number;
  created_at: string;
  updated_at: string;
  error?: string;
  artifacts: Artifact[];
  request: { deliverables: string[] };
}
export interface Preview {
  ok: boolean;
  coverage: Record<string, number>;
  sheets: Record<string, number>;
  monitoring?: { status?: string; detail_truncated?: boolean; detail_limit?: number } | null;
}
export interface Verification {
  message: string;
  matches_original?: boolean;
  signature_valid?: boolean;
  watermark_matches?: boolean;
  sha256?: string;
  diff_reason?: string;
  total?: number;
  differences?: { 位置: string; 原值: unknown; 当前值: unknown }[];
}

export const reportStates: Record<ReportState, string> = {
  queued: '待生成', generating: '生成中', failed: '生成失败', draft: '待复核', published: '已完成',
};

export const coverageLabels: Record<string, string> = {
  assets: '数据源', runs: '巡检批次', monitor_samples: '监控样本', monitor_detail_rows: '监控明细行',
  uncollected_days: '缺采集天数', checks: '检查结果', workflows: '服务记录', open_issues: '未结整改',
};

export function reportError(error: unknown, fallback: string) {
  if (error instanceof ApiError && error.status === 401) return '会话已失效，请重新登录。';
  if (error instanceof ApiError && error.status === 403) return '当前账号无权访问对应记录。';
  if (error instanceof ApiError) return error.detail || fallback;
  return error instanceof Error && !(error instanceof TypeError) && error.message ? error.message : fallback;
}

export function downloadUrl(job: Job, artifact?: Artifact) {
  const path = reportsApi + '/' + encodeURIComponent(job.id) + '/download';
  return artifact ? path + '?' + new URLSearchParams({ artifact_id: artifact.artifact_id }) : path;
}

export async function loadReportInputs(query: string, signal: AbortSignal) {
  const params = new URLSearchParams(query);
  const batchId = params.get('batch_id');
  const [catalog, { sources, clusters }, { observations }, batch] = await Promise.all([
    requestOperation<{ ok: boolean; deliverables: Deliverable[]; combinations: Record<string, string[]> }>(reportsApi + '/catalog', { signal }),
    requestOperation<{ ok: boolean; sources: Source[]; clusters: { id: string; name: string; source_ids: string[] }[] }>(reportsApi + '/sources', { signal }),
    requestOperation<{ ok: boolean; observations: Inspection[] }>(reportsApi + '/observations', { signal }),
    batchId ? requestOperation<{ ok: boolean; name: string; result_ids: string[]; unavailable: number }>(
      '/api/operations/batches/' + encodeURIComponent(batchId) + '/results', { signal },
    ) : undefined,
  ]);
  const visible = new Map(sources.map((source) => [source.id, source]));
  const allowed = batch && new Set(batch.result_ids);
  const results = new Map<string, { id: string; sourceIds: string[]; date: string }>();
  for (const observation of observations) {
    if (!observation.id || !visible.has(observation.asset_id) || (allowed && !allowed.has(observation.id))) continue;
    const row = results.get(observation.id) ?? { id: observation.id, sourceIds: [], date: observation.observed_at };
    if (!row.sourceIds.includes(observation.asset_id)) row.sourceIds.push(observation.asset_id);
    if (observation.observed_at > row.date) row.date = observation.observed_at;
    results.set(row.id, row);
  }
  const runId = params.get('run_id');
  const sourceId = params.get('source_id');
  const sourceScope = !batch && !runId && params.get('mode') === 'runs' && sourceId && visible.has(sourceId) ? sourceId : undefined;
  return {
    ...catalog, sources, clusters, batch,
    results: [...results.values()].filter((row) => !sourceScope || row.sourceIds.includes(sourceScope)).sort((a, b) => Date.parse(b.date) - Date.parse(a.date)),
    selection: batch ? (results.size <= 30 ? [...results.keys()] : []) : runId && results.has(runId) ? [runId] : [],
    initialMode: batch || runId || params.get('mode') === 'runs' ? 'runs' : 'period',
    initialSource: sourceId && visible.has(sourceId) ? [sourceId] : [],
    initialReport: params.get('mode') === 'monitor' ? 'monitor' : 'month',
    missingRun: Boolean(runId && !batch && !results.has(runId)),
    sourceScope: sourceScope ? visible.get(sourceScope)?.asset_name : undefined,
  } as const;
}
