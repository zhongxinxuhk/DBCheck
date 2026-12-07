// Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import { LoginForm, ProFormText } from '@ant-design/pro-components/form';
import { Alert, Button, Card } from 'antd';
import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';

import wordmark from '../../../assets/web/dbpulse_logo_horizontal_light.png';
import { ApiError, clearEmbeddedLogin, requestJson } from '../api/client';
import { workspaceRoutes } from './routes';

interface Credentials {
  username: string;
  password: string;
}

export default function Login() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [error, setError] = useState('');

  async function signIn(values: Credentials) {
    setError('');
    try {
      const { code } = await requestJson<{ code: number }>('/api/um/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(values),
      });
      if (code !== 0) throw new ApiError(code, '登录失败。');
      clearEmbeddedLogin();
      const destination = Object.values(workspaceRoutes).find((path) => path === params.get('next'));
      const search = destination ? new URLSearchParams(params.get('nextSearch') ?? '').toString() : '';
      navigate({ pathname: destination ?? workspaceRoutes.home, search }, { replace: true });
    } catch (failure) {
      setError(failure instanceof ApiError && failure.status === 401
        ? '用户名或密码错误。'
        : '登录失败，请稍后重试。');
    }
  }

  return (
    <main className="login-page">
      <Card>
        <LoginForm<Credentials> title={<img className="login-wordmark" src={wordmark} alt="DBPulse" width="720" height="220" />}
          subTitle="数据库智能巡检系统"
          onFinish={signIn} submitter={{ searchConfig: { submitText: '登录' } }}>
          {error && <Alert type="error" title={error} showIcon />}
          <ProFormText name="username" label="用户名"
            fieldProps={{ autoComplete: 'username' }}
            rules={[{ required: true, whitespace: true, message: '请输入用户名' }]} />
          <ProFormText.Password name="password" label="密码"
            fieldProps={{ autoComplete: 'current-password' }}
            rules={[{ required: true, message: '请输入密码' }]} />
        </LoginForm>
        <Button type="link" href="/um/login">打开旧版登录</Button>
      </Card>
    </main>
  );
}
