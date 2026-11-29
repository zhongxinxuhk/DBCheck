// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { resolve } from 'node:path';
import react from '@vitejs/plugin-react';
import { defineConfig, searchForWorkspaceRoot, type Plugin } from 'vite';

function workspaceEntry(): Plugin {
  return {
    name: 'dbpulse-workspace-entry',
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const url = new URL(request.url ?? '/', 'http://localhost');
        if (!['GET', 'HEAD'].includes(request.method ?? '') || url.pathname !== '/') {
          next();
          return;
        }
        // The old Flask login returns to /?token=... to establish its session.
        const target = url.searchParams.has('token') ? '/legacy/' : '/app/';
        response.writeHead(302, { Location: target + url.search, 'Cache-Control': 'no-store' });
        response.end();
      });
    },
  };
}

export default defineConfig(({ command }) => {
  const backend = {
    target: process.env.DBCHECK_DEV_BACKEND ?? 'http://127.0.0.1:5003',
    // Flask checks the browser's Origin against the original Host on login.
    changeOrigin: false,
  };

  return {
    plugins: [react(), workspaceEntry()],
    base: command === 'build' ? '/app/' : '/',
    build: {
      license: { fileName: 'THIRD-PARTY-LICENSES.md' },
    },
    server: {
      host: '127.0.0.1',
      strictPort: true,
      fs: {
        allow: [
          searchForWorkspaceRoot(import.meta.dirname),
          resolve(import.meta.dirname, '../assets/web'),
        ],
      },
      proxy: {
        '^/legacy/(?:[?].*)?$': { ...backend, rewrite: (path) => path.replace(/^\/legacy/, '') },
        '^/(?:api|um|operations|static|icons|plugin-logo|reports|cluster-inspections|share)/': backend,
        '^/(?:services|clusters|monitor-screen)(?:[?].*)?$': backend,
        '^/(?:favicon[^/]*|apple-touch-icon[.]png|db(?:check|pulse)_logo[^/]*[.]png|version[.]json)(?:[?].*)?$': backend,
        '/socket.io/': { ...backend, ws: true },
      },
    },
  };
});
