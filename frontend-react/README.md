# DBCheck 前端迁移计划

将 Flask/Jinja2 管理界面分批迁移到 React。当前版本继续以 Flask/Jinja2 内嵌工作台为正式入口。React 工作台在独立开发环境联调，通过同源代理复用 Flask 会话与业务接口。页面交互按 Ant Design Pro 的组件模式实现，菜单、字段和操作按 DBCheck 的业务定义组织。

## 技术栈与目录

| 层 | 方案 |
| --- | --- |
| 应用 | React 19、TypeScript（strict）、React Router |
| 组件 | Ant Design 6、`@ant-design/pro-components` 3、`@ant-design/icons` |
| 图表与知识对话 | Ant Design Charts 的 `@ant-design/plots`、Ant Design X 与 X Markdown |
| 构建 | Vite 输出静态资源。脚手架阶段固定 Node 版本和 npm 锁文件，CI 使用 `npm ci` |
| 验证 | TypeScript 类型检查、Vite 生产构建和浏览器联调 |

Ant Design Pro 官方预览用于参考页面布局、筛选表格、表单和详情交互。项目使用 Vite 构建静态 SPA，应用与 Flask 可分别部署，网关把浏览器的 API 请求转发给 Flask。npm 的 ProComponents 3 当前以预发布版本提供，项目锁定与 Ant Design 6 兼容的 `3.1.16-0`。[Ant Design Pro 官方预览](https://preview.pro.ant.design/) · [Ant Design 的 Vite 指南](https://ant.design/docs/react/use-with-vite/) · [ProComponents 文档](https://pro-components.antdigital.dev/en-US/)

前端目录结构如下。

| 路径 | 职责 |
| --- | --- |
| `src/app/` | 路由、`ProLayout`、主题、语言、会话和导航 |
| `src/features/` | 按台账、巡检、监控等业务组织页面、状态和数据适配 |
| `src/api/` | 同源请求、错误处理和后端接口类型 |
| `src/components/` | 多个业务模块复用的组件 |
| `dist/` | 供独立联调站点使用的静态产物 |

导航与页面容器用 `ProLayout` 和 `PageContainer`，列表用 `ProTable`，表单用 `ProForm`、`ModalForm` 或 `StepsForm`，详情用 `ProDescriptions`，卡片用 `ProCard`。按钮、反馈、对话框、空态与状态展示统一用 `antd`，主题通过 `ConfigProvider` 配置。巡检趋势使用 Ant Design Charts，监控图表分批迁移。SQL 编辑器和终端由 Ant Design 组件承载，CodeMirror 和 xterm.js 继续提供编辑与终端协议能力。自研页面和自研模块生成的报告界面遵循仓库最新署名规则。

## 页面迁移顺序

| 批次 | 范围 | 验收重点 |
| --- | --- | --- |
| 1 | 应用壳、只读运维台账 | 用 Ant Design Pro 登录页调用现有登录 API，使用 `GET /api/um/auth/status` 和 `GET /api/operations/inventory?include_credentials=0`。台账只展示资产标识、库型、环境等业务字段，覆盖筛选、分页、加载、空态、失败和重新登录 |
| 2 | 数据源、巡检历史、运维台账写入、集群与服务管理、报告中心 | 对照 `web_templates/index.html`、台账、集群、服务和报告中心模板，逐页复核表单校验、连接测试、角色权限、导入预览和报告下载 |
| 3 | 实时监控、监控大屏、基线与巡检模板、调度、SQL 工作区、终端和系统管理 | 覆盖长任务状态、图表刷新、公开监控白名单、Socket.IO 会话和数据库类型差异。登录、登出和改密完整切换前验证现有会话流程 |
| 4 | 主入口切换与清理 | 核对旧首页内嵌模块、插件入口、旧书签、报表预览及下载。逐页记录可用性对照和回退入口，通过发布验收后切换默认入口 |

现有主模板同时承载数据源、巡检、监控、报告和管理功能。每批需要核对页面路由、请求方法、响应格式、权限、版本能力和空态。仍由后端生成的独立报告继续走现有预览和下载链路，浏览器内的报告管理交互纳入 React。

## 组件替换进度

| 已接入的 React 页面 | 组件与现有业务契约 |
| --- | --- |
| `/app/` | 六项概览统计、实例类型与巡检次数分布、近 30／90／365 天巡检活动和健康评分。实时监控复用实例采样接口，按实例显示吞吐、连接、延迟和宿主资源。定时巡检与知识库卡片沿用各自菜单权限和数据接口 |
| `/app/inspection/trends` | Ant Design Charts 折线图、Ant Design 实例选择、缺测提示与对比表。复用历史实例和趋势 API，保留零值、缺测、阈值及最近两次对比 |
| `/app/intelligence/knowledge` | Ant Design X 的 `Bubble.List`、`Sender` 和 X Markdown。复用 BIC-QA 配置读取及问答 API，沿用库型、外发脱敏、CSRF 和服务端权限 |
| `/app/inspection/scheduler` | 按常用周期创建任务，可选择创建后是否启用自动巡检。任务列表显示下次运行时间与执行阶段，支持手动运行、中止、编辑和删除。内联连接任务可从旧版维护 |
| `/app/intelligence/library` | 查看与筛选知识库文档，检查 Embedding 服务，提交导入、查询异步进度及删除文档 |
| `/app/operations/inventory` | 已接入 Ant Design Pro 的筛选、分页和详情。台账维护继续从旧版入口进入 |

下一批覆盖实时监控与大屏、BIC-QA 的配置、告警和 AWR，以及数据源、巡检配置和报告中心的表单与反馈。每个页面切换前对照原有操作、角色权限和接口结果。组件使用参考 [Ant Design Charts](https://ant-design-charts.antgroup.com/manual/introduction) 和 [Ant Design X](https://ant-design-x.antgroup.com/components/introduce)。

## 本地运行

在仓库根目录按现有方式启动后端。

```sh
python web_ui.py
```

另开终端，进入 `frontend-react/`，使用 `.node-version` 指定的 Node 版本。

```sh
npm ci
npm run dev
```

浏览器打开 `http://127.0.0.1:5173/app/` 进入 React 工作台。通过同一开发地址访问 `/` 或 `/#wizard` 仍进入 Flask 内嵌工作台，可以共用登录会话。深链接如 `/app/operations/inventory` 支持刷新和登录后返回。Vite 将 `/app/` 以外的页面、API、静态资源和 Socket.IO 连接代理到 `http://127.0.0.1:5003`。后端使用其他地址时，在启动 Vite 前设置 `DBCHECK_DEV_BACKEND`。

## 独立联调站点

在前端目录执行 `npm ci` 和 `npm run build`。部署完整的 `dist/`，包括静态资源和第三方许可清单。后端按现有方式启动。静态联调服务器无需 Node.js，前端资源由本地静态服务器提供。

将 [Nginx 前端配置](../docs/nginx/dbcheck-react.conf)加入现有 DBCheck 的 `server` 块。示例从 `/srv/dbcheck-frontend/app/` 提供 React 页面和资源，`/api/` 与旧版页面仍走原有 Flask 代理。对外使用 HTTPS 时，在后端进程设置 `DBCHECK_TRUST_PROXY_PROTO=1`，由可信网关覆盖 `X-Forwarded-Proto`，并让 Flask 只接受来自该网关的连接。转发给 Flask 时用 `proxy_set_header Host $http_host;` 保留浏览器的原始主机名与端口。这样 Flask 的登录来源校验使用浏览器实际访问的协议。

浏览器通过同一个站点访问静态页面和 API，沿用 Flask 会话 Cookie。会话状态接口提供退出登录所需的 CSRF 值。角色与租户数据范围继续由 Flask 校验。当前试点仅查询台账，浏览器请求显式关闭凭据字段，也只把台账展示字段映射到界面。

独立联调验收包括登录、退出、会话过期、台账筛选、深链接刷新和内嵌入口访问。正式便携包、原生安装包与产品 Docker 镜像继续使用内嵌模板及其静态资源。React 源码、依赖和构建产物均排除在这些产品包之外。React 构建仅用于独立联调与前端 CI。
