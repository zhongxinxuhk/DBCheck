// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { AppstoreOutlined, BookOutlined, ClockCircleOutlined, CommentOutlined, DatabaseOutlined, FileTextOutlined, LineChartOutlined, LogoutOutlined, RollbackOutlined, UserOutlined } from '@ant-design/icons';
import { PageContainer, ProLayout } from '@ant-design/pro-components/layout';
import { App, Button, Result, Spin } from 'antd';
import { lazy, Suspense, useEffect, useState } from 'react';
import { Link, Route, Routes, useLocation, useNavigate } from 'react-router-dom';

import wordmark from '../../../assets/web/dbpulse_logo_horizontal_light.png';
import partnerLogo from '../../../assets/web/workspace-partner-logo.png';
import { ApiError, clearEmbeddedLogin, requestJson } from '../api/client';
import { RequestError } from './RequestError';
import { legacyWorkspaceUrl, workspaceRoutes } from './routes';

const Home = lazy(() => import('../features/home/Home'));
const Inventory = lazy(() => import('../features/inventory/Inventory'));
const ReportCenter = lazy(() => import('../features/report-center/ReportCenter'));
const Scheduler = lazy(() => import('../features/scheduler/Scheduler'));
const Library = lazy(() => import('../features/library/Library'));
const Trend = lazy(() => import('../features/trend/Trend'));
const Knowledge = lazy(() => import('../features/knowledge/Knowledge'));
const navigation = {
  path: '/',
  routes: [
    { path: workspaceRoutes.home, name: '工作台', icon: <AppstoreOutlined /> },
    { path: workspaceRoutes.inventory, name: '运维台账', icon: <DatabaseOutlined /> },
    { path: workspaceRoutes.reportCenter, name: '报告中心', permission: 'report-center', icon: <FileTextOutlined /> },
    { path: workspaceRoutes.scheduler, name: '定时巡检', permission: 'scheduler', icon: <ClockCircleOutlined /> },
    { path: workspaceRoutes.trends, name: '巡检趋势', permission: 'trend', icon: <LineChartOutlined /> },
    { path: workspaceRoutes.library, name: '知识库', permission: 'rag', icon: <BookOutlined /> },
    { path: workspaceRoutes.knowledge, name: 'BIC-QA 知识对话', permission: 'bicqa', icon: <CommentOutlined /> },
  ],
};

interface Session {
  logged_in: boolean;
  csrf_token: string;
  user: { username: string; nickname?: string; roles?: string[] };
  menus?: { menu_code: string }[];
}

export default function Workspace() {
  const location = useLocation();
  const navigate = useNavigate();
  const { message } = App.useApp();
  const [session, setSession] = useState<Session>();
  const [loggingOut, setLoggingOut] = useState(false);
  const [error, setError] = useState<Error>();
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    requestJson<{ code: number; data?: Session }>(
      '/api/um/auth/status', { signal: request.signal },
    ).then(({ code, data }) => {
      if (code !== 0 || !data?.logged_in) {
        throw new ApiError(code === 403 ? 403 : 401, '请先登录。');
      }
      if (!data.csrf_token) throw new ApiError(500, '后端未提供会话校验信息，请检查后端版本。');
      if (!request.signal.aborted) setSession(data);
    }).catch((failure: Error) => {
      if (!request.signal.aborted) setError(failure);
    });
    return () => request.abort();
  }, [attempt]);

  if (error) {
    return <RequestError error={error} retry={() => {
      setError(undefined);
      setAttempt((current) => current + 1);
    }} />;
  }
  if (!session) return <div className="page-loading"><Spin size="large" /></div>;

  const permissions = new Set(session.menus?.map(({ menu_code }) => menu_code));
  const roles = session.user.roles ?? [];
  const admin = roles.includes('admin');
  const canWrite = admin || roles.includes('operator');
  const routes = navigation.routes.filter(({ permission }) => !permission || permissions.has(permission));

  async function signOut(csrfToken: string) {
    setLoggingOut(true);
    try {
      const { code } = await requestJson<{ code: number }>('/api/um/auth/logout', {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrfToken },
      });
      if (code !== 0) throw new ApiError(code, '退出失败。');
      clearEmbeddedLogin();
      navigate('/login', { replace: true });
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        clearEmbeddedLogin();
        navigate('/login', { replace: true });
      } else {
        void message.error('退出失败，请稍后重试。');
      }
    } finally {
      setLoggingOut(false);
    }
  }

  return (
    <ProLayout
      title="DBPulse"
      logo={
        <span className="workspace-brand-marks">
          <span className="workspace-brand-wordmark"><img src={wordmark} alt="DBPulse" /></span>
          <span className="workspace-brand-divider" aria-hidden="true" />
          <span className="workspace-brand-partner"><img src={partnerLogo} alt="联合品牌" /></span>
        </span>
      }
      layout="mix"
      location={location}
      route={{ ...navigation, routes }}
      menuItemRender={(item, element) => <Link to={item.path ?? '/'}>{element}</Link>}
      headerTitleRender={(logo) => <Link className="workspace-brand" to="/" aria-label="DBPulse 工作台">{logo}</Link>}
      avatarProps={{
        title: <span className="workspace-avatar-name">{session.user.nickname || session.user.username}</span>,
        icon: <UserOutlined />,
        size: 'small',
      }}
      actionsRender={() => [
        <Button key="legacy" type="text" href={legacyWorkspaceUrl} icon={<RollbackOutlined />}
          aria-label="旧版工作台" title="旧版工作台"><span className="workspace-header-label">旧版工作台</span></Button>,
        <Button key="logout" type="text" icon={<LogoutOutlined />} loading={loggingOut}
          aria-label="退出登录" title="退出登录" onClick={() => void signOut(session.csrf_token)}>
          <span className="workspace-header-label">退出登录</span>
        </Button>,
      ]}
    >
      <Suspense fallback={<div className="page-loading"><Spin size="large" /></div>}>
        <Routes>
          <Route index element={<Home permissions={permissions} />} />
          <Route path={workspaceRoutes.inventory} element={<Inventory />} />
          <Route path={workspaceRoutes.reportCenter} element={permissions.has('report-center')
            ? <ReportCenter csrfToken={session.csrf_token} canWrite={canWrite} /> : <Result status="403" title="没有访问权限" />} />
          <Route path={workspaceRoutes.scheduler} element={permissions.has('scheduler')
            ? <Scheduler csrfToken={session.csrf_token} canWrite={canWrite} admin={admin} canViewReports={permissions.has('report-center')}
                inspector={session.user.nickname || session.user.username} />
            : <Result status="403" title="没有访问权限" />} />
          <Route path={workspaceRoutes.library} element={permissions.has('rag')
            ? <Library csrfToken={session.csrf_token} canWrite={canWrite} />
            : <Result status="403" title="没有访问权限" />} />
          <Route path={workspaceRoutes.trends} element={permissions.has('trend')
            ? <Trend /> : <Result status="403" title="没有访问权限" />} />
          <Route path={workspaceRoutes.knowledge} element={permissions.has('bicqa')
            ? <Knowledge csrfToken={session.csrf_token} /> : <Result status="403" title="没有访问权限" />} />
          <Route path="*" element={
            <Result status="404" title="页面不存在" extra={<Link to="/">返回工作台</Link>} />
          } />
        </Routes>
      </Suspense>
    </ProLayout>
  );
}
