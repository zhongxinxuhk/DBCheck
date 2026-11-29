// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { ProConfigProvider, zhCNIntl } from '@ant-design/pro-components/provider';
import { App, ConfigProvider, Spin } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { lazy, StrictMode, Suspense } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Route, Routes } from 'react-router-dom';

import favicon from '../../assets/web/favicon.png';
import { legacyWorkspaceUrl } from './app/routes';
import './workspace.css';

const Login = lazy(() => import('./app/Login'));
const Workspace = lazy(() => import('./app/Workspace'));

function renderWorkspace() {
  const { hash, pathname, search } = window.location;
  // The development gateway forwards root bookmarks to /app/ with their hash intact.
  if (import.meta.env.DEV && pathname === '/app/' && /^#[a-z][a-z0-9-]*$/.test(hash)) {
    if (hash !== '#home') {
      window.location.replace(legacyWorkspaceUrl + search + hash);
      return;
    }
    window.history.replaceState(window.history.state, '', pathname + search);
  }
  const faviconLink = document.querySelector<HTMLLinkElement>('link[rel=icon]');
  if (faviconLink) faviconLink.href = favicon;
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <ConfigProvider locale={zhCN} button={{ autoInsertSpace: false }}>
        <ProConfigProvider intl={zhCNIntl}>
          <App>
            <BrowserRouter basename="/app">
              <Suspense fallback={<div className="page-loading"><Spin size="large" /></div>}>
                <Routes>
                  <Route path="login" element={<Login />} />
                  <Route path="*" element={<Workspace />} />
                </Routes>
              </Suspense>
            </BrowserRouter>
          </App>
        </ProConfigProvider>
      </ConfigProvider>
    </StrictMode>,
  );
}

renderWorkspace();
