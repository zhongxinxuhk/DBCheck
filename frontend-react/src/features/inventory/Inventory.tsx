// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { ReloadOutlined } from '@ant-design/icons';
import { ProDescriptions } from '@ant-design/pro-components/descriptions';
import { PageContainer } from '@ant-design/pro-components/layout';
import { ProTable, type ProColumns } from '@ant-design/pro-components/table';
import { Button, Drawer, Tag } from 'antd';
import { useEffect, useState } from 'react';

import { ApiError, requestJson } from '../../api/client';
import { RequestError } from '../../app/RequestError';

interface InventoryRecord {
  id: string;
  configuration_id: string;
  source: { name: string; db_type: string; enabled: boolean | number };
  metadata: { system?: string; environment?: string };
}

interface InventoryRow {
  id: string;
  configurationId: string;
  name: string;
  dbType: string;
  system?: string;
  environment?: string;
  enabled: boolean;
}

interface Filters {
  name?: string;
  dbType?: string;
  system?: string;
  environment?: string;
}

function rowFromRecord(record: InventoryRecord): InventoryRow {
  return {
    id: record.id,
    configurationId: record.configuration_id,
    name: record.source.name,
    dbType: record.source.db_type,
    system: record.metadata.system,
    environment: record.metadata.environment,
    enabled: Boolean(record.source.enabled),
  };
}

function choices(values: (string | undefined)[]) {
  const valid = values.filter((value): value is string => Boolean(value));
  return new Map([...new Set(valid)].sort().map((value) => [value, value]));
}

export default function Inventory() {
  const [rows, setRows] = useState<InventoryRow[]>([]);
  const [filters, setFilters] = useState<Filters>({});
  const [page, setPage] = useState({ current: 1, pageSize: 10 });
  const [selected, setSelected] = useState<InventoryRow>();
  const [error, setError] = useState<Error>();
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    requestJson<{ ok: boolean; records?: InventoryRecord[] }>(
      '/api/operations/inventory?include_credentials=0', { signal: request.signal },
    ).then(({ ok, records }) => {
      if (!ok || !Array.isArray(records)) throw new ApiError(500, '台账接口返回异常。');
      if (!request.signal.aborted) setRows(records.map(rowFromRecord));
    }).catch((failure: Error) => {
      if (!request.signal.aborted) {
        setRows([]);
        setError(failure);
      }
    }).finally(() => {
      if (!request.signal.aborted) setLoading(false);
    });
    return () => request.abort();
  }, [attempt]);

  function reload() {
    setSelected(undefined);
    setError(undefined);
    setLoading(true);
    setPage((current) => ({ ...current, current: 1 }));
    setAttempt((current) => current + 1);
  }

  function applyFilters(values: Filters) {
    setFilters(values);
    setPage((current) => ({ ...current, current: 1 }));
  }

  const search = filters.name?.trim().toLowerCase();
  const visibleRows = rows.filter((row) =>
    (!search || row.name.toLowerCase().includes(search) || row.configurationId.toLowerCase().includes(search))
    && (!filters.dbType || row.dbType === filters.dbType)
    && (!filters.system || row.system === filters.system)
    && (!filters.environment || row.environment === filters.environment),
  );

  const columns: ProColumns<InventoryRow>[] = [
    {
      title: '资产名称',
      dataIndex: 'name',
      fieldProps: { placeholder: '资产名称或配置项编号' },
      render: (_, row) => <Button type="link" onClick={() => setSelected(row)}>{row.name}</Button>,
    },
    { title: '配置项编号', dataIndex: 'configurationId', search: false },
    { title: '数据库类型', dataIndex: 'dbType', valueEnum: choices(rows.map((row) => row.dbType)) },
    { title: '所属系统', dataIndex: 'system', valueEnum: choices(rows.map((row) => row.system)) },
    { title: '环境', dataIndex: 'environment', valueEnum: choices(rows.map((row) => row.environment)) },
    {
      title: '状态', dataIndex: 'enabled', search: false,
      render: (_, row) => <Tag color={row.enabled ? 'success' : 'default'}>
        {row.enabled ? '已启用' : '已停用'}
      </Tag>,
    },
  ];

  return (
    <PageContainer title="运维台账" tags={<Tag>只读</Tag>} extra={[
      <Button key="legacy" href="/operations/inventory">打开旧版台账</Button>,
    ]}>
      {error ? <RequestError error={error} retry={reload} /> : (
        <ProTable<InventoryRow, Filters>
          rowKey="id"
          columns={columns}
          dataSource={visibleRows}
          loading={loading}
          search={{ labelWidth: 'auto', defaultCollapsed: false }}
          onSubmit={applyFilters}
          onReset={() => applyFilters({})}
          options={false}
          toolBarRender={() => [
            <Button key="reload" icon={<ReloadOutlined />} loading={loading} onClick={reload}>刷新</Button>,
          ]}
          pagination={{
            ...page,
            showSizeChanger: true,
            showTotal: (total) => `共 ${total} 条`,
            onChange: (current, pageSize) => setPage({ current, pageSize }),
          }}
          scroll={{ x: 760 }}
          locale={{ emptyText: rows.length ? '没有符合筛选条件的资产' : '暂无可见资产' }}
        />
      )}
      <Drawer title="资产详情" open={Boolean(selected)} onClose={() => setSelected(undefined)}>
        {selected && <ProDescriptions<InventoryRow> column={1} dataSource={selected} columns={[
          { title: '资产名称', dataIndex: 'name' },
          { title: '配置项编号', dataIndex: 'configurationId' },
          { title: '数据库类型', dataIndex: 'dbType' },
          { title: '所属系统', dataIndex: 'system' },
          { title: '环境', dataIndex: 'environment' },
          { title: '状态', render: () => selected.enabled ? '已启用' : '已停用' },
        ]} />}
      </Drawer>
    </PageContainer>
  );
}
