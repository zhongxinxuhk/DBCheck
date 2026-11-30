// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { resolve } from 'node:path';
import react from '@vitejs/plugin-react';
import { defineConfig, searchForWorkspaceRoot } from 'vite';

export default defineConfig(() => {
  const backend = {
    target: process.env.DBCHECK_DEV_BACKEND ?? 'http://127.0.0.1:5003',
    // Flask checks the browser's Origin against the original Host on login.
    changeOrigin: false,
  };

  return {
    plugins: [
      react(),
      {
        name: 'dbpulse-app-trailing-slash',
        configureServer(server) {
          server.middlewares.use((request, response, next) => {
            const url = new URL(request.url ?? '/', 'http://localhost');
            if (url.pathname !== '/app' || !['GET', 'HEAD'].includes(request.method ?? '')) {
              return next();
            }
            response.writeHead(308, { Location: '/app/' + url.search });
            response.end();
          });
        },
      },
    ],
    base: '/app/',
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
        '/socket.io/': { ...backend, ws: true },
        '^/legacy/?(?:[?].*)?$': { ...backend, rewrite: (path) => path.replace(/^\/legacy\/?/, '/') },
        // Flask owns the embedded UI and all other HTTP routes, including login redirects.
        '^/(?!app(?:[/?]|$))': backend,
      },
    },
  };
});
