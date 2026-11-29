// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig(({ command }) => {
  const backend = {
    target: process.env.DBCHECK_DEV_BACKEND ?? 'http://127.0.0.1:5003',
    // Flask checks the browser's Origin against the original Host on login.
    changeOrigin: false,
  };

  return {
    plugins: [react()],
    base: command === 'build' ? '/app/' : '/',
    build: {
      license: { fileName: 'THIRD-PARTY-LICENSES.md' },
    },
    server: {
      host: '127.0.0.1',
      strictPort: true,
      proxy: {
        '^/(?:api|um|operations|static|icons|plugin-logo)/': backend,
        '^/(?:favicon[^/]*|apple-touch-icon[.]png|dbcheck_logo_icon[.]png|version[.]json)(?:[?].*)?$': backend,
        '^/(?:[?].*)?$': backend,
      },
    },
  };
});
