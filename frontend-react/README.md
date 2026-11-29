# DBCheck 前端迁移计划

将 Flask/Jinja2 管理界面分批迁移到 React。第一批交付独立的登录后工作台和只读运维台账，通过现有 Flask 会话和业务接口运行。页面交互按 Ant Design Pro 的组件模式实现，菜单、字段和操作按 DBCheck 的业务定义组织。

## 技术栈与目录

| 层 | 方案 |
| --- | --- |
| 应用 | React 19、TypeScript（strict）、React Router |
| 组件 | Ant Design 6、`@ant-design/pro-components` 3、`@ant-design/icons` |
| 构建 | Vite 输出静态资源。脚手架阶段固定 Node 版本和 npm 锁文件，CI 使用 `npm ci` |
| 验证 | Vitest 和 React Testing Library 验证组件与接口适配，Playwright 验证 Flask 同源链路 |

Ant Design Pro 官方预览用于参考页面布局、筛选表格、表单和详情交互。项目选 Vite 构建静态 SPA，便于继续由 Flask 同源提供页面和 API，并将前端纳入现有离线包。准确的依赖版本与组合兼容性在脚手架阶段通过安装、类型检查和生产构建确认。[Ant Design Pro 官方预览](https://preview.pro.ant.design/) · [Ant Design 的 Vite 指南](https://ant.design/docs/react/use-with-vite/) · [ProComponents 文档](https://pro-components.antdigital.dev/en-US/)

后续在本目录按下面的结构落地：

| 路径 | 职责 |
| --- | --- |
| `src/app/` | 路由、`ProLayout`、主题、语言、会话和导航 |
| `src/features/` | 按台账、巡检、监控等业务组织页面、状态和数据适配 |
| `src/api/` | 同源请求、错误处理和后端接口类型 |
| `src/components/` | 多个业务模块复用的组件 |
| `e2e/` | 登录、深链接、试点功能和离线包冒烟用例 |
| `dist/` | 生产构建产物，由打包流程纳入发布目录 |

导航与页面容器用 `ProLayout` 和 `PageContainer`，列表用 `ProTable`，表单用 `ProForm`、`ModalForm` 或 `StepsForm`，详情用 `ProDescriptions`，卡片用 `ProCard`。按钮、反馈、对话框、空态与状态展示统一用 `antd`，主题通过 `ConfigProvider` 配置。图表、SQL 编辑器和终端是专用能力，迁移时由 Ant Design 组件承载，并分别验证现有 ECharts、CodeMirror 和 xterm.js 的行为及本地资源加载。自研页面和自研模块生成的报告界面遵循仓库最新署名规则。

## 页面迁移顺序

| 批次 | 范围 | 验收重点 |
| --- | --- | --- |
| 1 | 应用壳、只读运维台账 | 复用 `/um/login`、`GET /api/um/auth/status` 和 `GET /api/operations/inventory?include_credentials=0`。台账只展示资产标识、库型、环境等业务字段，覆盖筛选、分页、加载、空态、失败和重新登录 |
| 2 | 数据源、巡检历史、运维台账写入、集群与服务管理、报告中心 | 对照 `web_templates/index.html`、台账、集群、服务和报告中心模板，逐页复核表单校验、连接测试、角色权限、导入预览和报告下载 |
| 3 | 实时监控、监控大屏、基线与巡检模板、调度、SQL 工作区、终端和系统管理 | 覆盖长任务状态、图表刷新、公开监控白名单、Socket.IO 会话和数据库类型差异。登录、登出和改密完整切换前验证现有会话流程 |
| 4 | 主入口切换与清理 | 核对旧首页内嵌模块、插件入口、旧书签、报表预览及下载。逐页记录可用性对照和回退入口，通过发布验收后切换默认入口 |

现有主模板同时承载数据源、巡检、监控、报告和管理功能。每批需要核对页面路由、请求方法、响应格式、权限、版本能力和空态。仍由后端生成的独立报告继续走现有预览和下载链路，浏览器内的报告管理交互纳入 React。

## 首批接入与验证

1. 新应用建议挂载在 `/app/`，试点地址为 `/app/operations/inventory`。并行试用期间从 Flask 应用入口和现有启动链路访问，旧台账入口为 `/operations/inventory`。Flask 仅对 React 页面路径提供 SPA 回退。缺失的静态文件返回 404，API、报告、下载和 Socket.IO 请求各自交由后端路由处理。
2. 本地开发由 Vite 代理登录、API、旧静态资源与后续需要的 WebSocket 路径。开发时登录和新页面使用同一浏览器来源，验证代理对登录来源校验和 Cookie 的处理。生产由 Flask 同源托管，在 HTML 入口沿用会话和 CSRF 初始化，入口禁用缓存，带内容哈希的静态资源可长期缓存。
3. 接口层优先使用 Flask 会话 Cookie，区分 401、403 和业务错误，显式处理 JSON、二进制下载和长任务。后续写请求携带服务端生成的 `X-CSRF-Token`。前端菜单和按钮按权限展示，服务端继续执行角色和租户校验。试点验证管理员、操作员、只读用户、不同租户及会话过期场景。
4. CI 安装锁定依赖后执行类型检查、测试和生产构建。更新 `build/build_release.py`、`build/portable_bundle.py` 和 `modules/core/package_check.py` 时，将前端产物纳入随包清单与缺件检查。通过预构建的静态文件启动，运行机器无需 Node.js 或 CDN。
5. 发布前在 Windows x64、Linux x64、Linux ARM64 和合并包上断网验证启动、登录、深链接刷新、台账查询以及旧入口回退，并执行仓库约定的 Windows 数据迁移与冻结程序自检。

本次交付建立目录和迁移计划。脚手架、Flask 接入、页面迁移和离线包验证从第一批实施开始。
