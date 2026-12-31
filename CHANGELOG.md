# Changelog

## v1.0.37 (2026-12-31)

**同版本重发，增加 Windows 无 WMI 权限时的主机资源采集。** 已安装首版 v1.0.37 的用户请备份原目录和数据，从本页重新下载 ZIP，核对本次发布的 SHA-256，再在原客户端选择“离线更新”。在线检查可能仍显示“已是最新版”。首版安装包的 SHA-256 以 `8d8fd0705a01` 开头，请勿重复使用旧包。

### 新增功能

- 在资产台账中展开“SSH 跳板与主机采集”，勾选需要的功能后即可在保存前测试。页面分步展示端口、登录、隧道转发及主机资源采集结果。仅采集主机指标时无需启用数据库隧道，目标主机无需联网下载工具。
- AI 巡检助手支持用日常用语查询有权查看的数据库名称和最近监控状态，并可继续追问同一实例。
- 新增九项只读运维辅助功能，覆盖慢 SQL、锁等待、容量预测、故障排查、参数检查、巡检报告对比、备份健康检查、运维报告和变更风险评估。变更分析只提供建议，不执行待评估的 SQL。
- 可在助手中主动查阅支持的数据库官方文档。闭网环境可继续使用本地分析。

### 功能改动

- Windows SSH 账号无法读取 WMI 时，采集器会尝试使用系统内置接口读取 CPU 使用率、物理内存及固定盘容量。无需在目标主机安装工具或调整账号权限。磁盘读写速率和分页文件使用率取决于性能计数器的读取权限，缺失时保留其他指标。
- 在“测试 SSH”中可查看实际采集结果。主机详情按盘符显示可用空间，监控大屏和报告展示固定盘最高使用率。
- Windows OpenSSH 主机采集适配更多版本标识，支持在找不到 Windows PowerShell 时尝试 PowerShell 7。改进中文服务名显示，区分缺失的性能指标与实际零值。
- 监控大屏显示脱敏后的采集失败原因。跳板机端口转发测试仅验证网络通道，数据库账号仍需通过“测试连接”验证。

### BUG 修复

- 修复部分兼容模型返回空正文却显示连接成功、聊天无结果及思考标签出现在回答中的问题。
- 修复 Linux 登录公告干扰资源解析、数据库端口探测失败或退避时跳过 SSH 采集、磁盘速率基线未初始化的问题。

## v1.0.36 (2026-12-28)

本次为同版本安全重发。已安装此前任一版 v1.0.36 的用户请先备份程序目录和数据，再手动下载新版 ZIP，核对 SHA-256 后在客户端选择离线更新。
本次更新独立 React 前端的 domutils 和 KaTeX、macOS 构建依赖 pypdf，并禁止打包应用未使用的 Pillow ImageMath 组件。构建环境使用含 ImageMath 修复的 [Pillow 13.1.0.dev0 官方预发布包](https://github.com/python-pillow/Pillow/actions/runs/52039858116)，按平台校验 SHA-256。独立前端要求 npm 8.3.0 或以上版本以支持依赖覆盖。

### 新增功能

- 25 种数据源支持从单主机 URL 或 JDBC URL 填入标准连接字段。支持编辑时留空沿用原密码，解析后可核对字段再测试连接。
- 数字孪生 3D 大屏支持离线加载、拓扑与矩阵视图切换。实时慢查询支持悬停查看完整摘要和点击复制。
- 增加告警分级、分组策略与重复通知间隔设置，支持巡检报告样式模板。

### 功能改动

- 保留 DBPulse 在线升级流程。检查成功且无需升级时显示“已经是最新版”。
- 完善 SQL Server、Oracle、达梦等数据库的驱动选择与连接诊断。达梦性能指标采集可复用内置 JDBC 驱动。

### BUG 修复

- 修复连续新增时旧弹窗误关新窗口、切换库型后 URL 状态残留，以及 SQL Server 编辑时历史密码解密失败仍尝试登录的问题。
- 修正 MySQL 慢查询计时单位、PostgreSQL 主备追平后延迟误报和 Windows SSH 采集兼容问题。
- 修复 OceanBase 多字节字符串越界、Db2 报告导出和部分历史报告下载问题。

### 其他更新

- Windows x86_64 用户可从 v1.0.35 在线升级，或在离线更新中选择本版 DBPulse-Windows-x86_64.zip。升级前请备份程序目录和数据。更早版本可先升级至 v1.0.35。
- 25 种库型均通过 URL 录入与保存回读。此前实库验证覆盖 18 种，瀚高、金仓、优炫、Vastbase、GBase 8a、HaloDB 和 TDSQL-C 尚未完成实库验证。

## 未发布（2026-12-01）

### BUG 修复

- Windows 在线/离线更新检测到旧版程序目录中的 `_internal/data` 时不再拒绝更新：停服后自动把缺失的账号、数据源、密钥、巡检历史和配置合并到正式 `data/`，当前数据始终优先，同名冲突文件保留在更新备份的 `legacy-data/`。覆盖便携版 `bin/windows-x86_64/_internal/data` 与安装版 `_internal/data`。

## v1.0.24 (2026-12-01)

### 新增功能

- GBase 8a 支持在专项模板中限定一个业务库采集容量。支持的内置容量 SQL 可使用显式配置的业务库范围，报告保留实际查询范围和未采集原因。

### 功能改动

- GBase 8a 常规巡检保留会话、等待、吞吐、参数和集群状态。容量查询复用当前巡检连接，沿用常规超时；单库结果不作为集群总量。
- 监控按数据库端点顺序执行同一端点的任务。重启后先显示已完成的采集，首轮未出结果时缩短补采间隔；同一中心机复用宿主 CPU 采样。
- 在线更新、离线更新与备份导入在确认后台及采集子进程退出后才替换程序或数据，完成后恢复连接。
- 清理不再引用的截图素材，并同步许可证文档。Windows 正式包附带完整的非商业许可证和商业授权说明。

### BUG 修复

- 大屏将连接额度占用识别为等待下一轮采集，保留最近有效快照，避免误报宕机及触发告警。过期轮次中未启动的实时监控任务不再补发连接。
- GBase 8a 阻止表、索引及分片目录无边界查询，去除基础信息、规则补采和大屏中的重复全目录扫描，并修复容量采集额外开启第二个连接的问题。
- 备份恢复不再重新启用历史 GBase 8a 连接退避标记。用 v1.0.11 和 v1.0.22 的导出格式验证账号、加密凭据、任务和报告保留。
- 同步许可证改名后的校验与随包路径，修复跨月时报告测试使用不同日期口径的问题。

## v1.0.17 (2026-11-26)

- GBase 8a 显式明文直连时禁止 PyMySQL 自动协商 TLS，保留可信 CA 和 SSH 连接方式。台账及 Excel 同步保存明文直连选项。
- 监控大屏在会话查询失败后独立探活。监控采集沿用 SQL Server JDBC 模式与加密设置，识别 Oracle SID 连接。首页与大屏采用同一可用性快照，待检测和已停用单独计数。
- 告警保留未完成采样前的状态。新实例达到通知阈值时发送告警，低于通知阈值但仍属警告的实例在恢复通知中显示实际级别。
- 旧备份恢复时校验台账实测和 JDBC 密文，旧实例表迁移后保留 JDBC 模式。v1.0.9 的备份 ZIP 和台账 Excel 已在隔离环境完成回导验证。
- 台账区分连接启用状态和资产生命周期，调整筛选、键盘操作和窄屏表格布局，连接凭据在维护窗口内按需显示。

## v1.0.6 (2026-11-17)

- 修复巡检实测属性被人工台账覆盖后再回写的问题，自动同步使用覆盖前的实测快照，报告继续按登记规则展示。
- 补齐 SQL Server JDBC 核心属性采集与逻辑文件快照识别，支持版本、字符集、容量等字段同步。
- 专项台账跳过采集失败、不适用及仅初始化的空列表，避免将其展示为“查询已执行、未检出记录”。
- 修复 PostgreSQL 17 检查点统计的视图迁移与巡检只读限制冲突，规则补采采用版本适配，死元组比例使用有效统计列。
- MySQL 8.4 核心属性与规则补采使用对应版本的复制语法，慢查询分析兼容 JDBC 字符串及无符号大整数。
- 修复 GBase 8a 无 FROM 标量查询的派生表包装兼容问题，保留表查询的返回行数限制。
- 更新服务报告、GBase 版本探测和 SQL Server 旧版功能门禁的回归脚本。
- 新安装及存量库启动时幂等补齐业务指标阈值，保留已调整的阈值，避免规则因缺少默认阈值而跳过。CI 补齐调度依赖、初始化巡检配置库并执行全部模块测试，Oracle 模板回归通过版本定位模板。
- Docker 实库回归覆盖 Oracle 11g、SQL Server 2017、DM8、GBase 8a 9.5、MySQL 8.4、PostgreSQL 17，验证巡检报告、台账同步、人工字段保护、确认补录及过期请求冲突处理。

## 未发布（2026-11-19）

- CI 门禁 `scripts/verify_service_management.py` 增加 GBase 8a 明文直连回归：默认无 CA 仍拒绝，显式开启后才明文连接且不叠加 TLS 参数。
- 修复 GBase 8a 巡检直连被「需要可信CA」阻断、而 Navicat 可明文直连的问题：新增“允许明文直连”开关（默认仍强制校验 CA），并在数据源新增接口补齐 `tls_ca_file` 持久化；SSH 隧道、聊天巡检与监控采集路径同步透传。
- 修复实例改名后慢查询表格仍显示旧数据源名称、按新名称筛选为空的问题；无数据快照也不再导致接口异常，数据源下拉框对实例名做 HTML 转义。
- 旧版数据备份只声明 `data` 范围时按声明范围恢复并保留当前规则文件；台账主表识别增加数据源列校验，重复主表明确报错，避免误选说明页或静默忽略第二张主表。
- 兼容低版本导入高版本：Windows 状态窗口备份导入接受旧版清单缺少 `version`/`scopes` 的文件（仍逐文件校验 SHA-256），高版本备份明确提示先升级；导入旧 `instances` 表时启动阶段幂等补齐新增列。
- 兼容旧版台账回导：台账导入识别旧工作表标题（资产台账、数据源连接、数据库基本信息等）和旧列名（数据源名称、数据库地址、端口、账号、启用等），忽略旧模板说明页；未知非空工作表仍拒绝，避免静默丢数据。
- 修复实时慢查询页只从慢 SQL 行反推数据源的问题：已接入但当前没有慢查询的实例现在也会出现在「监控数据源」计数和筛选下拉框中，并在表格空状态提示已接入的数据源数量。
- Windows 状态窗口新增“离线更新”：选择完整 Windows 离线包后，校验版本、目标平台、ZIP 路径、PE 架构与文件哈希，停止后台服务，由离线包内的独立更新助手在启动器退出后替换程序文件并重启；失败自动回滚，`data/` 数据目录和自定义规则/规则覆盖不会被覆盖。离线包需包含新版构建生成的 `offline-update.json` 能力标记。
- 修复 Windows 状态窗口右上角序列号与 Web 系统信息页不一致的问题：桌面端不再自行计算设备标识，统一调用 `modules.system_info.license.get_device_serial()`，两处展示、激活码校验和授权记录使用同一序列号；发布构建显式收集 `modules.system_info.license`，避免冻结版启动器回退到本地缓存或空值。
- Windows 状态窗口新增“激活授权”按钮与激活弹窗：打开时自动提取剪贴板中的 `DBP1`/`DBP2` 激活码，也支持手动粘贴或从剪贴板重新粘贴；点击“确定激活”后完成校验、写入本机授权并立即刷新授权卡片。

- 新增独立离线授权控制台 `license-console/license_console.py`：只依赖 Python 标准库，不导入 Flask/主程序模块，也不会被 PyInstaller 发布包收集；支持设备序列号、授权类型/对象、部署单位、授权版本、激活时间和到期天数，生成带自动授权编号的 `DBP2` 激活码。优先使用 tkinter 原生窗体；当前解释器未包含 tkinter 或 Tk 无法启动时，使用**同一解释器**的本地网页控制台（自动打开浏览器），不切换 Python 解释器、不安装 Flask。系统信息页激活框支持粘贴完整授权码并展示授权信息。
- 本地存储加密加固：`jdbc_url` 落盘改为 `jdbc:enc:v1:` 密文，AI/BIC-QA/MCP/Webhook 敏感配置改为 `enc:v1:` 密文；内存中仍为明文，巡检/监控/通知读取路径透明解密。启动时迁移历史明文并收紧 `data/` 0700、密钥/数据库/配置 0600 权限；详见 `docs/local-storage-encryption.md`。

- 新增数据库运维台账，支持增删改查、明文维护连接信息及 Excel 导出，保存时同步数据源。
- 新增多数据源整体巡检与整体报告，工作任务支持按数据源、集群配置定时整体巡检。
- 巡检执行增加只读语句检查、查询时间预算、返回行数限制及同端点互斥，报告保留采集缺项。
- 运维页面统一进入主界面工作区，增加功能搜索、可视化运行计划、表单维护及巡检配置搜索。
- 新增 Windows 状态窗口与系统托盘，支持运行状态、启动、停止、窗口隐藏及恢复。
- 发布构建增加冻结程序检查、默认账号验证和运行数据排除。首次安装使用 admin / admin123。
- 统一保留多平台便携目录、配置迁移与随包 Java 支持，Windows 便携入口接入状态窗口。
- 新增可共享的 PyCharm Windows、macOS 构建配置，并补齐报告合并及本地化依赖。

### 发布验证清单（本次改动）

> 验证前备份当前 `data/`、`custom_rules/`、`rule_overrides/`；以下三项均在包含本次改动的构建上执行。

#### 1. 慢查询：实例改名后的数据源一致性

**准备**

- 至少两个已启用监控的数据源，其中一个已有慢 SQL 记录；记下实例原名 A 和改名后的 B。
- 保留浏览器开发者工具中的 `GET /api/monitor/slow-queries` 响应，确认返回 `sources` 和 `items`。
- 准备一个当前没有慢 SQL 的已接入实例。

**步骤**

1. 将数据源 A 改名为 B 并保存。
2. 进入「实时监控 → 慢查询」并刷新页面。
3. 依次检查「监控数据源」卡片、数据源筛选下拉框和表格「数据源」列。
4. 在下拉框选择 B，确认只显示 B 的慢 SQL；再切回「全部数据源」。
5. 检查无慢 SQL 的实例是否仍出现在 `sources`、卡片计数和下拉框中。
6. 用含 `<`、`>`、`&`、`"` 的实例名重复步骤 2～3。

**通过标准**

- [ ] `sources[].source` 和 `items[].source` 均显示 B，不再出现旧名 A。
- [ ] 选择 B 能筛出 B 的慢 SQL，不会因 label 不一致而筛空。
- [ ] 无慢 SQL 的已接入实例仍计入「监控数据源」，表格空状态提示的已接入数量正确。
- [ ] 空快照或已删除数据源不会导致接口 500，也不会出现无主慢 SQL 行。
- [ ] 特殊字符按普通文本显示，不产生额外 HTML 元素或脚本执行。

#### 2. 旧备份：清单只声明部分 scopes

**准备**

- 用当前版本导出一份完整备份并复制到测试目录，解压。
- 编辑副本的 `manifest.json`：将 `"scopes"` 改为 `["data"]`，`files` 只保留 `data/` 开头的条目；不要修改数据文件内容或哈希。重新打包时确保 ZIP 只包含 `manifest.json` 和清单列出的 `data/` 文件，不额外加入目录项或其他文件；若备份包含 `data/.db_key`，必须一并保留，否则加密台账或密码无法校验。
- 在 `custom_rules/` 和 `rule_overrides/overrides.yaml` 写入可识别测试内容，用于确认导入不会覆盖未声明的规则范围。
- 负向验证另复制清单，分别将 `scopes` 设为 `["custom_rules"]`、`["data", "unknown"]` 和 `["data", "data"]`。

**步骤**

1. 打开 Windows 状态窗口的「数据备份与恢复」，选择上面的 `data` 范围备份。
2. 完成导入后，核对备份中的已知数据源、台账或任务记录。
3. 检查当前 `custom_rules/` 和 `rule_overrides/overrides.yaml` 的测试内容是否仍在。
4. 检查 `backups/before-import-*` 中是否保留了导入前的 `data/` 副本。
5. 分别导入三份负向清单，确认都在写入前被拒绝。

**通过标准**

- [ ] `scopes: ["data"]` 的旧备份可以成功导入，且只恢复 `data/` 范围。
- [ ] 导入后数据与备份一致；当前自定义规则和规则覆盖未被删除或覆盖。
- [ ] 导入前的数据已进入 `backups/before-import-*`，可用于回滚。
- [ ] 缺少 `data` 或包含未知/重复 scope 的清单明确报「备份清单的数据范围不正确」，台账和数据保持不变。

#### 3. 台账：重复主表必须拒绝

**准备**

- 复制一份可正常导入的台账工作簿，保留标准主表 `全品类数据库资产底账清单`。
- 在同一工作簿新增一张非空工作表 `资产台账`，表头至少包含 `配置项编号`、`资产名称`、`数据库类型`、`数据库IP/主机`、`数据库端口`，并写入一条可识别记录。Excel 不允许完全同名的工作表，因此用主表别名制造重复。

**步骤**

1. 通过台账导入入口选择该工作簿并提交。
2. 查看导入结果和台账列表。
3. 对比导入前的台账条数、配置项编号和关键字段。

**通过标准**

- [ ] 导入被拒绝，提示包含「台账包含重复主表」，不会静默使用第一张或第二张主表。
- [ ] 不产生部分导入：导入前的台账记录数量和字段保持不变。
- [ ] 将重复的 `资产台账` 工作表删除后，同一工作簿可以正常导入。

## v26.11.6.0 (2026-11-09)

### 修复：大规模监控的并发与任务连续性问题

- **定时巡检不再强制串行**：执行名额按池拆分（原生驱动池 / JVM 池），容量由 `data/runtime_tuning.json` 或环境变量配置（默认保持 1 / 1，大规模部署按文档调至 2~4），排队上限、看门狗时限同样可配。
- **看门狗不再提前释放名额**：超时先发中止信号，名额保留到巡检线程真正退出；仅当超过 `watchdog_grace` 仍未退出才强制回收并记 ERROR，修复「超时后实际并发超过配置」的隐性缺陷。
- **监控采集改为按实例有界并发**：不再单线程顺序遍历，单个慢库/不可达库不再阻塞整轮；整轮带预算截止，超时实例下一轮重试，并输出「实例数 / 并发 / 耗时」日志，便于容量验收；采集循环改为固定周期（单轮耗时从间隔中扣除），不再出现「跑完再睡满间隔」造成的周期漂移。
- 新增 `modules/core/runtime_tuning.py`（环境变量 > `data/runtime_tuning.json` > 默认值，取值钳制）与 `GET /api/system/runtime-tuning`，启动日志打印生效参数。
- 新增 `deploy/service/`：systemd 单元、launchd 单元、Windows 服务/计划任务安装脚本，页面切换、关闭浏览器、断开会话均不影响后台巡检。
- 文档：`docs/install/SERVICE_zh.md`（服务化运行）、`docs/install/SCALE_zh.md`（50–500 实例配置与验收清单）；新增单测 `modules/core/tests/`（17 例）。

### 新增：专项巡检报告核心属性与补丁读取

- 新增 `modules/inspection/basic_info.py`：在报告封面之后、正文之前输出「数据库基础信息（核心属性）」表，固定 16 项：配置项编号、数据库名称、实例名、字符集、数据库文件大小、归档路径、归档模式、主机型号、设备位置、OS 版本、存储平台、数据库版本及补丁号、存储模式、备份策略、容灾状态、集群属性。
- **补丁读取落地**：Oracle 读 `dba_registry_history`（版本 + 补丁号/ID）+ `v$version` 兜底；SQL Server 读 `ProductUpdateLevel`（CU）；MySQL/TiDB/OceanBase 读版本串；PostgreSQL 族读 `server_version`；DM8 读 `V$VERSION`；DB2 读 `SERVICE_LEVEL`。只有版本、读不到补丁时明确标注「补丁级别未读取到」。
- 自动判定存储模式（ASM/文件系统）、归档路径与模式、备份策略（Oracle RMAN 持久参数）、容灾状态（Data Guard / 主从 / 流复制 / AlwaysOn / DSC）与集群属性（RAC / MGR / 副本数）。
- 宿主机采集补充 `host_model`（DMI `product_name`）与 `os_version`（`PRETTY_NAME`），SSH 模式取自目标库主机。
- 静态登记项（配置项编号、设备位置、存储平台、备份策略等）由 `data/basic_info.json` 台账镜像补齐，按「实例主键 > host:port > host > 实例名」匹配，实例值优先于自动采集；缺失显式标注「未采集 / 未登记」，不臆造。
- 文档：`docs/install/REPORT_CORE_ATTRIBUTES_zh.md`（字段来源矩阵、补丁口径、台账格式、权限要求、已知限制）；单测 `modules/inspection/tests/test_basic_info.py`（13 例，覆盖 Oracle/MySQL/PG/SQL Server/DM8、SQLPatch 兜底、台账覆盖与容错）。

### 新增：日志生命周期管理（长期运行不撑爆磁盘）

- 新增 `modules/core/log_manager.py`：写入侧按大小轮转（`RotatingLogHandler` / `append_line`）、归档 gzip 压缩、按份数/天数保留、全局总预算（默认 2GB，超限降到 80%）、磁盘余量不足时的紧急清理（默认 512MB），并用 `.rotate.lock` 保证多进程轮转安全；跨挂载点自动退化为复制+截断。
- 接管全部落盘日志：`scheduler.log`、监控 `data/pro_data/monitor.log`、`inspection-YYYYMMDD.log`、`ai_guard_audit.jsonl`；清理线程随 Web 启动异步运行（默认 30 分钟一次）。
- 新增 `GET /api/system/log-storage`（各族大小、预算占用、磁盘余量、最近清理结果）；策略可用 `data/log_policy.json` 与 `DBPULSE_LOG_BUDGET_MB` / `DBPULSE_LOG_MIN_FREE_MB` / `DBPULSE_LOG_SWEEP_SECONDS` 调整，取值统一钳制。
- 平台侧同步限容：Docker `json-file` 10MB×3、NSSM `AppRotateBytes=20MB`、`start.sh`/`start.bat` 启动前归档超限控制台日志；新增 `deploy/service/dbpulse.newsyslog.conf` 供 launchd 场景安装。
- 文档：`docs/install/LOG_LIFECYCLE_zh.md`（清单、轮转规则、预算、容量测算、运维与故障处理）；新增单测 `modules/core/tests/test_log_manager.py`（13 例）。

### 变更：登录页移除演示账户

- 登录页（`web_templates/user_management/login.html`）不再展示 `admin` / `viewer` / `operator` 演示账号与口令，同时删除对应 `login.demo_*` 文案与样式（9 个语言包同步移除）。
- 登录卡进一步精简：移除「欢迎回来 / 登录以开始您的数据库巡检之旅」标题与副标题、卡片底部的版本号与 `Apache-2.0` 标识（同步删除 `login.welcome*` 文案、`login-version` 版本拉取脚本与相关样式）；页面底部授权信息（产品名与作者署名）保留不变。
- 启动方式（Linux / Windows / macOS / Docker）与初始账号角色信息统一收敛到新增的 `docs/install/INITIALIZATION_zh.md`；`README`、`README_zh`、`docs/install/INSTALL_zh.md` 改为指向该文档。
- 初始账号：`admin` / `admin123`（管理员）、`viewer` / `viewer123`（只读）、`operator` / `operator123`（运维）；文档同时说明当前版本管理员采用安装期随机初始口令（`DBPULSE_INITIAL_ADMIN_PASSWORD` 或 `data/bootstrap_admin_password`）。

### 新增：对象存储备份（S3 兼容，Amazon S3 / MinIO / OSCA fgws3）

- 新增 `modules/objstore`：把 DBCheck 自身的**引擎与规则、基线、报告、历史、配置密钥、用户权限**打包为单个 `tar.gz`，上传到 S3 兼容对象存储。
- **零新增依赖**：`s3_client.py` 用标准库实现 AWS Signature V4（`hmac`/`hashlib`/`urllib`），支持 Path-Style 与 Virtual-Hosted 两种寻址、`ListObjectsV2` 翻页、>32MB 自动 16MB 分片上传，避免为「上传一个备份包」引入 boto3/botocore 约 30MB 依赖（PyInstaller 分发友好）。
- **主要适配 OSCA 联盟云**（`https://fgws3-ocloud.ihep.ac.cn`）：UI 默认 Endpoint 即该网关，Path-Style 默认开启，Region 默认 `us-east-1`；文档给出与官方 `jcli`（`auth/list/stat/get`）及 `aws s3` 的等价校验命令。
- **备份内容可选**：引擎与规则（`drivers.db` + `rules/overrides.yaml`）、基线（`fleet_baseline.db`）、报告（`data/reports/`）、历史（`history/server_history/inspection/monitor_history`）、配置与密钥、RBAC；清单集中在 `engine.CATEGORIES` 单一维护。
- **可设备份间隔**：`interval_minutes`（5 分钟–30 天，UI 提供 1h/6h/12h/24h/7d 预设），进程内守护线程每 30s tick，「距上次执行满 N 分钟」触发，重启自动补跑；手动与定时不并发（非阻塞锁）。
- **保留份数**：上传成功后仅清理「对象前缀/」下超出份数的 `*.tar.gz`，不触碰桶内其他数据。
- **还原**：默认只补缺失文件，可选覆盖；覆盖前自动留 `.pre_restore_<时间戳>` 副本；逐文件校验 `sha256`；解包做越界防护 + `filter="data"`。
- **备份包口令加密**：可设「压缩包密码」，产物变为 `.tar.gz.enc`——AES-256-GCM **分块流式**加密（1 MiB/块，每块独立 nonce + tag，GB 级报告也不整包进内存），密钥派生优先 scrypt(N=16384,r=8,p=1)、退化 PBKDF2-SHA256(600k)，参数写头部；密码错误/包被篡改在 GCM 校验即失败，不会产出半截数据。密码与 SecretKey 同一套 Fernet 加密落盘、API 只回掩码，留空保存=保持原值、需显式「清除压缩包密码」才关闭；提供 `python -m modules.objstore.crypto {info,encrypt,decrypt}` 脱离 Web 解密。
- **凭据安全**：SecretKey 不出现在任何 API 响应（`••••••••` 掩码 + `secret_key_set`），落盘 Fernet 加密（密钥独立于通知模块，避免轮换互伤）；`cryptography` 缺失时降级并在 UI 显式告警。
- **UI**：数据管理页新增「☁️ 对象存储备份（S3 兼容）」卡片——连接表单、内容勾选（含存在性与体积）、间隔/保留、测试连接、立即备份、云端对象列表（还原/删除）、执行历史。
- **接口**：`/api/objstore/{config,categories,test,backup,objects,restore,delete,history,status}`；`backup` 为**异步触发**（返回 `job_id`，前端轮询 `status.job`），并在触发前做同步配置校验，未配置直接 400 而不是异步失败。
- **错误语义统一**：可预期错误（参数/配置/凭据/口令/网络）回 400 + 可展示原因并以 warning 记录；未预期错误（NameError/AttributeError/TypeError 等编码缺陷）回 500 + `unexpected:true` 并 `logger.exception` 落完整 traceback，杜绝「异常被吞成业务错误、日志无线索」。
- 文档 `docs/object-storage-backup.md`（含 OSCA 接入步骤、AWS/MinIO 差异、boto3 等价写法、错误语义、故障排查）；自测 `modules/objstore/tests/test_objstore.py`（41 例：假 S3 网关端到端往返、口令加密容器、路由缺名回归、错误语义）。
- 打包 spec（macOS/Windows/Linux）同步登记 `modules.objstore`；i18n 中文/英文同步（其余语言回退中文）。

## v26.11.5.1 (2026-11-09)

### 新增：运维服务管理模块（资产 · 计划 · SLA · 审批 · 证据）

- 新增 `modules/service_management`：服务资产与标识、周期采集计划、SLA 判定、make-checker 审批流、不可篡改证据链、隔离采集子进程与报表输出。
- 采集走受控入口：客户数据模式下禁用历史直连巡检入口，改为受控采集 + 审批。
- 独立子进程执行 JDBC 采集，超时与异常一律 fail-closed，凭据不落日志。
- 页面：`web_templates/service_management.html` + 配套样式/脚本；`scripts/verify_service_management.py` 覆盖审批、SLA、证据、加密、越权等场景。

### 新增：客户数据安全边界（共用鉴权 · CSRF · 身份一致性）

- 新增 `modules/core/web_security.py` 作为统一边界：会话/JWT/API Key 三种身份、浏览器 CSRF、历史报告租户隔离、公开分享关闭。
- **身份不一致不再静默降级**：当 `Authorization: Bearer` 指向与签名 Cookie 会话不同的账户（另一个标签页登录了别人、或 localStorage 残留旧 token），以 Cookie 会话为准并回 `X-Auth-Identity-Adjusted`，前端清理残留 token。此前该场景会让整站 API 401、弹窗空白。
- 前端角色不再只信 session 快照：首页按 `user_id` 实时解析角色，界面权限与后端判定强制一致。

### 移除：强制默认口令轮换

- 删除 `/security/rotate-password` 页面、`/api/auth/skip-password-rotation` 跳过接口、`needs_rotation` 闸门（页面 302 / 接口 428）与「本机激活码」校验。
- 该机制拦住的只有自己人，没有实际安全收益；口令是否更改交由用户中心自助处理。安装期随机初始口令（16 位下限）保留。

### 修复：PostgreSQL 实例趋势图整块空白

- 现象：历史趋势分析选实例后「关键指标趋势图」一片空白。
- 根因（三处叠加）：① 指标提取的 PG 分支只认 `postgres`/`postgresql`，而实例表与历史表记录的是 **`pg`**，整段提取被静默跳过；② 连接数按 `used_connections` 取，采集器实际给的是 `total_connections`（7 个连接被记成 0）；③ 前端读 `metrics.risk_count`，后端只把风险数放在顶层 `risk_counts`。
- 修复：新增 `driver_registry.db_family()` 作为**唯一库族口径**（pg / highgo / hgdb / opengauss / kingbase / ivorysql / vastbase / greenplum / uxdb / halodb → `postgresql`；mysql / mariadb / tdsqlc_mysql → `mysql`），指标提取、skill 自包含副本均改为按库族分派，避免同类问题在其它国产库上重复出现。

### 改进：趋势数据「缺什么就说缺什么」

- 未采集一律写 `NULL` 而非 `0`——0 会被当成「真的 0%」，是误导。
- `get_trend` 不再把 NULL 折成 0，过滤条件改为「是否真的采到」；补齐 `risk_count` 指标。
- 绘图支持单点、零方差（Y 轴留白 + 数值标注）与缺测断线；缺测指标在页面逐项说明依赖（主机侧需 SSH 采集 / 连接类需统计视图权限）与补齐方式，不再用一块空白卡片糊过去。

### 改进：品牌与界面

- 统一 DBPulse 商标（横版 / 方形 / 浅色版）与 9 语言文案。
- **标签页图标重绘**：原图标是「圆角砖 + 大 D + 数据库圆柱 + 心跳线 + 盾牌」的精细插画，16×16 下糊成一团。改为小尺寸专用标记（品牌蓝圆角砖 + 白色心跳线），`favicon.ico` 含 16/32/48/64/128 五档，新增 256 PNG 与 180 apple-touch-icon；8 个页面统一 icon 声明。
- 监控大屏顶栏改用横版 logo 并对齐顶栏高度，背景加入克制的光晕/网格/流光动效（遵守 `prefers-reduced-motion`）。

### 其它

- i18n 9 语言同步；新增 `docs/database-compatibility.md`、`modules/db_types/compatibility.py`、GBase 8A 入口。
- 构建 spec、依赖清单与校验脚本同步更新；`.gitignore` 收敛运行期产物（`*-shm` / `*-wal` / `*.bak-*` / `history.db` / 私有素材）。

### 修复：模板章节号与报告不一致（OceanBase 独有）

- 现象（用户反馈）：OceanBase 巡检报告里「日志盘容量」显示为**第 18 章**，而模板管理页是**第 22 章**，怀疑巡检没按模板执行。
- 根因：报告渲染会把**空章节剔除后连续重排章节号**（`inspection_engine` 的 `if not queries: continue` + 重排 1..N，注释原话「报告中章节序号必须连续」）。OceanBase 模板继承自 MySQL 骨架，当年只删了查询、留下 4 个章节壳，其查询数均为 0：
  - 第 4 章 性能分析（OB 无对应状态变量）
  - 第 7 章 复制状态检查（OB 分布式无主从）
  - 第 13 章 索引使用情况（OB 不支持 performance_schema）
  - 第 14 章 主从复制延迟（OB 无主从）
  - 于是模板 22 章 → 报告 18 章。**其余 22 种库型的模板均无空章节，编号天然一致**，故只有 OB 暴露此问题。
- 修复（`init_db.py`）：内置 OB 模板**删除这 4 个空壳章节并重排为 1..17**，日志盘容量固定为**第 18 章**，模板与报告逐章对齐。
- 存量库迁移（`dal.py::ensure_oceanbase_no_empty_chapters`，启动时自动执行）：
  - 只删「**查询数为 0 且标题命中 `OCEANBASE_PRUNABLE_CHAPTER_TITLES` 白名单**」的章节，**用户自建的空章节一律不动**。
  - 章节号重排用**两阶段更新**（先全部挪到临时号段再写回），避开 `UNIQUE(template_id, chapter_number)` 约束冲突。
  - 覆盖该库型下所有 OB 模板（含用户复制的副本），幂等，失败仅告警不影响启动。
  - 调用顺序排在日志盘章节补齐（`ensure_oceanbase_log_disk_chapter`）之前，保证新章落到第 18 章。

### 修复：模板页查询显示占位 SQL

- 现象（用户反馈）：模板管理页里日志盘三个查询全是 `SELECT 'N/A' AS note FROM DUAL WHERE 1=0`（实测数据本身是真实采集的，只是模板页 SQL 与执行的 SQL 不一致）。
- 根因：v26.11.5.0 初版为集中处理 OB 版本差异，把真实 SQL 只放在采集钩子里，模板章节里播种的是占位符。
- 修复：模板章节改存**真实 SQL**（模板页所见即实际执行）；采集钩子改为**条件注入**——仅当该 key 缺失（老库未迁移）或仍是旧占位 SQL 时注入，**用户在 UI 改过的 SQL 以用户为准、不再覆盖**。
- 存量库迁移：`ensure_oceanbase_log_disk_chapter` 增加占位迁移，把仍是占位的行**逐 key 原位更新**为真实 SQL，用户改过的不动，且不重复插入章节。

### 验证

- `scripts/verify_oceanbase_log_disk.py` 扩至 **87 项断言**，全通过：模板无空章节、章节号连续 1..N、日志盘=末章（18）、老库 22→18 迁移、二次调用幂等、**用户自建空章节被保留**、章节存真实 SQL、钩子兜底注入、占位迁移幂等且不覆盖用户修改。
- 三步验证：`compileall` EXIT=0；`import modules.web.app` OK；`discover_plugins()` = 12；OB 规则 16 条（含 `ob_log_disk` 4 条）。
- 本机 `data/inspection.db` 实况：18 章、编号连续、0 空章节、末章为日志盘容量。

## v26.11.5.0 (2026-11-05)

### 新增：OceanBase 日志盘（Clog）容量巡检（含 sys 租户写入拒绝预警）
- 来源：用户实测故障 —— 租户 `sys` 的日志盘用量超过 95% 后 OceanBase **直接拒绝写入**，事务无法提交、业务报错回滚，属「服务已不可用」级故障，问能否巡检出来。
- 排查结论：**此前完全巡检不出来**。全仓库无 `log_disk` / `LOG_DISK` / `clog` 任何代码；`oceanbase.yaml` 原有 12 条规则（连接数×2 / 长查询 / 慢日志 / binlog / sql_mode / buffer pool / Primary Zone / Locality / Unit 不均衡 / 合并参数 / 副本数）无一条涉及日志盘；`main_oceanbase.py::_customize_queries` 里 `ob_unit_info`（`DBA_OB_UNITS`）与 `ob_server_stat`（`GV$OB_SERVERS`）被降级为空查询占位 —— 理由是「仅 sys 可见，业务租户查会报 Table doesn't exist」，于是连 unit 的 `LOG_DISK_SIZE` / `LOG_DISK_IN_USE` 都没采过，规则层无从判断。
- 采集层（`main_oceanbase.py` 新增 G 段，3 个 context 键）：
  - `ob_log_disk`：`GV$OB_UNITS` 逐租户逐节点取 `LOG_DISK_IN_USE` / `LOG_DISK_SIZE` 与计算列 `USED_PCT`，**按 USED_PCT 倒序**，`WHERE LOG_DISK_SIZE > 0` 提前滤掉分母为 0 的行（否则 `USED_PCT` 为 NULL 会让整条判定失效）。
  - `ob_log_disk_limit`：`SHOW PARAMETERS LIKE 'log_disk_utilization_limit_threshold'`（写入拒绝阈值，默认 95）。
  - `ob_log_disk_recycle`：`SHOW PARAMETERS LIKE 'log_disk_utilization_threshold'`（日志回收水位，默认 80）。
  - **视图选 `GV$OB_UNITS` 而非 `DBA_OB_UNITS`**：前者自 V4.0.0 提供，当前租户可查自身、sys 租户可查全集群；后者仅 sys 可见（正是原先那条降级注释的坑）。故用普通业务租户连接即可采到本租户日志盘，不必强制 sys 账号。
- 规则层（`oceanbase.yaml` 新增 4 条，OB 规则 12 → 16）：

  | 规则 | 判据 | 级别 | 含义 |
  |---|---|---|---|
  | `ob_log_disk_limit_reached` | `USED_PCT ≥ 实例实际 limit 阈值` | high | 该租户**写入已被拒绝**，事务无法提交 |
  | `ob_log_disk_above_recycle` | `recycle ≤ USED_PCT < limit` | medium | 超过回收水位、clog 回收跟不上，继续增长即拒绝写入 |
  | `ob_log_disk_limit_relaxed` | limit 阈值被上调至 > 95 | medium | 写入刹车被人为放松，实际压力可能已很高 |
  | `ob_log_disk_unavailable` | 未采到 `GV$OB_UNITS` 数据 | info | 明确告知「**不是没问题**」，避免巡检静默通过造成错觉 |

- 三个必须守住的口径（写进规则注释，防后人改错）：
  - **阈值读实例真实参数、不硬编码 95** —— 官方应急手段就是临时上调 `log_disk_utilization_limit_threshold`，运维改过之后仍按 95 判定会误报、也会掩盖真的复发；
  - **分母是 `LOG_DISK_SIZE`**（clog 预分配 + 循环复用），与 `df` 的物理磁盘使用率不是一回事，用物理盘做分母会既误报又漏报；
  - **clog 是 per-node 的，任一副本超限即报，绝不取平均**（取平均会漏掉真正危险的那份）。
- 报告层新增第 22 章「日志盘容量（Clog）」（3 个 query_key）。章节内 SQL 为占位、真实 SQL 由采集钩子注入：章节渲染按 `query_key` 建表头（没有 key 就没有表格），而 OB 版本差异（3.x 无 `GV$OB_UNITS`）集中在采集层处理，两处各写一份必然走样。
- **存量库补齐**（最容易漏的一环）：`init_default_templates` 对已存在的默认模板整体跳过，新增章节**永远进不了老库**。新增 `dal.ensure_oceanbase_log_disk_chapter()` 幂等挂在 `_ensure_tables` 里：模板内已有任一目标 query_key 即视为已补齐（用户可能手工建过同名查询），章节号优先用 22、被占用则顺延到「当前最大章节号 + 1」，**绝不覆盖、绝不删除用户已有章节**，异常只告警不阻断启动。
- 验证：`scripts/verify_oceanbase_log_disk.py` **60 项断言全通过**，覆盖六个场景 —— 96.5%@95 报写入拒绝（消息含真实数值与租户号、无占位符残留）；85%@95 只报回收水位；**96%@98 不误报写入拒绝、改报「阈值被放宽」**；单副本 97% 其余 10% 仍报（证明不取平均）；参数查询为空时回退默认 95 仍能判定；空数据 → info 提示且不误报；另含第 22 章定义完整性与存量库幂等补齐（首次返回 3、再次返回 0、章节号正确）。

### 修复：规则引擎 `_SafeContext` 迭代导致巡检进程死循环
- 现象：`rule_engine._SafeContext` 只实现 `__getitem__`，Python 会退化为旧式迭代协议 —— 不断请求 `__getitem__(0)`、`__getitem__(1)`……直到抛 `IndexError` 才停；而该类的 `__getitem__` 越界时**返回 `None` 而不是抛 `IndexError`**，于是迭代永不终止。YAML 规则里只要写一句 `[p for p in context.xxx]` 就能把巡检进程挂死。
- 修复：显式实现 `__iter__` —— dict 迭代 key、list 迭代元素、其余返回空迭代器（与 `_wrap` 只包装 dict/list 的约定一致）。

### 已知缺陷（本次未修，已规避）
- `rule_engine._safe_eval` 把解析后的 params 放进 `eval` 的 **locals**，而生成式表达式（genexp / 列表推导）在 CPython 中是独立作用域、只能看到 **globals**：`any(... for u in units)` 会抛 `NameError`，被吞成 `(False, err)` —— **规则永不触发且无任何报错**。
- 波及全仓 **71 条**带推导式的内置规则（dm / mariadb / hgdb / kingbase / haloDB / mongodb 的磁盘用量规则，以及 OceanBase 原有的 `ob_unit_imbalance` / `ob_merge_trigger` / `ob_replica_low` —— 难怪这三条从来报不出来）。
- 本次**没有**顺手修：改一行（params 并入 globals）会一次性复活 71 条规则，且其中 `ob_unit_imbalance` 的判据本身有问题（多 Zone 就触发，必误报），误报风险需单独评估。因此本次 4 条新规则刻意只用「标量 + SQL 已倒序的第 0 行」判定，YAML 里已写明原因与复发风险。

### 其它
- 版本号统一升至 `v26.11.5.0`（28 处引用点，含 `modules/config/version.py` 与 `version.json`、skill 脚本、4 个 CI workflow、`deploy/Dockerfile` 与 compose、`build/`、`scripts/`、`assets/web/static/js/login.js`、登录页）。
- 使用边界：**业务租户只能看到本租户的日志盘**，要覆盖 sys 租户（其日志盘满会卡住全局元数据写入）需改用 sys 账号连接 —— 该提示已写入 `ob_log_disk_unavailable` 规则文案；OceanBase 3.x 无 `GV$OB_UNITS`，采集降级为 info 提示而非静默通过。

## v26.11.4.0 (2026-11-03)

### 修复（P0）：未配置 SSH 时，宿主资源指标「静默用中心机数据冒充目标机」
- 现象：数据源未开启 SSH 时，宿主资源（CPU / 内存 / Swap / Load1 / 磁盘 IO）展示的是**DBCheck 所在机器**的数据，没有任何提示；同机部署时正确，异地部署时会把中心机的资源水位当成远端数据库服务器的。
- 根因：`modules/pro/metrics_collector.py::_collect_host()` 的「未配置 SSH」分支**无条件**返回 `_collect_host_local()`，完全不判断数据库实例是否真在本机。已有的 `_is_self_host()` 只用在「配了 SSH 且远端采集失败」的回退分支，未覆盖此路径。同类历史问题：MariaDB 健康报告「C 盘警告误取自本地主机」。
- 修复：
  - 判断入参改用**数据库主机地址 `inst['host']`**（不是 `ssh_host`）——宿主采集与连库隧道共用同一套 SSH 凭据，但判定同机与否必须看数据库本身在哪台机器。
  - `_is_self_host()` 升级为本机身份集合判定：hostname / FQDN / hostname 解析 IP / **psutil 枚举的全部网卡 IP** / UDP 出口 IP，模块级 TTL 300s 缓存。多网卡机器上用户常填本机另一网卡的 IP，仅靠 hostname 解析会漏判成远程。另补齐 IPv6 方括号剥离、`127.0.0.0/8` 整段环回；空地址视为本机（本地文件库场景，如 SQLite）。
  - 判定结果：本机 → 本机采集并标注来源 `local`；非本机 → 返回 `unavailable` 并带明原因「未配置 SSH：实例主机 X 非本机，无法采集其宿主资源」，前端可悬浮查看，不再静默给错数。
  - `_collect_host_local()` 内部统一标注 `source='local'`（已有的 unavailable 不被覆盖），使「配了 SSH 但远端失败且 ssh_host 指向本机」的既有回退分支也自动带正确来源，口径一致。
  - 配套：`monitor_sentinel.py` 补 `src == 'local'` 分支（否则 AI 巡检上下文丢失来源说明）；`i18n/zh.py` / `en.py` 新增 `monitor.host_src_local`。
- 验证：20 项断言全通过 —— localhost / 127.0.0.53 / ::1 / [::1] / 空 / None → 本机；8.8.8.8、TEST-NET-1 地址、陌生主机名 → 非本机；**本机第二网卡 IP → 本机**（多网卡覆盖生效）；同机 → 来源 `local` 且带真实 `host_cpu`；异地 → `unavailable` + `host_error` 含原因与实例地址且**不含任何 host_ 指标**；SSH 指向非本机且失败时不回退本机；`host_error` 经 `save_snapshot` → `get_latest` 往返可回传前端。
- 已知边界（不改）：Docker 部署时 DBCheck 在容器内，实例 host 填 `127.0.0.1` 会被判为本机从而采容器指标，而真实数据库可能在宿主机——无法自动判定，靠来源徽标与文案提示用户自行判断。

### 新增：监控大屏接入「宿主资源」面板（小倍数折线）
- 背景：宿主采集能力早已具备（SSH 内联 psutil / eBPF，或 `/proc` 零依赖兜底，目标机零部署），但**监控大屏（`/monitor-screen`）此前完全没有宿主指标**——首页监控卡片有，大屏没有。
- 架构决策：大屏**不自行发起 SSH 采集**，改为复用常驻 `MetricsCollector` 的存储结果（`metrics_snapshot.payload` 中的 `host_*` 键）。理由：采集器在 Web 启动时即常驻、每 30s 一轮、覆盖全部实例，大屏只读即可——零额外 SSH 开销（不叠加连接压垮 sshd、不拖慢大屏 15s 采样轮），且与首页监控卡片、AI 巡检口径完全一致（同一套 P0 同机判定与来源标注）。
- 实现：
  - `modules/monitor/screen_metrics.py`：新增 `_read_host_metrics()`（当前值）与 `_read_host_series(iid, limit=60)`（历史序列）；`_commit_snap()` 注入 `snap['host_res']`；`_build_nodes()` 显式投影 `host_res`（该函数是白名单投影，漏加则前端拿不到）。
  - `modules/web/app.py`：新增 `GET /api/dashboard/host-series`（`limit` 默认 60、钳制 1–240，`ids` 逗号分隔可选）。**按需拉取，不参与 15s 常规轮询**，避免每轮解析大量历史 payload。
  - `web_templates/monitor_screen.html`：宿主面板采用小倍数（small multiples）——每个实例一行 = 当前值行（CPU% / 内存% / Swap% / Load1 / 来源徽标）+ 下方 46px 迷你折线，覆盖最近 30 分钟（60 点）。
- 折线图三处关键设计：
  - **双 Y 轴**：CPU% / 内存% / Swap% 是 0–100 百分比（左轴固定 0–100），Load1 是绝对值（右轴 `scale: true` 独立自适应）——量纲不同，单轴会把 Load1 压成贴底直线。
  - **DOM 按实例 ID 复用**：只更新文本/配色、不重建节点，否则每轮重建会导致每行 echarts 实例泄漏；已消失的实例行 `dispose` 后移除。
  - **`connectNulls: false`**：采样缺失保留 `null`，不伪造 0、不连成假线；`mergeHostPoint()` 以 25s 为同周期阈值去重（采集 30s / 轮询 15s，防重复点）。
- 历史序列的一个真实缺陷已修正：`get_recent(iid, n)` 原按 n 行**先裁剪再过滤**无效点，近期采集失败时有效点不足 n，30 分钟窗口会悄然缩水（SSH 中断 20 分钟 → 窗口只剩 10 分钟）。改为**多取一倍（上限 480 行）→ 过滤四项皆空点 → 取最近 n 个有效点**。
- 验证：后端时序 20 项、端点 23 项（含 limit 钳制 999→240 / `abc`→60 / 0→1、ids 空片段过滤、采集器未运行时 `ok=true` 且 series 为空）、前端 32 项（函数源码由脚本从 HTML 实时抽取、非手工复制）全通过；回归 P0 同机判定 20 项、大屏链路 16 项全通过；`py_compile` 6 文件、`node --check` 大屏全部 JS 通过；文案键 15 个「注册数 = 引用数」，中英零缺失。

### 优化：大屏右栏移除「实例健康分布」饼图，宿主面板加高
- 移除原因：顶部状态筛选芯片（全部 / 严重 / 警告 / 正常）已实时带各状态实例数，饼图属重复展示。
- 高度重算：右栏由 6 个面板变 5 个。原为 `5×1 + 2.2 = 7.2` 份，现取 `4×1 + 3.2` —— **总份数保持 7.2**，故其余 4 个常规图表（复制延迟 / 锁等待 / 慢查询 / 表空间）高度不变，腾出的空间全部给宿主面板（1080p 下约 275px → 约 400px，小倍数行由 3–4 行增至约 5 行，其余滚动）。
- 清理范围：模板结构、`panelHasData` 判定、加载层 id 数组、图表初始化数组、`refresh()` 内的统计与 `setOption` 整段，共 5 处，无残留引用。

### 其它
- 版本号统一升至 `v26.11.4.0`（25 处引用点，覆盖 `modules/config/version.py` 与 `version.json`、skill 脚本、4 个 CI workflow、`deploy/Dockerfile` 与 compose、`build/`、`scripts/`、`assets/web/static/js/login.js`、登录页）。
- 说明：历史回放模式下宿主面板显示「暂无宿主数据」属预期——历史库不存宿主指标；刚启动采样点 < 2 时显示「趋势序列积累中…（每 30 秒一个采样点）」，约 1–2 分钟后出线。

## v26.11.3.0 (2026-11-03)
- **修复：通知邮件中的报告链接为 localhost，其它电脑无法打开**
  - 根因：`modules/web/app.py::_remember_base_url`（before_request）**无条件**把每次浏览器请求的 `host_url` 记进 `app.config['REMEMBERED_BASE_URL']`，不过滤回环地址；且为「最近一次请求覆盖」，服务器本机一次 `http://localhost:5003` 访问即冲掉先前 LAN IP。后台定时巡检无请求上下文，`modules/web/scheduler.py::_report_base_url()` 优先级 2 直接取该值拼出 `http://localhost:5003/share/xxx`；优先级 3 的「自动探测 LAN IP」永远走不到。收件人在其它电脑打开时，localhost 指向的是收件人自己的机器。
  - 修复：
    - `modules/notify/__init__.py`：新增 `is_loopback_url()` 与 `resolve_report_base_url()` 统一决策函数（Web 路由与调度器共用一套判定）；自动探测排除回环地址，并沿用被拒回环地址中的真实端口（服务跑自定义端口时不再错写 5003）；`save_notifier_config` 支持 `report_base_url` 字段。
    - `modules/web/app.py`：`_remember_base_url` 源头过滤 localhost / 127.x / ::1；通知配置 API 透传 `report_base_url` 并返回 `report_base_url_effective`。
    - `modules/web/scheduler.py`：`_report_base_url()` 收敛为统一函数的薄封装。
    - `web_templates/index.html`：通知设置页新增「报告访问基址」卡片（输入框、保存、当前生效值展示、localhost 前置拦截）；`i18n/zh.py` / `en.py` 补 9 个键。
  - 链接基址优先级：**显式配置（Web UI 或环境变量 `REPORT_BASE_URL`）> 浏览器访问地址（回环一律丢弃）> 自动探测 LAN IP**。此前 `report_base_url` 无任何 Web UI 入口，只能手改 `dbc_config.json` 或设环境变量。
  - 验证：`is_loopback_url` 11 用例、基址优先级 6 用例、配置增量语义 3 用例全通过；Flask test_client 端到端 6 步（localhost 不被记住 → 生效 LAN IP、LAN IP 被记住、POST 保存、显式优先、邮件配置保存不清空基址、空串清空）全通过；`py_compile` / `node --check` 通过。全程 monkeypatch 拦掉落盘，未写真实 `dbc_config.json`。
  - 注意：Docker / 反向代理场景**必须显式配置**基址（自动探测会拿到容器内 172.17.x.x）；已发出的旧邮件中的 localhost 链接不会改变，仅新通知生效。
- 版本号统一升至 `v26.11.3.0`（19 处引用点）。

## v26.10.29.0 (2026-10-29)
- **修复：Docker 容器重启后 admin 密码被重置、自建账户被清空（Issue #68）**
  - 根因：`deploy/docker-entrypoint.sh` 每次容器 start 都执行 `python -m modules.user_management.seed`，而 `init_seed_data()` 开头的 `DELETE FROM um_user` 等 8 张表是**破坏性**的——每次重启都会清空用户表、用硬编码 `admin123` 覆盖 admin 密码、删除用户自建账户。与此前 #66/#67 不同，`um_rbac.db` 本就落在持久化卷 `/app/data/user_db/` 内（文件没丢），纯属 seed 逻辑把数据"自己抹掉"，不是卷未挂载。
  - 修复（`modules/user_management/seed.py`）：`init_seed_data()` 改为**幂等**——移除破坏性 `DELETE`，全部 `INSERT` 改为 `INSERT OR IGNORE`，依赖各表 UNIQUE 约束（`um_user.username` / `um_role.role_code` / `um_permission.perm_code` / `um_menu.menu_code` / `um_user_role(user_id,role_id)` / `um_role_menu_perm(role_id,menu_id)`）；菜单播种改用裸 `INSERT OR IGNORE`，避开 `menu_model.create` 的裸 INSERT 在二次运行时触发 UNIQUE 冲突。
  - 同步：`deploy/docker-entrypoint.sh` 注释固化幂等约定（警示勿加 reset/DELETE，避免复现 #68）；`deploy/docker-compose.yml` 修正误导性注释（`um_rbac.db` 在 `user_db` 而非 `pro_data`）。
  - 验证：独立脚本模拟「首次播种 → 改 admin 密码 + 建自建账户 + 删演示账户 → 再播种 ×2」，确认 admin 密码保留、自建账户保留、`role_menu_perm`/菜单/角色计数三次运行零增长、无重复授权。仅演示账户 `viewer` 删除后会被重新补种（旧版既有设计，admin/自定义账户不受影响）。
  - 说明：本次只改幂等性，**未改动默认口令**；首次安装仍会以 `admin / admin123` 创建默认管理员，建议部署后立即修改。

## v26.10.28.0 (2026-10-28)
- **修复：Docker 重建后用户自定义配置（通知/SMTP、AI、插件市场等）丢失（Issue #67）**
  - 根因：`dbc_config.json`（含通知邮件、AI、BIC-QA、插件市场等用户配置与 `.db_key` 引用）历史上位于 `PROJECT_ROOT`（程序根/镜像根）。Docker 下 `PROJECT_ROOT=/app` 不在挂载卷 `/app/data` 内 → 容器重建即丢，表现为"重启后通知邮件没了"。与打包版 #66 同类（frozen 下 `PROJECT_ROOT=_internal` 升级被覆盖）。
  - 修复（`modules/core/paths.py`）：新增 `DBC_CONFIG_PATH = DATA_DIR/"dbc_config.json"`（Docker 下落在卷内 `/app/data`，dev 下 `D:/DBCheck/data`）与 `DBC_CONFIG_PATH_LEGACY`，并在 `ensure_migrated()` 增加一次性迁移（旧存在且新不存在时移动，幂等）；统一替换 notify / i18n / web/app.py / inspection / intelligence / mcp_server / pluginkit / doc_kb / rag / oracle 等约 15 处读写点改用 `paths.DBC_CONFIG_PATH`。
  - **同类延伸：`mcp_server_config.json` 持久化（非敏感出厂默认）**：该文件是 git 跟踪的**非敏感出厂默认**（随仓库分发、不含密钥），与 `dbc_config.json`（运行期生成含密钥）策略不同——不做物理移动（会破坏 dev 仓库跟踪、使新克隆丢失出厂默认），改为读取时优先 `DATA_DIR` 用户自定义副本（持久化、卷内），缺失则回落仓库根出厂默认。
  - 验证：三步验证（compileall=0 / `import web_ui` OK / `discover_plugins` 计数=12，此前笔记记录的 11 已过时）通过；paths 模拟迁移幂等。

## v26.10.27.0 (2026-10-27)
- **修复：定时巡检「改配置不生效 / 禁用了还在跑」（Issue #65）**
  - 根因：APScheduler 3.x 的 job 主键参数是 `id=`，项目里写成了 `job_id=`。该参数被并入 `**trigger_args` 静默丢弃（trigger 已是对象时 `_create_trigger` 直接返回，trigger_args 根本不参与构造），于是**每个定时任务的真实 id 是一个随机 UUID**，连锁后果：
    - `get_job(业务 id)` 永远返回 None → `remove_job` 从不执行 → 旧任务残留、**改配置不生效、禁用后仍按旧时间触发、删除也删不掉调度器里的任务**；
    - `replace_existing=True` 因 id 每次都不同而退化成「新增」→ 调度器里同时存在多份同一任务（每天 9:00 与每周一 9:00 同时跑）；
    - `list_jobs` 的 `running` 状态永远为 False → 界面上所有定时任务都显示「已暂停」。
  - 修复（`modules/web/scheduler.py`）：`add_job` 改用 `id=job_id`，并加防御断言（注册后 `get_job(job_id)` 查不到即判定失败并记 error，不再静默失效）；新增 `_prune_orphan_jobs()` 清理历史遗留的随机 id 孤儿 job（不重启服务就升级时，旧 job 仍在内存里按老时间跑），执行时机在配置持久化之后（否则刚注册尚未落盘的任务会被误判为孤儿误删）。
  - 连带修复：v26.10.22.2 引入的「禁用=从调度器摘除」「中止即禁用」此前同样因 `remove_job` 失效而**从未真正生效**，本次一并恢复。
- **修复：定时巡检无「巡检人员」输入框，报告巡检人员恒为 Jack（Issue #65）**
  - 前端任务表单新增「巡检人员姓名」输入框（复用手动巡检已有的 i18n 键 `webui.inspector_name_label` / `placeholder_inspector` / `inspector_name_hint`，不新增键，繁体版缺失的 3 个键已补齐）；新建时预填当前登录用户，编辑时回填原值，提交时取表单值——移除 `saveJob` 两处分支里硬编码的 `inspector_name: 'Jack'`。
  - 后端默认值由硬编码 'Jack' 改为取当前登录会话用户（`display_name` / `username`），无登录态时回落 'DBCheck'。
- **新增：定时任务配置热加载（Issue #65）**
  - 背景：调度器内存里的 job（trigger + args）是注册时的快照，用户手工编辑 `data/scheduler_jobs.json` 后并不生效；而任务列表每次都实时读文件，界面显示的是新配置——出现「界面显示已改、实际仍按老时间跑」的不一致。
  - 三条生效路径：① 后台守护线程每 30 秒比对配置文件 mtime，变化即整体重载；② 任务触发前自检 mtime，保证「下次触发」使用文件里的最新配置（连接信息、巡检人员、通知开关）；③ 显式重载接口 `POST /api/scheduler/reload` 与界面「⟳ 重载配置」按钮。
  - 重载对齐三件事：文件内任务按最新配置重新注册、文件中 `enabled: false` 的从调度器摘除、文件中已删除的从调度器摘除；整体幂等。
- **验证**：新增 `scripts/verify_issue65_scheduler_job_id.py`（24 项断言）、`scripts/verify_issue65_hot_reload.py`（22 项断言）、`scripts/verify_issue65_api_e2e.py`（14 项断言，走真实 API 的进程内 test_client），全部 PASS。
- **修复：打包版升级后用户数据整体丢失（表现为「重启后密码被重置为初始密码」，Issue #66）**
  - 根因链：PyInstaller one-folder 把 `web_templates` / `db` / `modules` 收进 `<exe>/_internal/`，而 `paths._project_root()` 在 frozen 下选中的正是 `_internal`（它含有 web_templates 或 db 目录），于是 `DATA_DIR` 落在**分发包内部** `<exe>/_internal/data`。用户下载新版 zip 解压到同一目录时 `_internal` 被整体覆盖 → `um_rbac.db`（用户与密码）、`instances.db`（数据源）、`.db_key`（加密密钥）、`inspection.db`（巡检历史）、`scheduler_jobs.json`（定时任务）、`reports/` 全部归零；启动时 `init_default_user` 重建 admin → 表现为「重启后密码重置为初始密码」，实则是**每次升级都丢一遍全部本地数据**。
  - 修复（`modules/core/paths.py`）：拆分**资源根与数据根**——`PROJECT_ROOT` 继续指向 `_internal`（只读资源），新增 `DATA_ROOT`，打包版取 **exe 同级**（与分发包分离，升级不再覆盖），开发版仍为项目根；`DATA_DIR` 及其全部派生路径（用户库 / 数据源 / 密钥 / 巡检历史 / 报告 / 日志 / 定时任务 / 知识库）随之落到 exe 同级。
  - 一次性迁移：新增 `ensure_data_dir_migrated()`，打包版首次启动时把 `_internal/data` 整体搬到 `exe 同级/data`（目标非空则跳过，绝不覆盖用户新数据；幂等），在启动最早期随 `ensure_migrated()` 一并执行。新版分发包不含 `data/`（仅空目录 `data/pro_data`），故解压覆盖不会删除旧数据，迁移后数据存活。
  - 验证：新增 `scripts/verify_issue66_frozen_data_dir.py`，在子进程中模拟 frozen 环境（`sys.frozen` + `sys.executable` 指向临时目录）断言路径选择、一次性迁移、幂等不覆盖新数据、开发版行为不变、关键路径全部落在 `DATA_DIR` 之下，20 项全部 PASS。
  - 说明：Docker 版不受影响（容器内非 frozen，`/app/data`）；容器需挂载 volume 方可跨重建保留数据。

## v26.10.22.2 (2026-10-22)
- **新增：定时巡检「中止当前正在执行的那次」+ 启停交互重做（Issue #64）**
  - 背景：此前只能「禁用任务」（阻止下次触发），已经开跑的那次巡检无法中止——线程无法强杀，JVM 子进程只会等到 25 分钟硬超时才被终止，表现为「停不下来」且期间持续占用数据库连接与串行执行名额。
  - 中止机制（`modules/web/scheduler.py`）：新增 `InspectionCancelled` 异常与 `_RunHandle`（取消信号 `cancel_event` / 子进程句柄 `proc` / 阶段 `stage` / 开始时间），并维护运行中巡检登记表 `_running_jobs`。
    - **排队阶段可中断**：等待串行执行名额由一次性 `acquire(timeout=1800)` 改为 0.5 秒分段获取，收到取消信号立即退出且不占用名额。
    - **JVM 类秒级终止**：子进程创建后即登记 `handle.proc`，取消时由取消方直接 `_kill_tree` 终止整个进程树（含 JVM 孙进程）；执行线程通过管道关闭感知中止并抛 `InspectionCancelled`，与真实失败区分（不触发失败告警）。
    - **原生驱动类协作式中止**：在「准备采集 / 数据库采集前 / 插件采集 / 发送通知前」四个阶段边界检查取消信号；Python 线程无法强杀，正在执行的数据库查询会跑完，但该次巡检不再继续后续阶段。
    - `list_jobs` 新增 `executing` / `executing_started_at` / `executing_stage`；`SchedulerManager.shutdown()` 关闭前先取消所有运行中巡检。
  - 启停交互重做（Web UI 定时巡检任务卡片）：
    - 原「启用」复选框改为**「⏸ 禁用 / ▶ 启用」切换按钮**；禁用即持久化 `enabled=false` 并从调度器摘除，**到点不再自动启动**，按钮文案随之切换。
    - 卡片新增**状态徽标**：执行中（橙）/ 已启用（青）/ 已禁用（灰）。
    - **「⏹ 中止」= 结束当前执行 + 同时把该任务置为禁用**（中止后按钮变为「启用」，到点也不再自动启动）。
    - 执行中隐藏「▶ 立即执行」；后端 `_job_func` 增加防重复触发——任务已在执行时，本次触发（到点或手动）直接跳过，不会并发跑第二份。
  - 接口：新增 `POST /api/scheduler/jobs/<job_id>/cancel`。
- **修复：退出时定时巡检的 JVM 子进程残留成孤儿（Issue #64）**
  - 根因：退出走 `os._exit(0)` 强杀，只清理 `modules.web.app` 自己登记的活跃子进程；定时巡检在 `modules/web/scheduler.py` 里 spawn 的 JVM 子进程不在清理范围内，Ctrl+C 后残留占用内存与端口。
  - 修复：新增公共子进程登记表 `modules/core/proc_registry.py`（`register_proc` / `unregister_proc` / `kill_all` / `kill_process_tree`），`app.py` 与 `scheduler.py` 共用；退出钩子 `_request_shutdown` 改为「停采集器与调度器 → 杀全部登记子进程 → 强退」。
  - 退出前显式停止实时监控 / 大屏采样器 / 宿主指标采集器与调度器——这些线程本就是 daemon=True 会在退出时结束，显式停止是为了让「关闭前取消运行中巡检」真正生效。
  - 红线：退出清理只操作**已存在**的实例，绝不走懒加载 getter（调度器的懒加载会 new 实例并 start APScheduler + 恢复持久化任务，等于退出时反而把调度器启动起来）。
- **验证**：新增 `scripts/verify_issue64_scheduler_cancel.py`（30 项断言）与 `scripts/verify_issue64_shutdown_cleanup.py`（18 项断言），全部 PASS。

## v26.10.22.1 (2026-10-22)
- **新增：定时巡检「中止当前正在执行的那次」能力（Issue #64）**
  - 背景：此前只能「禁用任务」（阻止下次触发），已经开跑的那次巡检无法中止——线程无法强杀，JVM 子进程只会等到 25 分钟硬超时才被终止，表现为「停不下来」且期间持续占用数据库连接与串行执行名额。
  - 机制（`modules/web/scheduler.py`）：新增 `InspectionCancelled` 异常与 `_RunHandle`（取消信号 `cancel_event` / 子进程句柄 `proc` / 阶段 `stage` / 开始时间），并维护运行中巡检登记表 `_running_jobs`（`_register_run` / `_unregister_run` / `get_run_handle` / `running_snapshot`）。
    - **排队阶段可中断**：等待串行执行名额由一次性 `acquire(timeout=1800)` 改为 0.5 秒分段获取，收到取消信号立即退出且不占用名额。
    - **JVM 类秒级终止**：子进程创建后即登记 `handle.proc`，取消时由取消方直接 `_kill_tree` 终止整个进程树（含 JVM 孙进程）；执行线程通过管道关闭感知中止并抛 `InspectionCancelled`，与真实失败区分（不触发失败告警）。
    - **原生驱动类协作式中止**：在「准备采集 / 数据库采集前 / 插件采集 / 发送通知前」四个阶段边界检查取消信号；Python 线程无法强杀，正在执行的数据库查询会跑完，但该次巡检不再继续后续阶段。
    - `list_jobs` 新增 `executing` / `executing_started_at` / `executing_stage` 字段；`SchedulerManager.shutdown()` 关闭前先取消所有运行中巡检，顺带消除「服务被杀 → JVM 子进程残留成孤儿」的隐患。
  - 接口与界面：新增 `POST /api/scheduler/jobs/<job_id>/cancel`；Web UI 定时巡检任务卡片在执行时显示「⏳ 执行中」徽标与「⏹ 中止」按钮（带确认弹窗，说明两类数据库的不同中止方式），并以 5 秒轮询刷新执行状态（页面不在前台不轮询）。
  - 验证：新增 `scripts/verify_issue64_scheduler_cancel.py`，6 组 18 项断言全部 PASS（登记与注销、取消信号、子进程终止判定、阶段检查点、`cancel_job` 返回值、排队可中断且不占名额、`list_jobs` 执行中状态、路由注册）。

## v26.10.22.0 (2026-10-22)
- **修复：Oracle 监控大屏 QPS 偶发冲高（Issue #63）**
  - 取值口径（未变，仅补充说明）：Oracle 取 `v$sysstat` 的 `execute count`（**实例级**累计计数，含递归 SQL 与 `DBMS_SCHEDULER` 定时任务），相邻两次采样做差除以时间差，采样间隔 15 秒；大屏顶部 QPS 为**所有已纳管实例求和**。同一库若同时配置「原生 oracledb」与「JDBC」两条数据源，同一计数器会被采两遍，KPI 翻倍。
  - 根因与防护缺口：① RAC / 负载均衡下 `v$sysstat` 是实例级视图，两次采样落到不同实例时做差可得到任意大值，而快照里已采到的 `instance_number` / `db_unique_name` 从未参与一致性校验；② 速率计算只做 `max(差值÷时间差, 0)`，只挡负数不封顶，异常大值原样上屏；③ 实例重启导致计数器归零时被兜底显示 0，形成「突然掉零」假谷。
  - 修复（`modules/monitor/screen_metrics.py`）：新增三层防噪 —— **采样身份一致性**（`instance_number` + `db_unique_name` 变化则该样本作废，标记 `instance_changed`）、**时间差有效性**（实际间隔 < 采样间隔 30% 判为调度抖动丢弃，标记 `dt_too_small`）、**尖峰封顶**（超物理阈值记为采样异常、原值留档于 `qps_raw`，不进入 KPI 汇总与迷你趋势，标记 `spike`）；计数器回退标记 `counter_reset` 不再兜底显示假 0。
- **修复：Oracle 慢查询「平均耗时 = 最大耗时 = 总耗时」恒成立（Issue #63）**
  - 根因：`v$sql.elapsed_time` 是该 SQL 至今的**累计总耗时**（微秒），既不是平均值也不是单次最大值；实时监控慢查询 SQL 把同一字段同时填进三列，任何执行次数下三列都恒等（只执行 1 次时「碰巧」看起来正常）。同一项目的巡检链路口径本就是正确的，属实时监控这条漏改。
  - 修复（`modules/monitor/queries.py`）：`avg_time_s` = `elapsed_time / NULLIF(executions, 0)`；`max_time_s` = `v$sql.max_elapsed_time`（单次最慢）；`total_time_s` 保持累计值。附带修三处：补 `executions > 0`（不再混入从未执行的 SQL）、`module != 'DBMS_SCHEDULER'` 改 `NVL(module,'x')`（原写法在 module 为 NULL 时静默丢行）、补 `child_number = 0`（只取父游程，避免同一 SQL 重复出现）。
  - 兼容性：11gR1 的 `v$sql` 无 `max_elapsed_time` 列（ORA-00904），新增降级 SQL 以 avg 充当 max；`modules/monitor/engine.py` 把 ORA-00904 / invalid identifier 纳入 fallback 触发条件（此前该类错误不触发降级，直接导致慢查询页签整体失败）。
  - 验证：新增 `scripts/verify_issue63_oracle_metrics.py`，27 项断言全部 PASS（口径拆分 / 两字典不互相覆盖 / 速率语义 / 三层防噪 / 首轮无 prev）。
- **文档：README 统计数据口径实测修正**
  - 里程碑表与头部标语原为历史宣传数：Docker 拉取 28,000+ → **29,000+**（Docker Hub API 实测 29,933）、Stars 171+ → **170+**（实测 175）、Forks 58+ → **60+**（实测 60）。
  - 数据库类型「30+」→「**20+**」：`DB_TYPE_CATALOG` 31 个 key 是驱动目录注册数（含未落地巡检的 openGauss / Greenplum / StarRocks / Doris / Hive / ES / TDengine / Oscar / Sybase / SQLite），实际支持 22 种且已按「_jdbc 与不带后缀同库」去重（Oracle 原生 + JDBC 合并、Redis + 集群合并）。
  - 巡检规则「330+」→「**800+**」：实测 `data/inspection.db` 预设巡检查询 836 条（23 个库型模板全为 is_preset），330+ 系 v26.9.8 时期沿用的旧宣传数。
  - 官网（dbcheck.top / raccoonx.cn）同步：巡检规则数更新为 836+。

## v26.10.11.0 (2026-10-10)
- **新增：大屏 Redis/MongoDB 明细自适应（用户反馈：NoSQL 无表空间概念）**
  - Redis 原生采集新增 `CLIENT LIST` 逐客户端明细（conn_rows）与 `SLOWLOG GET` 慢日志明细（耗时微秒→毫秒），`native_collect.py` 三处返回补键；MongoDB 及兜底空状态显示中性文案（连接数汇总 N / 慢查询需开启 profiler），不再误报「不支持连接采集」。
  - 前端 `monitor_screen.html` 新增 `isNoSQL()` 类型判定：抽屉「表空间」tab、节点卡片第 4 行、矩阵卡、主 TopN 面板标题在列表含 NoSQL 实例时自动改称「容量」，SQL 库仍叫表空间不变。
- **修复：大屏「连接数据采集中」误显示「不支持连接采集」（用户反馈：Oracle 重启后窗口期误报）**
  - 根因：引擎本轮尚未覆盖到该实例时（刚重启/新接入/首轮采集竞态）`status=pending`，前端 conn 分支把「未采到」与「真无连接模板」用同一兜底文案混淆。修复：`renderTab` 先判 `detail.info.status`，pending → 新文案「连接数据采集中，请稍候或刷新重试」（`dt_conn_pending` × 9 语言），仅 `status==='unsupported'` 才显示「不支持」；slow/tbs tab 同步加 pending 分支。
- **修复：i18n 非中文语言大面积中文回退（7 语言历史欠账）**
  - 根因：ja/ko/es/fr/de/ru 均为 `XX = dict(ZI)`（拷贝全部中文）+ 局部覆盖块，未覆盖的 key 实际显示中文；zh_tw 另缺 168 键。实测 ja/ko/es/fr/de/ru 各 280–330 键、zh_tw 578 键、en 102 键为中文回退。
  - 修复：以 en 真实英文值回填 7 语言所有中文回退 key（zh_tw 471、ja 222、ko/es/fr/de/ru 各 171），统一在文件末尾追加 `update` 块不改既有内容；en 自身也缺的 ~100 键保留（无法凭空生成）。近期新增的「容量/连接/慢查询」8 键单独终校，确保目标语言翻译压过回填。
- **修复：侧边栏菜单分组与菜单项硬编码中文（用户截图反馈）**
  - 根因：`.nav-section` 7 个分组中 6 个（智能巡检/巡检报告/AI 与知识/变更安全/监控运维/数据源与配置）及 6 个菜单项（系统字典表/SQL审核/安全自治/智能基线/拓扑巡检/信创合规）的 `<span>` 纯硬编码中文、无 `data-i18n` 属性。
  - 修复：`index.html` 12 处补 `data-i18n`（新键 `webui.nav_group_*` / `webui.nav_*`，信创合规复用已有 `menu.xinchuang`）；i18n 11 新键 × 9 语言（zh/en 直编 + 7 语言末尾追加块）；`/api/i18n` 全量导出自动下发无需注册。

## v26.10.10.2 (2026-10-10)
- **修复：监控大屏表空间剩余率误告警（Issue #61，Oracle/DM）**
  - 根因：大屏 `screen_metrics.py` 的 `ORACLE_TBS_SQL`/`DM_TBS_SQL` 用「当前已分配字节」当分母、忽略 datafile 的 `AUTOEXTEND` 上限 `MAXBYTES` → 表空间还能扩展时剩余率被低估、误触发告警；列名取值又按精确小写 `r.get('name')`，而 oracledb/dmPython 返回**大写**列名（`NAME`/`TOTAL_MB`）→ 全取空（前端显示 name 空、0/0）。
  - 修复：两 SQL 增加 `max_mb = SUM(CASE WHEN autoextensible='YES' THEN GREATEST(maxbytes,bytes) ELSE bytes END)`（最大可用容量）；新增 `_tbs_free_pct(total,max,free)` 优先按「最大可用容量」算剩余率（`MAXBYTES=0` 未知上限时安全退化回旧口径）；8 处表空间块（`r.get(...)`）全部换 `_find_key`（大小写无关），对 PG/MySQL 小写驱动行为不变。DB2 本就用最大容量口径无需改。
  - 验证：`_tbs_free_pct` 5 用例（autoextend 大余量 100/1000/10→91.0%、无 autoextend 不变、MAXBYTES=0 回落、真满 1.0%、零 total 返回 None）全过；模拟 Oracle 大写行取列 name/剩余率正确。
- **修复：Oracle/Oracle_jdbc 大屏「连接会话」明细为空（用户反馈）**
  - 原 `ORACLE_CONNECTION_SQL` 除 `v$session` 外 `LEFT JOIN v$sql` 取 sql_text + 两条关联子查询；监控账号通常无 `V_$SQL` 的 SELECT 权限 → `ORA-00942` 整条查询失败 → `conn_rows` 空 → 大屏显示「可能不支持连接采集」。收敛为**纯 `v$session`** 查询（与已验证可用的 `lock_health` 同源），保留 username/state/duration_h/current_sql(降级 sql_id)/schemaname/machine/program；下游 `_collect_conn` 不依赖被删列。
- **修复：多类型大屏「连接会话 / 慢查询」一律「不支持连接采集」（用户批量反馈）**
  - 根因：`CONNECTION_TEMPLATES`/`SLOW_QUERY_TEMPLATES` 仅覆盖少数类型，所有 PG 线协议国产/衍生库（kingbase/highgo/opengauss/greenplum/halodb/vastbase）与 MySQL 线协议库（starrocks/doris）漏注册 → `_collect_conn` 恒返「不支持的类型」→ 前端误导文案；`_create_connection` 的 PG 分支也未含 highgo/halodb/opengauss/greenplum（hgdb 归一 highgo 后原 'hgdb' 分支成死代码），原生连接也建不起来。
  - 修复：`CONNECTION_TEMPLATES`/`SLOW_QUERY_FALLBACK_TEMPLATES` 补 10 键（8 PG 系→`PG_*_SQL`、2 MySQL 系→`MYSQL_*_SQL`），`MAX_CONN_QUERY_SQL`/`MAX_CONNECTION_DEFAULTS` 同步；`engine.py` 原生分派补 starrocks/doris（mysql 分支）、highgo/halodb/opengauss/greenplum（PG 分支）、default_db 补 highgo/opengauss/greenplum。YashanDB 用自有驱动非 PG 视图，刻意不纳入（避免必失败查询）。
- **修复：连接采集可见性 + 空状态 UX 误导**
  - `jdbc_collect_cli.py` 返回的列名强制 `.lower()`，与 `engine.py` 原生路径一致，消除 JDBC 类型明细列名大写隐患。
  - 大屏连接会话 tab 区分三态：① 类型真不支持（如 redis）→「可能不支持连接采集」；② 采集失败 → 透传**真实错误红字**（如 `ORA-00942`/JDBC 连接失败），不再一律误导为「不支持」；③ 已连接但无其它活跃会话（如仅监控自身连接，OB/PG processlist 排除自身后 0 行）→ 中性文案「已连接成功，当前无其它活跃会话」。改动：`screen_metrics.py`（记 `conn_err`/`conn_no_sessions`）、`app.py`（透传）、`monitor_screen.html`（分支渲染）、`i18n` zh/en 新增 `screen_dt_conn_empty`。
- **修复：Vastbase 默认库映射（用户纠正血缘）**
  - `engine.py` `_create_connection` 的 `default_db` 对 vastbase 原映射 `'vastbase'`，但 Vastbase（海量 G100）基于 openGauss 内核（openGauss 源自 PG 9.2 分支），两者均保留 PG 兼容层、默认库为 `postgres`；统一改为 `'postgres'`（与同分支 opengauss/greenplum 一致），消除用户未填 database 且实例无 vastbase 库时连失败隐患。

## v26.10.10.1 (2026-10-10)
- **新增：Vastbase G100 实时监控深采接入**——`metrics_collector` 三处补登记 vastbase（psycopg2 直连分支 / `_collect_postgres` 深采 / 计数器集），首页实时监控对海量实例由「端口可用性 + 连通性诊断」降级图自动切换为「吞吐（QPS/TPS）+ 连接数」深采图表，前端零改动（深采键自动识别）。实测：`pg_stat_database` 全通，`rate_xact_commit` 等差值速率与 `numbackends` 连接数正常产出；复制延迟因 9.2 内核无 `replay_lag` 列容错降级（与金仓等同内核一致）。

## v26.10.10.0 (2026-10-09)
- **新增：Vastbase G100（海量数据库）全链路接入**
  - `vastbase_jdbc` 插件七件套（available+enabled 双份）：复用 openGauss JDBC 驱动（`org.opengauss.Driver`，内核同源协议兼容），8 章 20 查询模板（pg_catalog/pg_stat_* 实测适配：`pg_authid` permission denied → `pg_roles`、Vastbase 特有 GUC `password_encryption_type`、无 `pg_hba_file_rules`/`pg_stat_archiver` 视图已剔除）、8 条基线（`password_encryption_type == '0'` 判 md5 弱加密 HIGH）、官方 logo（vastdata.com.cn SVG 矢量渲染 128×128）。
  - 驱动登记四处：`drivers/vastbase/6.0.5/opengauss-jdbc-6.0.5.jar` + `drivers_seed.json` + `driver_registry.py`（DB_TYPE_CATALOG `xinchuang: True` 国产 + JDBC_PLUGIN_TO_CATALOG）+ `jdbc_connector.py` profile；`templates/vastbase_wordtemplates_v1.0.docx` 官方 Word 报告模板。
  - 前端接线：index.html 8 处（_JDBC_CATALOG/首页 logo 墙/dbLogos/模板编辑下拉/STATIC_DB_ICONS/PH_MAP/DB_GROUP_MAP/关于页芯片）+ monitor_screen 大屏图标 + i18n zh/en 各 2 处；规则引擎 `pro/rules/builtin/vastbase.yaml` 15 条（连接/内存/性能/备份/锁/维护/安全/系统资源，实测命中容器弱配置）。
  - JVM 稳定性收口（与 HGDB/UXDB 同根因系列）：测试连接新增 `_ct_vastbase` 走 `run_jdbc_test_subprocess` 子进程隔离（vastbase 无 `_jdbc` 后缀，`_plugin_conn_fallback` 守卫拦不住）；`JVM_INSPECTION_DB_TYPES`（app.py + jdbc_inspection_cli.py，覆盖正式巡检/聊天巡检/定时巡检）与智能诊断 `INTEL_JVM_DB_TYPES`（inspection_runner.py + intel_inspection_cli.py）补 vastbase，根除「开始巡检卡死」（进程内 startJVM 钉死 gevent hub）。
  - 慢查询分析：新增 `VastbaseSlowQueryAnalyzer`（openGauss 内核容器实测适配：无 `pg_stat_statements`、`dbe_perf.*` permission denied、`pg_stat_activity` 无 `wait_event`/`wait_event_type` 列 → `waiting`/`enqueue` 映射保持报告渲染同构）；索引健康注册 vastbase → `analyze_pg_indexes`（容器实测 `pg_stat_user_indexes` 等全通）；e2e 全链路验证（连接→20 查询→AI 诊断→报告生成，0 错误）。
  - 官网兼容性芯片墙新增 Vastbase G100 芯片 + 数据库类型口径 22→23。
- **修复：UXDB 慢查询分析静默跳过**
  - `slow_query.py` 新增 `UxdbSlowQueryAnalyzer` 并注册 `uxdb`：UXDB 为 ux_catalog 改名系内核（插件实测 `ux_catalog.ux_stat_activity`/`ux_locks`，Oracle 风格 `sys.v$instance`，驱动 `com.uxsino.uxdb.Driver`），长查询快照 `ux_stat_activity` 主路 + 标准 `pg_stat_activity` 兜底，全链路单条容错；待有活跃实例后实测校准。
- **增强：skill 慢查询副本工厂表 5→9 类型**
  - `modules/skill/dbcheck/scripts/slow_query_analyzer.py` 补 `mariadb`/`hgdb`/`sqlserver_jdbc` 别名映射，移植 `VastbaseSlowQueryAnalyzer`/`UxdbSlowQueryAnalyzer`（docstring 同步）。
- **里程碑：Docker 镜像下载量突破 300,000**

## v26.10.9.1 (2026-10-08)
- **新增：HaloDB（羲和数据库）全链路接入**
  - 连接/巡检/监控/智能分析/基线/规则引擎全打通：复刻 PG 系（kingbase/ivorysql）套路，JDBC 复用 postgresql-42.7.13.jar（`jdbc:postgresql://`），psycopg2 直连回退；openHalo initdb 默认管理库为 `halo0root`，业务库默认 `halo`，库名自动修正（''/'postgres'→'halo'）。
  - 覆盖清单（13 处）：新建 `modules/entrypoints/main_halodb.py`（HaloDBInspector，db_type='halodb'）；`init_db.py` 新增 `HALODB_DEFAULT_CHAPTERS` 20 章（含 `database_compat_mode` 兼容模式检查）并注册默认模板；`web/app.py` task_configs 加 `halodb`（smart_analyze 复用 `smart_analyze_pg`）+ 库名修正 + 报告文件名识别；`engine.py`/`findings.py`/`lock_health.py` 类型归一；`run.py`/`web/api.py` CLI 与外部 REST API 补齐；`dal.py` 内置基线种子 11 条 + `config_baseline.py` 默认清单 8 条（重启幂等自动补齐）；新建 `modules/pro/rules/builtin/halodb.yaml` 规则 12 条；`driver_registry.py` 注册 halodb（xinchuang: True，国产）；`i18n` zh/en 新增 `webui.halodb_*`；前端模板编辑器下拉加 HaloDB。
  - 真连验证：openHalo 容器（127.0.0.1:15432）测试连接 + 全量巡检 PASS（20 章采集、docx 报告生成、智能分析输出 PG 系建议）；三步验证 compileall → import web_ui → discover_plugins()==11。
- **修复：Oracle 11g 巡检 opatch_history ORA-00942 + 版本模板选择（用户反馈）**
  - 根因三层：① `registry$history` 仅 SYS/SYSDBA 可查（未授权 DBA 角色），非 SYSDBA 连接必报 ORA-00942，属 Oracle 字典权限特性，与模板选择无关；② 完整巡检路径（`main_oracle_full`）自动取默认模板从不传版本号 → 11g 永远错拿 12c+ 默认模板（内含 5 处 `FETCH FIRST`，11g 必挂 ORA-00933）；③ `Oracle 11g 巡检模板` 播种 `is_default=0`，而 `get_default_template` 版本匹配要求 `is_default=1` → 11g 版本匹配形同虚设。
  - 修复：`engine.py` 错误分类器新增 ORA-00942 识别（含 JDBC 中文报错「表或视图不存在」，原先漏分类落「查询失败」），提示明确指向 SYSDBA 权限；`main_oracle_full` 自动选模板传入 `db_version_major`，11g 及以下自动命中 `Oracle 11g 巡检模板`；`init_db.py` 11g 模板 `is_default` 0→1（与 12c+ 模板各占一个默认位，`update_template` 本按 11g/非11g 分组互斥），播种存在性检查按版本分组（原 `LIMIT 1` 无 `ORDER BY` 命中不确定），存量库默认标记缺失按名称兜底补齐（不重建、不撞 UNIQUE 约束）。
  - 验证：分类器 4 用例（ORA-00942 中/英/权限/其他）全对；播种三场景（全新库 11g→11g 模板、19c→默认模板；存量 is_default=0 自动补齐；幂等重跑不重复播种）全过。
  - 用户侧消除 opatch_history 警告（二选一）：数据源勾选 SYSDBA 连接；或 SYS 执行 `GRANT SELECT ON sys.registry$history TO <巡检账号>;`

## v26.10.9.0 (2026-10-08)
- **修复：SQL Server（含 sqlserver_jdbc 型）吞吐 QPS/TPS 全链路缺失（用户反馈，sa 账号仍无 QPS）**
  - 根因三层：① 深采 `_connect`/`_collect_deep`/`COUNTER_KEYS` 均不认 `sqlserver_jdbc`（插件型实例整条深采链路断，详情页只剩 TCP 探测数据）；② `_collect_sqlserver` 原 SQL 带 `object_name LIKE '%SQL Statistics%'` 过滤，而 `Transactions/sec` 属 'Transactions' 对象 → TPS 计数器漏采，且吞吐计数未入速率白名单、无 `rate_*` 序列；③ `sys.dm_os_performance_counters` 的 counter_name **随服务器语言本地化**（中文实例返回「批请求/秒」「事务数/秒」），英文 IN 清单查 0 行 → 监控大屏 QPS 恒空（连接数正常、sa 权限正常，唯独 stat 空）。
  - 修复：`_connect`+`_collect_deep` 元组加 `sqlserver_jdbc`（pyodbc 直连，与监控大屏同口径，绝不走 JVM）；`COUNTER_KEYS` 补 `sqlserver_jdbc` 键并纳入 `mssql_batch_requests`/`mssql_transactions`；`_collect_sqlserver` 去 object_name 过滤、计数器名英/中双语匹配（`N'批请求/秒'`/`N'事务数/秒'`）、TPS 按多库求和（Transactions/sec 每库一行）；监控大屏 `screen_metrics.py` 新增 `SQLSERVER_COUNTER_MAP`（英/中名 → 统一指标键），stat SQL 的 IN 清单由 map 派生永续同步，大屏 TPS 同改多库累加（原只取最后一行、数值偏低）。
  - 验证：mock 5 项全过（大屏中文名解析 / COUNTER_KEYS 三键齐备 / 深采中文名解析 / `_collect_deep('sqlserver_jdbc')` 路由 / `rate_mssql_batch_requests`+`rate_mssql_transactions` 序列生成）；三步验证 compileall → import web_ui → discover_plugins()==11（含 sqlserver_jdbc）。
- **修复：监控大屏「全库 QPS 趋势·按实例」实例不全 + 线条同色（用户反馈）**
  - 根因：① `.slice(0, 8)` 只取最新 QPS 最高的 Top8，QPS 为 0/低的实例被裁掉；② 线色取 `statusColor(n.status)` 按实例状态着色，健康实例全为同一绿色。
  - 修复：去掉 Top8 截断，展示全部有趋势数据的实例（展示序按最新 QPS 降序，图例 type:scroll 可翻页）；新增 16 色 `TREND_PALETTE` 每实例一色，按实例名序稳定分配（刷新/重排后同实例颜色不跳变）。

## v26.10.8.3 (2026-10-08)
- **改进：监控大屏 OceanBase 表空间「需 ANALYZE TABLE」常驻弱提示（用户反馈）**
  - 背景：OceanBase MySQL 租户的 `information_schema.tables.data_length/index_length` 在对该库执行 `ANALYZE TABLE` 之前为 NULL/0（现有 `COALESCE` 只兜底成 0、**不保证数值准确**），用户反馈表空间显示数值不准确。MySQL/MariaDB/TiDB 由存储引擎自发维护、Oracle/DM 走 `dba_data_files`、PostgreSQL 走 `pg_database_size()`，均无需 ANALYZE——唯有 OB 有此问题。
  - 修复：后端 `screen_metrics.assemble_overview` 新增 `tbs_analyze_hint` 标志（`any(normalize_db_type(db_type)=='oceanbase' for n in nodes)`，与现有 OB 查询路径同一归一化口径）；前端监控大屏表空间面板（`#tbs-list`）上方常驻一条淡蓝弱提示「OceanBase 表空间统计取自 information_schema，需对业务库执行 ANALYZE TABLE 后才准确，未执行时可能为 0 或估算值」，按 `tbs_analyze_hint` 显隐，不依赖表空间有无数据都显示。新增 zh/en 双语文案 + `.tbs-hint` 样式。

## v26.10.8.2 (2026-10-08)
- **修复：Oracle（含自定义端口）监控大屏误报宕机（用户反馈）**
  - 根因：监控的 `oracle_jdbc` 采集走 JDBC 子进程通道（`MonitorEngine._jdbc_run_batch` → `jdbc_collect_cli.py` → `open_jdbc_connection`），该链路的 payload **只传 `database` 占位、漏传 `service_name`/`sid`/`use_sid`/`sysdba`**；`build_jdbc_url` 对 `oracle_jdbc` 的回落逻辑 `_svc = service_name or 'ORCLCDB' or _db` 在 `service_name` 缺失时落到硬编码默认 `ORCLCDB`，丢弃真实服务名 → `ORA-12514` 监听不认识该服务 → 连接失败 → 大屏判宕机。而**测试连接**走 `oracle_jdbc` 插件的 `test_connection`（显式传 `service_name`），故测试过、监控挂。该回归自 JDBC 子进程监控方案引入（`a0a5fef`，2026-09-15）起就存在。用户反馈的「自定义端口」实为**误判**——端口在 payload 中本就正确传入（`int(payload.get('port') or 0)`）。
  - 修复：`_jdbc_run_batch` payload 补全 `service_name`/`sid`/`use_sid`/`sysdba`（`sysdba=true` 时透传 `internal_logon=sysdba`，避免 sys 用户 ORA-28009）；`jdbc_collect_cli.py` 透传上述字段；`build_jdbc_url` oracle_jdbc 回落改为 `service_name or _db or default`，防御性避免真实服务名被 `ORCLCDB` 覆盖。
- **修复：根治监控日志混入巡检日志（issue #59 收尾）**
  - 根因：巡检任务与监控后台线程同为进程内线程，共用同一 stdout；监控用 `print('[Monitor] ...')` 直接写控制台且无分类标签，污染共享控制台、且无按分类过滤的视图。
  - 修复：新建中央日志中枢 `modules/loghub.py`（线程安全环形缓冲 3000 条 + 按 logger 名派生 category + `MonitorConsoleFilter` 将 `dbcheck.monitor` 剥离共享控制台 + 监控专属 `monitor.log`）；监控日志统一改走 `logging.getLogger('dbcheck.monitor')`；巡检/诊断经 `_emit` 闭包写入中枢；新增「运行日志」导航页（全部/巡检/定时巡检/智能诊断/监控/系统 五类过滤芯片 + 关键字搜索 + 自动刷新），由 `GET /api/loghub` 按 category/level/search 过滤供给。监控噪声自此彻底离开共享控制台，且巡检日志可按分类过滤。

- **修复：OceanBase 监控大屏表空间 / QPS-TPS 缺失（用户反馈）**
  - 根因：① 大屏 `screen_metrics.py` 对 oceanbase 直接套 MySQL 家族的 `SHOW GLOBAL STATUS`——OB 不提供 Queries/Com_commit/Com_rollback/Innodb_* 计数器，QPS/TPS 差值恒为空；② 表空间容量查 `information_schema.tables` 的 `data_length+index_length`，OB 未 ANALYZE 前这些列 NULL/0 → SUM 全 NULL 显示 0；③ 监控页深采 `metrics_collector._collect_oceanbase` 的 `COUNTER_KEYS['oceanbase']` 只认 `queries`（OB 不返回）→ 无 `rate_*` 序列 → 前端判「暂不支持深采」。
  - 修复：大屏改用 OB 原生 `gv$sysstat`（聚合全 observer，失败退 `v$sysstat`）stat_id 口径（与 OCP 官方一致）：QPS=stat_id 40000/40002/40004/40006/40008、TPS=30005、缓存命中=50008/50009；表空间 SQL 加 COALESCE 防 SUM 全 NULL；深采补 `ob_qps`/`ob_tps`/`buffer_cache_hit_pct`，`queries` 缺失时用 `ob_qps` 兜底 → 吞吐图出序列。
- **修复：OceanBase 新建数据源测试连接 2013（用户反馈）**
  - 根因：`(2013, 'Lost connection...')` 是 pymysql 元组格式，必来自 pymysql 回退（JDBC 异常形态不同）——该环境 OB JDBC 驱动未装/不可用 → 回退 pymysql → 连上 OB 后首个查询被断。OB 连接握手 lazy，执行首查询才校验 `user@租户` 与 host 白名单（`'user'@'localhost'` 仅本机），不通过即断开。另有两短板：`run_jdbc_test_subprocess` payload **丢弃 database**；pro 端点 `_ct_oceanbase` 直接 `pymysql.connect().close()` 裸抛 2013 无诊断。
  - 修复：`jdbc_test_cli._oceanbase_native_fallback` 捕获 2013/2006 翻译为 OB 专属诊断（user 须 `@租户` / `GRANT...@'%'` 远程授权 / 上传官方 JDBC 驱动）；诊断文案智能检测 user 是否已带 `@`，已带则不再把「未带租户」列主因；`test_oceanbase_connection` 透传 database 进 `extra_kwargs`（修漏传）；`_ct_oceanbase` pro 分支复用专属回退且不再强制 `sys` 库。

## v26.10.8.0 (2026-10-08)
- **修复：AI 助手巡检/诊断多数据源串库（issue #59 防护）**
  - 根因：AI 助手聊天巡检经 `match_datasource` 模糊匹配已保存实例，多数据源时贪心取列表首个、可能连到其它实例；同时后台监控采集日志与巡检日志混流同一 stdout，造成「单源正常、多源串库」的错觉。
  - 修复：AI 助手解析出要巡检的数据源后，先列出全部候选（名称+类型+地址+instance_id）让用户确认，唯一候选才直跑；候选按钮携带 instance_id 回传，后端显式按 id 直取实例、跳过名称模糊解析，杜绝二次反问与选错；`match_datasource` 改为精确优先 + 唯一子串才采用 + 歧义返回 None 交由上游反问。
- **修复：Oracle 11g 监控 SQL 兼容（ORA-00933）**
  - 根因：`monitor/queries.py` 对 12c+ 使用 `FETCH FIRST N ROWS ONLY`，Oracle 11g 不识别该语法。
  - 修复：统一改写为 `SELECT * FROM (...) WHERE ROWNUM <= N`，Oracle 全版本兼容。
- **改进：巡检/监控日志隔离**
  - 巡检任务增加 `[巡检] ===== 开始/结束 =====` 包络行（含目标实例 host:port + db_type）；后台监控采集线程命名 `MonitorCollector` 并在开头打印独立任务标识与 `[Monitor]` 前缀，便于在共享 stdout 中区分两条任务。
- **改进：AI 诊断失败不再向用户暴露内部错误**
  - 新增 `_friendly_ai_failure` 把连接被拒绝/超时/鉴权/解析失败等底层异常翻译为面向用户的中文原因，过滤 `http://`、WinError、`<urlopen error>`、urllib 堆栈路径；原始异常仅 `logging.debug(exc_info=True)` 留存，不再写进巡检报告与前端面板的 AI 诊断结论。
- **优化：AI 助手候选确认 UI**
  - 候选数据源按钮重做为主题化胶囊芯片（accent 圆点 + 数据源名 + db_type 徽标，深浅主题自适应），替代原 Bootstrap outline 按钮。

## v26.10.3.0 (2026-10-03)
- **修复：Oracle JDBC 监控大屏误报宕机 (issue #58)**
  - 根因：`instances` 表缺失 `jdbc_url` 列，测试连接虽能经表单直传完整 JDBC URL 通过，但监控采集在配置 rev 变化时从数据库重载会丢失该字段，回退用 host(IP)/service_name 重建连接串（如 `@//IP:1521/ORCLCDB`），对实际 SID/service 不符的 Oracle JDBC 数据源触发 `ORA-12514`，大屏误报实例宕机。
  - 修复：为 `instances` 表新增 `jdbc_url` 列——ALTER 幂等迁移旧表、CREATE TABLE 补列、INSERT 写入完整 JDBC URL；监控采集在 `jdbc_url` 非空时原样透传，重载后保留用户配置，不再回退重建。
  - 提示：升级后请对受影响 Oracle JDBC 数据源「编辑 → 保存」一次，将完整 JDBC URL 落库即可根治。

## v26.10.2.0 (2026-10-02)
- **P2 信创合规态势：库型维护合并 + 替换决策化**
  - 信创合规页新增「库型维护」单一入口，合并原「分类管理」与「国测认证」两个维护界面；去掉逐库信创判定切换（判定固定为权威默认 / 自定义指定），列表仅保留国测 / 非国测切换按钮。
  - **国外数据库待替换清单升级为「替换决策依据」**：为全部 14 种国外库编写结构化替代元数据（同源 / 兼容 / 适配关系 + 改动量 少 / 中 / 多 + 主要差异 + 推荐理由），列表支持行内展开决策卡与「同源优先 / 国测优先 / 改动少优先」排序；诊断中心国外库提示同步展示关系 / 改动量 / 国测维度。
  - **自定义库型独立管理**：新增 `xinchuang_custom_types` 表，固化 Vastbase / TDSQL / He3DB / HaloDB / NetrixDB 五个国产 + 国测库型为初始数据；添加自定义库型时可指定国产 / 国外 / 国测，**国外库不可标记国测**（前端联动禁用 + 后端双兜底）；旧自定义记录平滑迁移并大小写归一。
  - 修复库型维护删除接口 `sqlite3.Connection.rowcount` 误用导致的报错；`driver_registry` 库型归一化保留原始大小写（去 `_jdbc` 后缀 + `hgdb→highgo`），手工添加库名不再被强制小写。

## v26.9.30.0 (2026-09-29)
- **新增：数据源 JSON 全量导出 / 导入（升级迁移利器）**
  - 数据源管理页新增「⤓ 导出 / ⤒ 导入」：全保真导出连接参数 + SSH 隧道 + 分组信息，弥补旧 CSV 导出不含密码、缺 SSH/MongoDB/TLS 扩展字段的短板，升级后一键恢复全部数据源。
  - 导入采用 merge 模式：同 ID 覆盖更新、新数据源自动新增；密码按本机密钥**重新加密存储**，跨机导入无需关心导出方密钥；脏数据自动跳过并给出原因。
  - 安全门控：含密码导出仅管理员可用（否则 403 自动降级为无密码导出）；导出范围限定当前身份可见集合，防越权。
- **修复：sqlserver_jdbc 在 Java 8 环境连接失败（UnsupportedClassVersionError）**
  - 根因：JVM 选择策略 JDK 8 优先（兼容 ojdbc6 等老驱动），而捆绑的 mssql-jdbc 13.4.0 仅含 jre11 变体（Java 11 字节码），Java 8 加载即抛 class file version 55.0 错误。
  - 修复：捆绑官方 `mssql-jdbc-13.4.0.jre8.jar`（字节码兼容一切 Java 8+ 环境）；新增 JVM 感知的驱动配对引擎——按 jar 名解析所需 Java 版本、探测运行时 JVM 主版本，激活驱动不兼容时自动切换已登记或磁盘上的兼容变体；报错文案附带修复指引。
  - 该机制对所有 `*_jdbc` 插件生效，同类「驱动与 JVM 代差」问题自此根治。

## v26.9.29.0 (2026-09-29)
- **新增「智能基线」页（跨实例 Fleet Intelligence）**
  - **无监督基线学习**：对全部纳管实例按「小时」分 24 桶学习各指标一天内不同时段的正常波动区间（P50/P95 插值分位数），漂移检测用方向敏感的鲁棒 z 分数（≥2 警告 / ≥3 严重）；**容量预测**线性外推触顶日期，已越界立即报告（days_to=0 直接 critical）。
  - **页面能力**：实例排行（基线覆盖率/漂移/容量风险统计）、一键学习全部、下钻抽屉（基线状态 / 漂移检测条 / 容量预测 / 联动处置）；旧 schema（星期×小时 168 桶含 dow 列）自动探测迁移重建。
- **新增「拓扑巡检」页（DB Twin，大屏拓扑之上的智能叠加层）**
  - **复合健康分 0-100**：漂移/容量/实时状态复合扣分，宕机一票否决（0/危急），无智能数据不凭空给分；节点色按健康档位、连线色区分（ADG 蓝 / RAC 灰 / 手动 teal）。
  - **关系自动+手动**：自动识别 Oracle ADG 主→备与 RAC 姊妹线；支持手动声明跨库型依赖连线（主从/集群/容灾/应用依赖/自定义，自连/重复/未知语义拦截）；**24 小时历史回放**；节点下钻直接联动 ⚡触发自治闭环 / 跳转基线下钻。
- **巡检组件化 + 工作流市场**
  - 工作流新增 `inspect` 节点引用章节级巡检组件（`insp:<模板>:<章节>`），支持声明式 `when` 条件（min_severity / min_findings / source，纯数据无 eval）；组件市场提供 3 个内置 runbook（性能三查/容量体检/会话速查）+ JSON 导入导出（同名去重）。
  - **组件面板紧凑化**：巡检组件单组收纳 + 库型徽章、大方块改单行（高度降约 70%）、分组可折叠带计数、搜索按库型命中自动展开。
  - **混合库型防呆**：同一模板混用不同库型组件执行必失败——拖入/属性改 ref 时 toast 提醒，保存时模态确认（说明后果并建议 `match_title` 跨库方案，可强制保存）。
- **安全自治闭环增强**
  - **修复提案抽取只扫 plan.steps 导致 SQL 编辑框空挂**：改为递归遍历整个诊断 JSON 抓 ```sql``` 块 + 写类语句过滤；零提案落 `no_proposals` 终态不再空挂 pending_approval，「重开」加守卫——治好「SQL 编辑不了 / 没有重开按钮」。
  - 基线下钻/拓扑下钻「触发自治闭环」按钮即时反馈（同步接口执行数十秒，点击立即禁用 + 进度提示，防连点）。
- **修复监控大屏两类「实时监控有数据但大屏显示宕机」**
  - **MySQL 5.7**：连接采集 SQL 使用 `COUNT(*) OVER (PARTITION BY ...)` 窗口函数（8.0+ 语法，5.7 报 1064 且无 fallback）→ 改派生表 JOIN，5.7 / 8.0 通用。
  - **oracle_jdbc / uxdb_jdbc**：JDBC 专属数据源曾被归一成 oracle/pg 用 Python 原生驱动直连（忽略 jdbc_url）→ 新增 `JDBC_ONLY_TYPES` 路由强制走 JDBC 子进程批量通道，连接器 id 与模板键分离。
- **UI 调整**
  - 下钻抽屉改为直接覆盖 AI 助手（移除让位偏移）；**AI 助手默认隐藏**，右下角浮动按钮唤出，设置页开关改为「页面加载即展开」；菜单更名：舰队智能→**智能基线**、拓扑孪生→**拓扑巡检**（菜单 key 与数据不变）。

## v26.9.25.0 (2026-09-24)
- **监控大屏新增 Oracle RAC + ADG 拓扑展示**
  - **采集增强**：Oracle 新增 3 个轻量身份查询（权限要求不高于现有 `v$sysstat`）——`v$database`（角色 PRIMARY/STANDBY、`db_unique_name`、open_mode）、`v$instance`（RAC 实例名/编号/主机）、`v$archive_dest`（**主库声明往哪些备库送归档**，主备配对全自动无需手工配置）；transport / apply lag 分开保留。
  - **拓扑视图**：同一 `db_unique_name` 的实例围入**集群虚线框**（簇头标注集群名与主/备角色），同簇主机强制同列保证框体不乱；**主集群 → 备集群 ADG redo 传输线**自适应横/竖走向 + 流动粒子 + 中点延迟牌，备库 down/严重时传输线变红、警告变黄。
  - **实例卡片**：拓扑卡片第 2 行右侧新增主库（绿）/ 备库（蓝）角色徽章；矩阵视图卡片新增 P/S 角色徽章（悬停显示角色 + 集群名），备库卡片始终显示复制延迟。
  - **优雅降级**：低权限查不到 `v$database`、单机 Oracle、历史回放（无该字段）、非 Oracle 库型全部自然回落现有视图，零影响。
- **修复 GitHub Release 发布说明固化问题**
  - **根因**：`.github/release_append.md` 为 v26.9.20.0 时代生成的静态文件且从未随版本更新，CI 原样追加 → 每次 Release 的「主要更新」与 Docker 镜像 tag（硬编码 v26.9.20.0）都是旧内容。
  - **修复**：新增 `scripts/gen_release_append.py`，CI 发版时**从 CHANGELOG.md 动态提取当前 tag 段落**生成「主要更新」，Docker 镜像 tag 按真实 tag 注入；段落缺失时回退提示链接 CHANGELOG，静态文件已删除。

## v26.9.24.2 (2026-09-24)
- **监控大屏新增「实例状态矩阵」默认视图，拓扑连线降级为可切换视图**
  - **背景**：监控实例数量增长后（18+），原拓扑连线区卡片挤成窄竖列、上方大面积空白，信息密度低且无法一眼定位问题实例。
  - **新矩阵视图**（默认）：实例卡片网格铺满中间区——状态顶条色 + 真实数据库 logo + QPS 大数字（按状态着色）+ 近段 QPS 迷你趋势线 + 连接/活跃/表空间或复制延迟 + 连接利用率底条 + 错误 ⚠ 角标；检测中状态呼吸闪烁。
  - **异常置顶**：down/严重 → 警告 → 正常 → 检测中排序，同级按 QPS 降序；可一键关闭恢复纯 QPS 排序。**状态过滤芯片**（全部/严重/警告/正常）带实时计数，点「严重」只看问题实例。
  - **拓扑完整保留**：标题行右侧「矩阵 / 拓扑」切换按钮两种视图下常驻，切回拓扑即恢复原连线图（缩放/拖拽/分页/机柜折叠交互不变）；点击矩阵卡片复用底部详情面板（概览/连接/慢查询/表空间页签）。矩阵模式下跳过拓扑每帧重绘，降低 CPU 占用。
  - 中英文 i18n 同步；实时轮询与历史回放复用同一刷新管线，矩阵自动跟随。
- **修复切换拓扑视图后图示跑到显示区域外且比例过小**
  - **根因**：帧循环按画布内联 `style.display` 判断可见性，而画布初始由样式表隐藏（内联值为空）→ 页面加载起就持续用 0×0 隐藏画布执行视口拟合，算出错误缩放与偏移并被记住；切回拓扑时因实例数未变不触发重拟合。
  - **修复**：帧循环改按视图模式门控；切到拓扑时强制按真实可见尺寸重新拟合；绘制前对零尺寸画布直接跳过，杜绝隐藏画布污染拟合参数。
- **修复矩阵卡片右上角错误角标「!」显示不全**
  - 根因：三角角标的右上削角半径把「!」所在角落削掉了。已将「!」移入三角实心区，并让角标被卡片圆角干净裁切。

## v26.9.24.1 (2026-09-24)
- **修复 PyInstaller 打包遗漏 `cryptography.hazmat.primitives.kdf`，oracledb thin 模式连接报 DPY-3016（Issue #57）**
  - **现象**：Windows 冻结包（v26.9.20.1 起）连 Oracle 报 `DPY-3016: unsupported client library version` / 找不到 kdf 模块，源码直装正常。
  - **根因**：3 个 PyInstaller spec（Windows/macOS/Linux）的 cryptography hiddenimports 为**手工罗列清单**，自 2026-06-04 后未随 cryptography 版本更新，遗漏 `cryptography.hazmat.primitives.kdf` 全部 8 个子模块（pbkdf2/scrypt/hkdf/x963kdf/kbkdf/concatkdf/argon2/kdf）；oracledb thin 模式运行时才动态导入 kdf，PyInstaller 静态分析扫不到 → 打包后缺模块即崩。
  - **修复**（f2bc70f）：hiddenimports 改为 `collect_submodules('cryptography.hazmat')` 自动收集，另补 `cryptography.fernet` / `cryptography.utils` / `cryptography.__about__`；本地构建验证 PYZ 模块数 2652 → 2671，kdf 全部入包。
  - **新增打包验证脚本** `scripts/verify_pyz_kdf.py`：解析冻结包 exe 内嵌 PYZ 目录，核验 kdf 等关键模块是否入包，可对任意发版包复跑。

## v26.9.24.0 (2026-09-23)
- **修复 AI 聊天助手「正在巡检…」永远不结束（HGDB / 国产库必现）**
  - **现象**：在 AI 助手聊天框发「巡检 XXX 连接数」后，界面持续转圈「正在巡检」无结果返回；发「列一下所有数据源」答非所问（LLM 凭空编造）。
  - **根因**：聊天两条链路（SSE 流式 `_stream_inspection_response`、非流式 `/api/chat`）启动巡检时**漏写 `db_info['_db_type']`**，而正式巡检入口 `_run_inspection_subprocess` 已正确写入；`run_inspection_task` 取到 None 直接 `return`，却**未把 `tasks[id]['status']` 置为 error**，前端轮询永远拿到 `running` 无限转圈；同时 JVM 类数据库（HGDB/DB2/SQLServer-JDBC 等）此前没接到子进程通道，会退化到进程内起 JVM 钉死 gevent hub。错误事件用 socketio 单播发到聊天未 join 的 room，用户也看不到。
  - **修复**：新增统一分发函数 `_start_chat_inspection_task`（与正式巡检入口对齐）——补 `_db_type` + `JVM_INSPECTION_DB_TYPES` 命中走 `_run_inspection_subprocess` 子进程 + 分发异常兜底 `status='error'`；`run_inspection_task` 缺 `_db_type` 早返回处补 `status='error'` 双保险；删除两处内联 `task_func_map`。
- **新增「平台数据查询」意图（答非所问 → 直接查平台）**
  - 规则命中「列举词（列出/查看/有哪些/所有/数量…）+ 目标词（数据源/实例/连接…）」时，直接调用 `get_instance_manager().get_all_instances(mask_password=True)` 返回真实清单表格（名称/类型/地址），不再交给 LLM 泛答；SSE 与非流式两路均优先于问答分类接入。
  - `parse_intent` 的 db_type 枚举补全 hgdb/kingbase/ivorysql/mariadb/mongodb/highgo 等，并补 `highgo→hgdb`、`kingbasees→kingbase` 归一化，降低 LLM 猜类型概率。
- **AI 助手贯通智能诊断中心与工作流（P1）**
  - 聊天意图分类扩展为 diagnose / workflow / inspect / qa 四类：「诊断 XX」「根因分析」「启动 XX 工作流」等可直接在聊天框触发智能诊断中心（`hub.dispatch / dispatch_stream` 逐事件流式播报协调员/进度/重规划/Reviewer 结论）或启动工作流任务；SSE 与非流式两路均接入。inspect 关键词移除「诊断」消歧，避免误判为普通巡检。
  - 前端聊天流式渲染补 `type=qa` 分支（此前平台查询 SSE 响应被静默丢弃）。
  - 聊天里「巡检某个具体问题」（如「巡检连接数」「分析一下锁等待」「看下内存使用」）自动识别为定向分析，**直通智能诊断中心**而非全量巡检任务；与诊断中心复用同一 `detect_focus_topic`（主题词+意图词双命中，广谱目标仍走普通巡检），确定性规则不依赖 LLM。
- **智能诊断中心新增第 13 专家「定向分析专员」（focus_analyst）**
  - 解决「让分析一个具体问题却甩出一堆无关结论」：主题+意图双命中进入定向模式（连接/锁/慢查询/内存/容量/复制/缓存/计算/IO 共 9 类主题），编排固定「运行监控 → 深度巡检 → 定向分析」并**抑制重规划**追加无关专家；确定性编排优先于 AI 编排。
  - 三层分析降级：BIC-QA 已配置优先知识库分析 → 未配置走已配置 AI 模型从巡检结果分析 → 均不可用给原始相关数据，绝不编造。
  - **定向数据精准抽取**：按 checkdb 巡检结果 context 键名正则只抽取对应主题数据段（如连接 → `sessions`/`hgdb_conn_summary`），不再把全库巡检数据一股脑喂给分析模型；键名覆盖全部库型（MySQL/PG/Oracle/DM 内置 + hgdb/uxdb/db2/sqlserver/redis/mongodb/clickhouse 插件，30 组矩阵回归）。
  - 无关发现不丢弃：折叠进「其他发现」（前端默认收起可展开）；诊断结果与 AI 聊天入口同步生效。
- **修复 HGDB 等 JPype 插件库型定向分析拿不到巡检数据**
  - **根因**：插件路径巡检返回未透出 `context`，且 HGDB 走 JPype/JDBC 采集的行字典**键是 `java.lang.String` 包装对象**，子进程回传 `json.dumps` 序列化崩溃 → 兜底 `ok=False` → 定向分析拿空数据。
  - **修复**：巡检内联与插件路径均透出 `context`（`_sanitize_for_json` 递归转换，dict 键强制转原生类型）；CLI 序列化兜底错误带上异常详情，便于定位。
- **UI 打磨**
  - 智能诊断中心专家卡片：长标题最多两行显示（不再截成一行看不全）；执行顺序角标移到左下角并改亮色橙渐变；定向分析专员卡片图标/主题色；定向分析结论横幅 + 「其他发现」折叠渲染。

## v26.9.23.0 (2026-09-23)
- **受限容器环境 OpenBLAS 多线程创建被拦截，导致容器启动即崩溃（Docker 部署修复）**
  - **现象**：在国网云桌面、企业安全容器、定制 seccomp / LXC 嵌套虚拟化 / K8s 等受限容器里，用 Docker 部署 RaccoonX（DBCheck）启动即报 `OpenBLAS blas_thread_init: pthread_create failed for thread N of M: Operation not permitted`。
  - **根因**：numpy 1.26 内置的 OpenBLAS 在 `import` 阶段按宿主机 CPU 数预建 BLAS 线程池，每建一个线程都要调 `clone()` 系统调用；受限容器底层直接拒绝 `clone()`，导入即崩。该拦截**与 `ulimit` / `--privileged` 无关**——日志里 `RLIMIT_NPROC` 明明是 `65535` 也照样崩，加 `--ulimit nproc=-1` 或 `--privileged` 均无效。
  - **修复**：镜像层（`deploy/Dockerfile`）与启动入口（`web_ui.py`）在 numpy 导入前，默认将 `OPENBLAS_NUM_THREADS` / `OMP_NUM_THREADS` / `MKL_NUM_THREADS` / `NUMEXPR_NUM_THREADS` 设为 `1`，从根上让 OpenBLAS 不建线程池（单线程模式下完全不调 `clone()`）。本项目 numpy 仅用于 openpyxl / 报表等轻量数值场景，单线程几乎无性能损失；CPU 密集场景可用 `-e OPENBLAS_NUM_THREADS=4` 覆盖默认值。
  - **影响范围**：仅影响容器 / 受限 Linux 部署；Windows 直装、普通 Linux 直装不受影响。旧镜像（v26.9.20.1 及之前）需重新拉取 `jackge12345/dbcheck:v26.9.23.0`。

## v26.9.20.1 (2026-09-20)
- 锁定 `JPype1<1.6` 兼容 Java 8（避免 CI 拉到 1.7.1 在 JDK8 机器 `startJVM` 崩溃导致测试连接子进程无结果）；拆分 Oracle 测试连接为独立模块，测试连接子进程不再 import 整个 Flask 应用。

## v26.9.20.0 (2026-09-20)
- RaccoonX（浣巡）品牌升级、SQL 审计 MVP2、智能诊断中心迭代、公告 banner 系统、打赏二维码上线。

## v26.9.15.0 (2026-09-15)
- **告警邮件/Webhook 通知（重磅，678aa95）**：新增 `modules/monitor/alert_notify.py` 告警状态机，完全复用设置页既有邮件 SMTP / 企业微信/钉钉 Webhook 通知配置；**状态迁移才发送**（正常→告警、warn/crit 等级变化、告警→恢复），同一告警绝不重发；服务启动时已处于异常的实例**合并发送一封摘要邮件**（防重启刷屏且不漏报）；多实例同轮告警 SMTP 串行发送防并发拒信；通知主题一眼明确问题（`[DBCheck][宕机] 实例(地址) 错误摘要`）。修复采集快照缺 `id` 字段导致状态机空转的缺陷。
- **通知密码加密根修（678aa95）**：根治「解密邮件密码失败」——`_save_config` 整节点替换曾把首次生成的加密密钥冲掉致密文永久解不开；现显式保留密钥、配置文件原子写（tmp+os.replace）、解密路径不再生成密钥、配置持续损坏时拒绝保存（防清空其他配置节点）、失败提示记忆化只打一次且可操作。
- **监控大屏连线重构（678aa95）**：列主干与主机→实例双竖线合并为**单主干母线**（消除叠加错位），主干恒为主题色、分支短线按节点状态着色（故障只红自身支线并闪烁），流动粒子全线等间距封顶 6 颗（永不交叠）；实例卡片改用**真实数据库 logo**（contain 拟合 + emoji 回退）、错误改右上角斜三角角标（点详情看完整错误）；卡片文案 `fitText` 自适应截断防溢出（319c664）。
- **采集增强（678aa95 / a0a5fef）**：新增 MongoDB / Redis **原生采集通道**（`native_collect.py`，pymongo / redis-py）；GBase8s / DB2 / ClickHouse 补齐复制（repl）与锁等待（locks）指标 SQL；HGDB 等慢查询依赖缺失（如无 `pg_stat_statements` 扩展）按实例记忆化**静默降级**，次轮直达 fallback 不再刷错误日志；SSH 跳板信息在大屏展示。
- **数据源修复（2aea899）**：编辑数据源时库名不回填且保存误变为新增。
- **首页入口**：Hero 区新增「监控大屏」快捷按钮（主题色描边 + 呼吸绿点，9 语言 i18n）。
- **版本统一**：各源文件版本标记 v26.9.14.1 → v26.9.15.0（version.py / version.json / Dockerfile / build 脚本 / CI / login.js / login.html / skill `dbcheck` `scripts/version.py` / deploy 脚本 / release_append）。

## v26.8.20.0 (2026-08-20)
- **版本统一**：各源文件版本标记 v26.8.17.0 → v26.8.20.0（version.py / version.json / Dockerfile `VERSION.txt` / build 脚本 / CI / login.js / skill `dbcheck` `scripts/version.py` / deploy 脚本），消除版本漂移。
- **JDBC 统一连接层（重磅）**：新增 `modules/jdbc_connector.py` 统一连接层，连接测试与 8 类 JDBC 巡检全部隔离到干净子进程执行（`jdbc_test_cli` / `jdbc_inspection_cli`），16 类数据库统一 JDBC 接入（PG 系 / MySQL 系批量收口），根治 gevent 下进程内 JVM/JPype 引发的界面卡死与死锁。
- **JDBC 驱动版本选择**：`driver_registry` 支持按版本解析驱动 jar，5 个 JDBC 插件 `driver_version` 透传横向铺开，DM / GBase 接入驱动管理，修复 clickhouse / uxdb 测试路由。
- **MySQL 系巡检报告修复（d0e3950）**：InnoDB 表空间列表 + 数据库级别权限章节去行转列（改为横向单行表）；修复 MySQL 巡检 InnoDB 表空间查询失败（Unknown table，运行时按版本自适应探测 modern/legacy 表名）。
- **打包 / Docker 修正（7f84b0d）**：P0/P1 打包与 Docker 脚本修正；清理临时脚本并新增 `_tmp_*` 忽略规则（f77ceb8）。
- **详情见**：`docs/release/v26.8.20.0-release-notes.md`。

## v26.8.13.0 (2026-08-13)
- **版本统一**：各源文件版本标记 v26.8.12.1 → v26.8.13.0（version.py / version.json / Dockerfile `VERSION.txt` / build 脚本 / login.js / skill `dbcheck` `scripts/version.py` / README + README_zh 徽章 / deploy 脚本 / release 说明），消除版本漂移。
- **安全加固**：SQL 编辑器强制只读（仅放行 SELECT / SHOW / EXPLAIN 等查询类命令，多语句含非只读整体拒绝 HTTP 403）+ 新增 Redis 只读命令分支（拒绝 DEL / FLUSH* / SET 等写删管理命令）（commit a7ad729）。
- **SQL Server JDBC 连接修复**：`encrypt=false` 不再附 `trustServerCertificate`，服务器强制加密时自动回退 TLS（commit 1a88ba7）。

## v26.8.11.0 (2026-08-11)
- **修复 GitHub Issue #46：MariaDB 10.3 巡检报语法错误**：MariaDB 10.3/10.4 不支持 `SHOW BINLOG STATUS`（该命令 10.5.2+ 才引入），`modules/entrypoints/main_mariadb.py` 在 `log_bin=ON` 时把 `master_status` 替换为该语句，导致执行巡检报 1064 语法错误；统一改为 `SHOW MASTER STATUS`（所有 MariaDB 版本可用，且为 `SHOW BINLOG STATUS` 的别名）。（详见 commit 87b499c）
- **版本统一**：各源文件版本标记 v26.8.10.x → v26.8.11.0（version.py / version.json / Dockerfile `VERSION.txt` / build 脚本 / login.js / skill `dbcheck` `scripts/version.py` / README + README_zh 徽章），消除此前 `version.py`(v26.8.10.2) 与 `version.json`(v26.8.10.3) 的版本漂移。

## v26.8.10.1 (2026-08-10)
- **新增 DBCheck MCP Server（首发，Spike）**：新增 `modules/mcp_server/` 零第三方依赖包，以 JSON-RPC 2.0 over stdio 暴露 `dbcheck.list_instances` 与 `dbcheck.run_inspection` 两个 tool，可被 WorkBuddy / Codex / Claude Desktop 等 MCP 客户端直接调用；stdout 仅承载协议流（散落 print 全量重定向 stderr），响应统一 `ensure_ascii=True` 以规避 Windows 管道 cp936 解码导致的中文乱码；鉴权默认关闭，可用 `DBCHECK_MCP_REQUIRE_AUTH=1` + `DBCHECK_MCP_API_KEY` 开启。
- **首页实例下拉框为空 + 图表「ECharts未加载」修复（f00d04a）**：`initMonitor()` 在 `echarts` 未定义时直接 `return`，致其后 `loadMonitorSummary()` 永不执行、实例列表被连带清空；改为仅降级图表区并继续加载实例列表。同时 ECharts 改为本地 `/static/js/echarts.min.js` 优先、失败回退 CDN（新增 5.5.1 离线包），`loadMonitorSummary()` 抽出 `_fetchMonitorInstances()` 支持 `metrics/summary` → `datasources` 双端点回退且不再静默吞异常，`ensureMonChart()` 补 echarts 守卫。
- **`deploy/release.sh` 版本号校验修复**：正则 `^[0-9]+\.[0-9]+\.[0-9]+$` 仅接受三段版本，四段版本（如 `26.8.10.1`）会被误判为格式错误而直接退出；改为 `^[0-9]+\.[0-9]+\.[0-9]+(\.[0-9]+)?$`，与 `release.ps1` 行为对齐。
- **版本号更新**：各源文件版本标记 v26.8.9.1 → v26.8.10.1（version.py / version.json / Dockerfile / build 脚本 / CI / login.js / skill `dbcheck` `scripts/version.py` / deploy 脚本）。
- **详情见**：`docs/release/v26.8.10.1-release-notes.md`（含 WorkBuddy / Codex / Claude Desktop 三种客户端的 MCP 接入配置）。

## v26.8.9.1 (2026-08-08)
- **Web 启动控制台 Banner（cfc2d9d）**：复用 cli.py 的 DBCheck ASCII 图案（仅图案，不含菜单文字）注入 Web 启动流程，图案下方补充版本 / 版权 / 许可证信息；注入 `app.py:main()` 首行，`web_ui.py` 保持 63 行 shim 不变；含 Windows ANSI 兼容与 UnicodeEncodeError 兜底。
- **Oracle 双模板遮蔽修复（a16a29c）**：删除 `plugins/available/oracle_jdbc/sql_templates.json`（历史遗留 7 条裸 list），让 oracle 走 `template_data.json` 的 21 章 / 52 条完整模板。
- **社区版「巡检编排」菜单 404 修复（dc13149）**：原 `pro_available` 被规则引擎探测误判为 True，致社区版显示 flow 菜单且 `/flow` 仅专业版注册而 404；改为 `pro_available=bool(is_pro())` 仅门控 flow，新增 `rules_available` 门控规则引擎，社区版规则引擎 UI 不受影响。
- **版本号更新**：各源文件版本标记 v26.8.8.1 → v26.8.9.1（version.py / version.json / Dockerfile / build 脚本 / CI / login.js / skill `dbcheck` `scripts/version.py` / deploy 脚本）。

## v26.8.8.1 (2026-08-08)
- **定时巡检入口路径错位（`24e126f`）**：`run.py` 以 `PROJECT_ROOT` 作根去加载 `main_xxx.py`，但入口脚本实际在 `modules/entrypoints/`，导致定时任务加载失败（`#43`/`#44`）；新增 `ENTRYPOINT_DIR` 并全量改用，12 个 `run_*` 一并修正。
- **定时巡检报告为空（`bfaa817`）**：各 `run_*` 以空 context 调 `saveDoc.contextsave()` 仅生成空壳 docx；改为统一 `data.generate_report(ofile, inspector_name)` 真实渲染（含误判为已正确的 `run_yashandb`，本次补齐）。
- **补充分发 6 库 + 3 元组解包（`8448aa8`）**：`scheduler.py` 原只分发 6 种内置库，MariaDB/OceanBase/IvorySQL/YashanDB/GBASE/KingbaseES 报「不支持」；补全 6 个分支，并将 `report_file, _ =` 改为 `report_file, *_ =` 修复 `too many values to unpack`。
- **支持插件类型 + 统一报告落盘（`3d30c13`）**：重构为 `runner_map`（13 键）+ `_run_plugin_inspection()`（discover_plugins→按 db_type 匹配已启用插件→main_class 实例化→connect/collect_data/generate_report）；插件类型报告由 `history/<db_type>/` 统一改落 `paths.REPORTS_DIR`（`data/reports`），新增渲染失败兜底断言。
- **深色主题可读性（`a5f1761`）**：`web_templates/index.html` 定时巡检任务卡片 4 处颜色改为 `color: var(--text)`，深色模式下文字/按钮可辨。
- **版本号更新**：各源文件版本标记 v26.8.7.1 → v26.8.8.1（version.py / version.json / Dockerfile / build 脚本 / CI / login.js）。
- **详情见**：`docs/release/v26.8.8.1-release-notes.md`。

## v26.8.7.1 (2026-08-07)
- **版本号更新**：各源文件版本标记 → v26.8.7.1（version.py / version.json / skill `dbcheck` `scripts/version.py` / README + README_zh 徽章 / Dockerfile `VERSION.txt` / `scripts/build.sh` + `scripts/build-multiarch.sh` / CHANGELOG 顶段）；顺带修正此前 `version.py (v26.8.3.1)` 与 `version.json (v26.8.6.1)` 不一致造成的版本漂移。
- **修复用户中心改密双重哈希 (`2c13a9d`)**：`change_password()` 先 `bcrypt` 一次、`user_service.update_user()` 内部再 `bcrypt` 一次，库内存 `bcrypt(bcrypt(pw))`，登录只单次校验 → 新旧密码均无法登录；改为传明文交由 service 层统一单次哈希。
- **修复 SQL Server(JDBC) 路由 (`4ff35a8`)**：显式 `connection_mode='jdbc'` 在 JDBC 环境不可用时静默穿透到 pyodbc 兜底（报 `unixODBC Can't open lib 'SQL Server'`）；改为显式 jdbc 直接报具体原因、`auto` 仍 JDBC 优先→ODBC 兜底，`sqlserver_jdbc` 缺省一律按 jdbc；`main_sqlserver_dual._PROJECT_ROOT` 改走 `paths.PROJECT_ROOT` 并新增 `jdbc_unavailable_reason()`；`main_sqlserver.py` 零修改。
- **补齐 KingbaseES 默认基线 (`51a6bdd`)**：`_builtin_default_baselines()` 新增 `kingbase` 段（13 条，复用 PostgreSQL 基线）；新增 `ensure_missing_db_type_baselines()` 按 db_type 计数>0 整段跳过、纯增量零重置，老库启动自动补齐且不影响自定义基线。
- **`.db_key` 迁移至 `data/` (`d7754ff`)**：`paths.DB_KEY_PATH` 锚定 `DATA_DIR/.db_key`（原 `PROJECT_ROOT/.db_key` 在 frozen 下重装会丢密钥）；新增 `DB_KEY_PATH_LEGACY`，`instance_manager._get_fernet()` 首次启动 `shutil.copy2` 幂等迁移且保留旧文件，历史密码可继续解密。
- **修复巡检配置库路径与密码解密运行时错误 (`4540dee`)**：`inspection.db` frozen 下 `unable to open database file`（统一 `paths.INSPECTION_DB` + 确保父目录 + legacy 迁移）；`._decrypt_pwd` 失败返空串而非密文，新增 `get_all_instances_decrypted()` 供 `metrics_collector`/`monitor/engine` 用明文密码，修复首页实时监控 Oracle JDBC `ORA-01005`/`ORA-28000` 无数据。
- **插件模板/基线种子兼容 (`21ffd36`)**：loader 同时识别 `sql_templates.json`/`template_data.json` 与 `baselines.json`/`baseline_data.json`；新增 `seed_enabled_plugins_data()` 启动时幂等播种，修复打包后 `data/` 为空导致 5 个 JDBC 插件模板缺失。
- **其他 (`d4b6940`)**：修复 `web_templates/index.html` 结果展示相关问题（2 行）。
- **详情见**：`docs/release/v26.8.7.1-release-notes.md`。

## v26.8.3.1 (2026-08-03)
- **版本号更新**：各源文件版本标记 v26.8.2.2 → v26.8.3.1（version.py / version.json / skill `dbcheck` `scripts/version.py` / README + README_zh 徽章 / Dockerfile `VERSION.txt` / `scripts/build.sh` + `scripts/build-multiarch.sh` / CHANGELOG 顶段）。

## v26.8.2.2 (2026-08-02)
- **版本号更新**：各源文件版本标记 v26.8.2.1 → v26.8.2.2（version.py / version.json / skill `dbcheck` `scripts/version.py` / README + README_zh 徽章 / Dockerfile `VERSION.txt` / `scripts/build.sh` + `scripts/build-multiarch.sh` / CHANGELOG 顶段）。
- **巡检报告**：隐藏风险表的「修复建议 SQL」列（保留数据仅移除渲染，含 Oracle 引擎镜像），AI 诊断章新增免责声明「鉴于 AI 分析可能存在错误，请仔细确认 AI 给出的分析结果」（9 语言）。
- **AI 诊断**：修复 `_call_openai` 静默吞错（HTTP 200 带 error / 空 choices / 空 content 改为显式抛错），失败时向 Web 错误卡与 Word 第 8 章展示真实原因；修正 Web 端陈旧的「请检查 Ollama 服务状态」提示为覆盖在线模型 + Ollama 的准确文案（9 语言）。

## v26.8.2.1 (2026-08-02)
- **版本号更新**：各源文件版本标记 v26.8.1.1 → v26.8.2.1（version.py / version.json / skill `dbcheck` `scripts/version.py` / README + README_zh 徽章 / Dockerfile `VERSION.txt` / CHANGELOG 顶段）。

## v26.8.1.1 (2026-08-01)
- **版本号更新**：各源文件版本标记 v26.7.30.1 → v26.8.1.1（version.py / version.json / skill `dbcheck` `scripts/version.py` / README + README_zh 徽章 / Dockerfile `VERSION.txt` / CHANGELOG 顶段）。

## v26.7.30.1 (2026-07-30)
- **版本统一**：各源文件版本标记 v26.7.29.2 → v26.7.30.1（version.py / version.json / skill `dbcheck` `scripts/version.py` / README + README_zh 徽章 / CHANGELOG 顶段），官网（website 分支）同步更新至 v26.7.30.1（index.html meta/og 描述、hero 版本徽章、新增 website `version.json`）。
- **VI 视觉升级与登录页重设计**：整体配色由藏青→科技绿改为藏青→浅蓝（绿色仅作点缀）；SVG 图标系统替代 Font Awesome；官网 hero 区突出 IP 吉祥物浣熊；Web UI 登录页重写为左右分栏布局（品牌区吉祥物 + 玻璃拟态登录卡片）并接入 9 语言 i18n 切换；侧边栏/登录页 logo 去白底并放大。

## v26.7.29.2 (2026-07-29)
- **修复容灾备份（DR）模块镜像依赖缺失**：`requirements-docker.txt` 补回 `requests` 与 `croniter` 两个 DR 模块的硬依赖，修复因镜像 venv 缺包导致 DR 蓝图被静默吞掉、`POST /api/dr/plans` 报 405（前端保存备份计划失败）的问题。
- **版本统一**：各源文件版本标记 v26.7.29.1 → v26.7.29.2（version.py / version.json / Dockerfile / skill `dbcheck` `_meta` + `_skillhub_meta` + `scripts/version.py` / README + README_zh 徽章 / CHANGELOG 顶段）。

## v26.7.29.1 (2026-07-29)
- **新增瀚高 HGDB 巡检（JDBC）**：新增 `plugins/available/hgdb_jdbc` 巡检插件（PostgreSQL 14.20 内核，JDBC 接入，默认端口 5866，默认库 highgo，复用 PG 模板与规则引擎），数据库类型 19 → 20；新增 `pro/rules/builtin/hgdb.yaml`（12 条风险规则），SQL 编辑器 psycopg2 路径接入 HGDB（列库 / 列表视图 / 执行 SQL）；中英文 README 补充 HGDB 支持说明、内置插件表与巡检覆盖表。
- **优炫 UXDB 规则引擎生效修复**：`uxdb_jdbc` 的 `collect_data` 接入 `analyze_with_plugins('uxdb', context)`，使既有 `uxdb.yaml` 规则在巡检时真正触发（此前规则存在但不触发）。
- **版本统一**：各源文件版本标记 v26.7.28.1 → v26.7.29.1（version.py / version.json / Dockerfile / skill `dbcheck` `_meta` + `_skillhub_meta` + `scripts/version.py` / README + README_zh 徽章 / CHANGELOG 顶段），官网（website 分支）同步更新至 v26.7.29.1。

## v26.7.28.1 (2026-07-28)
- **版本统一**：各源文件版本标记 v26.7.26.1 → v26.7.28.1（version.py / version.json / Dockerfile / skill `dbcheck` `_meta` + `_skillhub_meta` + `scripts/version.py` / README + README_zh 徽章 / CHANGELOG 顶段）
- **智能诊断能力下沉社区版**：智能诊断中心、诊断历史、eBPF 内核级监控由专业版下沉至社区版免费提供（多专员协作诊断、诊断结论落库溯源、块设备 IO/CPU 内核级归因）
- **新增优炫数据库（UXDB）巡检**：新增 `plugins/available/uxdb_jdbc` 巡检插件（PostgreSQL 兼容系，JDBC 接入，默认端口 33060，复用 PG 模板与规则引擎），数据库类型 18 → 19
- **其它优化**：首页实例分布图重设计（左侧自定义图例 + 右侧独立圆环）、菜单与权限配置 `menu.flow` 国际化补全、浅色主题打磨、9 语言 i18n 对齐、社区版全面开源（Apache-2.0 + 强化署名）、CI license-header 校验与 GitHub Actions 运行环境升级至 Node 24

## v26.7.26.1 (2026-07-26)
- **版本统一**：各源文件版本标记 v26.7.24.0 → v26.7.26.1（version.py / version.json / Dockerfile / README + README_zh 章节 / CHANGELOG 条目）；官网（website 分支）同步更新至 v26.7.26.1。
- **新增 ClickHouse 巡检支持**：新增 `plugins/available/clickhouse_jdbc` 巡检插件（JPype1 + clickhouse-jdbc 驱动，默认端口 8123），覆盖库/表/对象查询与 SQL 在线执行；新增 `pro/rules/builtin/clickhouse.yaml`（15 条风险规则）与基线配置（9 项参数），复用 `pro.rule_engine` 智能风险分析，支持一键修复 SQL；SQL 编辑器支持 ClickHouse 语法高亮与执行。数据库类型 17 → 18，巡检规则 300+（含 ClickHouse 15 条）。

## v26.7.24.0 (2026-07-24)
- **版本号统一**：各源文件版本标识 v26.7.21.1 → v26.7.24.0（version.py / version.json / Dockerfile / skill `dbcheck` `_meta` + `_skillhub_meta` + `scripts/version.py` / README + README_zh 徽章 / CHANGELOG 顶段）
- **新增 Redis 单机与集群巡检**：新增 `plugins/available/redis` 与 `redis-cluster` 巡检插件（采集 11+ 章节、集群 seed-node 自动发现、规则引擎 `redis.yaml`/`redis-cluster.yaml`、智能分析 + AI 诊断接入），详见公众号文章《DBCheck v26.7.24.0：新增 Redis 单机与集群巡检，KV 版图正式补齐》

## v26.7.21.1 (2026-07-19)
- **版本号统一**：各源文件版本标识 v26.7.19.1 → v26.7.21.1（version.py / version.json / Dockerfile / skill `dbcheck` `_meta` + `_skillhub_meta` + `scripts/version.py` / README + README_zh 徽章 / CHANGELOG 顶段）
- **合并 main → professional（MongoDB 完整功能）**：将 main 分支的 MongoDB 巡检全链路合并至 professional 分支
  - **插件接入钩子**：`pro/metrics_collector.py`（mongodb 计数器 + `_connect` 分支 + `_collect_mongodb`）、`index_health.py`（`analyze_mongodb_indexes`）、`slow_query_analyzer.py`（`MongoDBSlowQueryAnalyzer`）、`inspection_engine.py`（db_type 名称映射 + `MONGO_SECTION_TITLES` + `baseline_results` 白名单修复）、`pro/instance_manager.py`（MongoDB 专用连接配置列）、`web_ui.py`（路由/表单/logo/`smart_analyze` 透传）、`web_templates/index.html`（菜单/表单/NoSQL 徽章）、`i18n`（MongoDB 文案）、`builtin_registry.json`（mongodb 注册）、`requirements.txt`（`pymongo>=4.6`）
  - **插件资产**：`plugins/available/mongodb` 整体升级为社区版（含 80 条 mongodb.yaml 规则）、`pro/rules/builtin/mongodb.yaml`、`templates/mongodb_wordtemplates_v1.0.docx`、`scripts/mongo-test-standalone.*`、`analyzer.py` 新增 `smart_analyze_mongodb`
  - **intelligence/ 专有模块与其它 db_type 逻辑完整保留**

## v26.7.17.1 (2026-07-17)
- **版本号统一**：各源文件版本标识 v26.7.15.1 → v26.7.17.1（version.py / version.json / Dockerfile / skill `dbcheck` `_meta` + `_skillhub_meta` + `scripts/version.py` / README + README_zh 徽章 / CHANGELOG 顶段）
- **合并 main → professional**：将 main 分支的容灾备份模块、NOTICE 合规声明、OceanBase 巡检全链路合并至 professional 分支
  - **容灾备份模块**：基于 autobackup 引擎的定时备份与调度（MySQL/MariaDB/PostgreSQL/文件），含 Cron 调度、保留天数清理、Webhook 通知、健康度评分
  - **OceanBase 巡检全链路**：新增 `main_oceanbase.py` 巡检实现、oceanbase.yaml 规则、Word 模板、监控扩展、UI 全链路支持（dbIcons/dbLogos/portMap/userMap + compat_tag）
  - **规则引擎修复**：`eval(tree)` 替换为 `compile(tree) + eval(code)` 安全求值；新增 `_safe_eval_param()` 参数表达式安全求值
  - **监控扩展**：`pro/metrics_collector.py` 追加 oceanbase 注册与 `_collect_oceanbase()` 方法
- **NOTICE 合规声明**：新增 NOTICE 文件，声明 vendored autobackup 引擎的 MIT 许可

## v26.7.15.1 (2026-07-15)
- **版本号统一**：各源文件版本标识 v26.7.13.1 → v26.7.15.1（version.py / version.json / Dockerfile / skill `dbcheck` `_meta` + `_skillhub_meta` + `scripts/version.py` / README + README_zh 徽章 / CHANGELOG 顶段）
- **专业版 README 更新**：新增「专业版专属能力」详节与「社区版 vs 专业版 · 核心能力对比」表；标题/简介校正为 Professional / Commercial 以匹配专有版性质
- 同步 main 的 MariaDB 原生巡检支持、插件双类型模型（巡检/规则）、插件市场 UI 优化与巡检结果页修复（详见 main 分支发版说明）

## v26.7.13.1 (2026-07-13)
- **同步 main 分支通用修复至 professional**：
  - 修复 `web_ui.py` 巡检目标识别中嵌套引号 f-string 在 Python ≤3.11 下的 SyntaxError
  - 修复打包后 RBAC 初始化失败 `no such table: um_user`（RBAC 库路径改为单层 `dirname(__file__)`，与 `db_manager` 一致；spec `data_dirs` 增加 `db` 目录随包）
  - 清理 PyInstaller `hiddenimports` 无效/错误条目：`flask_cors`、`dmpython`、`python_docx`(保留 `docx`)、`click._bashcomplete`、`defusedxml`、`gevent.wsgi`/`gevent.http`；`runtime-hook-gevent.py` 移除 gevent 1.4+ 已删除子模块导入（哑弹）
  - `yasdb` 驱动改为可选懒加载（缺失时友好报错，不再 `sys.exit` 终止 web 进程）；`monitor_engine.py` 监控路径 `import yasdb` 加 `try/except ImportError` 保护
  - `.gitignore` 增加 `templates/` Word 模板白名单，模板文件纳入版本库
- 同步 main 的 MariaDB / 双类型支持与多项修复（详见下记历史版本说明）

## v26.7.11.1 (2026-07-11)

### 🐛 修复
- **#28 AI 诊断测试连接 500**：主分支（main）「AI 诊断设置」页面点「测试连接」报 500（`TypeError: _probe_openai_model() missing 3 required positional arguments`）。根因为 `@app.route('/api/test_openai')` 装饰器误挂在辅助函数 `_probe_openai_model` 上，移除误挂装饰器后恢复正常
- **实时慢查询 / 活跃连接监控数据源下拉框空**：移植 professional 分支已有的占位逻辑，下拉框不再空白
- **#29 添加 Oracle 数据源 DPY-3015**：扩展 oracledb thin→thick 回退判定（命中 `DPY-3015`），自动切 thick 模式（Oracle Instant Client）
- **#26 插件市场安装 Oracle JDBC 插件回滚**：修复 `load_plugin()` 未将插件目录加入 `sys.path`，改用 `load_plugin_with_error()` 透出真实异常

### 🔧 工程
- 版本号同步：各源文件版本标识 v26.7.11.1 → v26.7.13.1

## v26.7.8.1 (2026-07-08)
- **Oracle (JDBC) 插件路由修正**：`oracle_jdbc` 类型数据源的实时监控改为统一走插件 JDBC 连接（JPype + ojdbc8.jar），彻底不再走 python `oracledb`，避免 Oracle 11g 在无 Oracle 客户端环境下连接失败；监控深采逻辑 `_collect_oracle()` 原样复用（插件 `JdbcConnectionWrapper` 为 DB-API 2.0 兼容）
- **jdbc_url 全链路打通**：前端添加数据源 / 巡检表单新增 `jdbc_url` 输入框；后端测试连接与保存路由补齐 `jdbc_url` 透传；`DatabaseInstance` 新增 `jdbc_url` 字段并落库；插件 `get_connection()` / `test_connection()` 支持完整 JDBC URL（EZConnect / TNS 描述符 / TCPS 原样直连）
- **默认端口修复**：`oracle_jdbc` 插件默认端口由误用的 3306 修正为 1521（plugin.json + api_v1 映射），默认用户 system
- **文案修正**：服务名 / SID 输入框占位提示由"留空则使用 SID"改为"填写服务名或 SID"

## v2.10.0 (2026-07-07)
- 新增「实时监控采集器」：采集器随 Web 进程启动，基于 APScheduler 每 30s 采集一次
- 通用探针：对所有数据库类型做 TCP 连通探测，输出可用性 + 响应延迟
- 深采指标：MySQL/TiDB、PostgreSQL/PG/Kingbase、Oracle、达梦 DM8、SQL Server 采集连接数、QPS/TPS、复制延迟等；计数器型指标自动差分算速率
- 实时推送：通过 flask-socketio 的 `metrics` 事件（room=monitor）推流，前端「实时监控」区 ECharts 实时刷新
- 存储：新增 `metrics_snapshot` 时序表（SQLite），按实例环形裁剪最近 2000 个快照
- 健壮性：连接超时 3s、单实例连续失败断路器退避、单指标采集失败不影响整体循环

### 🐛 修复 (2026-07-08)

- **采集器连接修复**：修复 `mask_password=True` 导致采集器用脱敏密码（`****`）连不上库的问题，改为 `False` 使用真实密码
- **SQL Server / Oracle (JDBC) 深采**：补充 pyodbc 连接分支、新增 `_collect_sqlserver`（会话状态、性能计数器、IO 统计），SQL Server 现在可采集连接数 / 吞吐 / 延迟等深采指标；Oracle (JDBC) 深采分支连通
- **首页监控图表**：
  - `multi()` 扫描全部历史快照键名（不再只看首快照），修复切换实例后吞吐/连接数图表为空
  - 时间轴只显示 `HH:mm`，图例置顶滚动避免与坐标轴重叠
  - 合并 resize 监听器并加防抖 + `requestAnimationFrame`，修复窗口缩放后布局错乱
  - 修复 `innerHTML` 覆盖 canvas 导致切实例失效，改用 ECharts `title` + 污染检测自动重建容器
  - `setOption` 使用 `notMerge:true`，避免切换实例残留旧数据
- **非深采实例空图优化**：不支持深采（或深采临时失败）的实例，原空白图表改为展示「端口可用性」时间线（可达/不可达）与「连通性诊断」仪表盘（可用率 + 真实失败原因），页面不再留白

## v2.9.0 (2026-07-07)

### 🚀 可视化大屏升级（健康态势大屏）

#### ✨ 新增功能
- **健康态势大屏（ECharts 真实数据）**：首页新增「🩺 健康态势大屏」，引入 ECharts 5.5.1，四张真实数据图表
  - 综合健康评分仪表盘（global health score）
  - 风险等级分布环图（critical / high / medium / low / healthy）
  - 健康评分趋势线（近 30 天，来自 `instance_trend` 真实聚合）
  - 实例健康矩阵（各实例最新巡检，按风险等级着色）
- 首页「健康评分」卡片简化为紧凑摘要（分数 + 等级 + 风险标签 + 实例数），与下方大屏主视觉分工、去重
- 主题色自适应：图表颜色读取 CSS 变量，自动适配深/浅色主题；ECharts 未加载时优雅降级提示

#### 🔧 后端
- `/api/pro/dashboard` 移除假数据（随机分类模拟），改为返回真实趋势（`trend`）与实例矩阵（`instances`）

#### 📝 工程
- 版本升级至 v2.9.0

---

## v2.8.2 (2026-07-07)

### 🚀 DM8 离线存储检查增强

#### ✨ 新增功能
- **数据块损坏分析（零侵权）**：基于通用二进制信号识别可疑坏块——全零页（ZERO_PAGE）、整页单一字节异常填充（CONSTANT_FILL）、文件末页不足页大小（TRUNCATED）；不读取任何 DM8 页头私有偏移，规避 GPL 协议风险
  - 坏块自动归属表空间（复用 dm.ctl 解析结果）
  - 输出损坏页清单：数据文件、物理页号、文件偏移、损坏类型、所属表空间
  - 损坏率统计（全零 / 异常填充 / 截断占比）
- **报告落盘 reports 目录**：DM8 离线检查 Word 报告生成至 `reports/`，纳入统一报告列表管理
- **Web UI 查看坏块**：结果页新增「数据块损坏」标签页，展示坏块统计卡片与清单表

#### 📝 文档
- 中英文 README 新增 DM8 离线存储检查功能说明

---

## v2.8.1 (2026-07-06)

### 🚀 DM8 离线存储检查（新增模块）

#### ✨ 新增功能
- **DM8 离线存储健康检查**：数据库实例无需启动即可检查达梦 DM8 存储健康
  - 本地检查 + 通过 SSH 远程检查（paramiko）
  - 8 步流水线：验证目录 → 发现文件 → 检测页大小 → 分析数据文件 → 解析控制文件 → 交叉校验 → 检查 SYSTEM.DBF → 目录级诊断
  - 独立实现，不使用第三方逆向代码，零协议风险
  - 生成 Word 格式报告（含本机 / SSH 模式及连接信息）

#### 🐛 修复
- 修复侧边栏导航项不显示问题（菜单权限系统隐藏未注册菜单）

---

## v2.8.0 (2026-07-03)

### 🚀 插件体系重构（Phase 1：插件完全独立）

#### ✨ 新增功能
- **插件生命周期管理**：新增 `on_install()` 和 `on_uninstall()` 生命周期方法
  - 插件安装时自动初始化模板、基线、规则引擎等数据
  - 插件卸载时自动清理所有关联数据（模板、基线、规则）
  - 支持插件完全独立，不依赖平台初始化逻辑
- **插件数据独立存储**：
  - 插件自带 `template_data.json`（巡检模板数据）
  - 插件自带 `baseline_data.json`（基线配置数据）
  - 插件自带规则引擎文件（如 `oracle_jdbc.yaml`）
- **插件卸载数据清理**：
  - 支持 `plugin.json` 配置 `cleanup` 字段，指定卸载时清理的数据库类型和数据类型
  - 自动删除插件创建的预置模板（`is_preset=1`，需 `force=True`）
  - 自动删除插件创建的基线配置

#### 🔧 技术改进
- 插件基类（`InspectionPlugin`）新增 `on_install(db_path)` 和 `on_uninstall(db_path)` 方法
- 插件市场（`PluginMarket`）安装/卸载时自动调用生命周期方法
- 插件配置支持 `cleanup` 配置段，定义卸载清理规则

---

### ✨ 新增数据库插件

#### MongoDB 插件
- 支持 MongoDB 4.0+ 数据库连接和巡检
- 基于 PyMongo 驱动
- 提供基础巡检模板（连接状态、数据库状态、慢查询等）

#### Oracle JDBC 插件
- 支持 Oracle 11g/12c/19c/21c+ 实例
- 基于 JDBC (JPype) 连接，数据驱动运行模式
- **完整移植 Oracle 11g 巡检模板**：
  - 21 个巡检章节（数据库概况、实例状态、表空间、内存、进程、锁等待、AWR、备份、安全等）
  - 58 个 SQL 查询
  - 11 条基线配置
  - 完整规则引擎文件（`oracle_jdbc.yaml`）
- 显示名称优化：改为 "Oracle (JDBC)"，避免与原 Oracle 插件混淆

---

### 🐛 修复问题

#### 插件系统
- 修复插件安装后模板和基线数据未创建问题
  - 修复 `sql_templates.json` 格式错误（改为正确数组格式）
  - 修复 `json` 模块未导入问题
  - 修复 `on_install()` 不幂等问题（重复调用不再创建重复数据）
- 修复卸载插件后模板未删除问题
  - 修复 `delete_template()` 默认不删除 `is_preset=1` 模板（传入 `force=True`）
  - 修复卸载时插件实例可能不在内存中的问题（改为读取 `plugin.json` 的 `cleanup` 配置）
- 修复插件显示名称重复问题（Oracle 与原 Oracle 11g 冲突）

#### 数据库
- 修复数据库文件路径问题（根目录出现 `inspection.db`，应为 `data/inspection.db`）
- 更新 `.gitignore`，忽略根目录的 `inspection.db`

---

### 📚 文档和代码质量

#### 文档整理
- 创建 `docs/` 目录，按功能分类存放开发文档：
  - `docs/design/` - 设计文档
  - `docs/release/` - 版本发布记录
  - `docs/plugin/` - 插件开发文档
  - `docs/deploy/` - 部署文档
  - `docs/install/` - 安装文档
- 移动根目录的开发文档（除 `README.md` 和 `CHANGELOG.md`）

#### 代码清理
- 删除临时调试脚本（`__pycache__`、`.pyc` 文件、probe 脚本等）
- 删除无用的临时测试/调试/修复脚本
- 提交 JDBC 驱动文件（`drivers/ojdbc6.jar`、`drivers/ojdbc8.jar`）

---

### 🔧 优化改进
- 插件市场交互优化：安装插件后自动初始化数据，卸载后自动清理数据
- 国际化优化：新增 `oracle_jdbc` 显示名称和描述（`i18n/zh.py`）
- 版本号更新：`version.json` 更新为 `v2.8.0`

---

## v2.6.3 (2026-06-24)

### Phase 1：流式输出 + Markdown 渲染（基础设施）

#### 🐛 修复问题
- 修复 Ollama 流式读取问题（`resp.read(1)` 逐字节读取不可靠 → 改为 `resp.read(4096)` 缓冲读取）
- 修复空 chunk 发送到前端问题（Ollama 中间状态帧 `response: ""` 不再发送）
- 修复 `index.html` 中 7 处 JS 语法错误（正则 `<` `>` 改用 `new RegExp()` 避免 HTML 解析器误判）
- 增加流式 fallback 逻辑：流式返回空内容时，自动用非流式模式重试
- 新增调试日志（`[AI Stream]` 前缀），方便定位前后端问题）

#### ✨ 新增功能
- AI 聊天 Markdown 渲染正常（加粗、代码块、标题、列表、链接、表格、水平分割线）
- SSE 流式输出正常（`start → chunk → done`）
- Thinking... 提示：等待 AI 回复时显示 "💭 Thinking..."
- 思考过程展示：qwen3 模型的 thinking 字段实时推送到前端，可折叠查看

### Phase 2：多轮对话优化（会话历史持久化 + LLM 摘要）

#### ✨ 新增功能
- **会话历史持久化**：聊天历史保存到 `pro.db` 的 `chat_history` 表，Flask 重启不丢失
- **懒加载**：`_get_chat_session()` 优先内存，缺失时从 DB 加载
- **LLM 摘要**：历史超过 20 条时，自动用 LLM 摘要旧消息，节省 token
- **DB 同步**：清空会话时同时删除 DB 记录，保持一致性

#### 🔧 优化改进
- `_add_to_history()` 同时写入内存和 DB，保证一致性
- `_summarize_history_if_needed()` 保留最近 6 条原文 + 摘要，平衡上下文完整性和 token 消耗

### Phase 3：AI 智能意图识别 + 巡检深度集成

#### ✨ 新增功能
- **自动意图分类**：AI 自动识别用户消息是「问答」还是「巡检」，无需手动切换模式
  - 关键词匹配（巡检/检查/诊断/连接数/锁等待/慢查询...）→ 走巡检
  - LLM fallback 分类（关键词未命中时调用 LLM 判断）
- **巡检直接执行**：
  - 解析用户自然语言 → 匹配数据源 → 执行简单查询或启动全库巡检
  - 简单查询（连接数/锁等待/慢查询）：直接返回结果，通过 SSE 展示
  - 全库巡检：启动后台任务，前端轮询进度
  - 多数据源时弹出选择按钮让用户确认
- **SSE 新事件类型**：`inspect_result`（查询结果）、`inspect_start`（任务启动）、`inspect_ask`（需选数据源）

#### 🔧 Markdown 渲染增强
- 新增 `####` 四级标题渲染
- 新增 `---` / `***` / `___` 水平分割线渲染
- 新增 `| col | col |` 表格渲染
- 加粗正则优化（避免误匹配斜体）

---

## v2.6.2 (2026-06-23)

### 插件系统核心功能

#### ✨ 新增功能
- 插件注册表（`plugin_registry.json`）+ 插件元数据（`plugin.json`）
- 插件安装 / 卸载 / 启用 / 禁用 / 配置
- Web UI 插件管理页面（`/plugin-manager`）
- 插件与巡检引擎解耦，支持独立开发和分发

#### 🔧 优化改进
- 插件市场交互（浏览、安装、更新）
- 插件依赖检查和冲突检测

---

## v2.6.1 (2026-06-20)

### AI 聊天基础功能

#### ✨ 新增功能
- AI 聊天侧边栏（可折叠）
- 支持 Ollama 本地 LLM（qwen3 等）
- 支持 OpenAI 兼容的远程 API
- 会话历史（内存，重启丢失）

---

## v2.6.0 (2026-06-18)

### 首个公开版本

#### ✨ 新增功能
- Web UI（Flask + Jinja2 + Bootstrap 5）
- 多数据库支持（MySQL/PostgreSQL/Oracle/SQL Server/TiDB/DM8/GBase 8s 等）
- 巡检模板管理
- SQL 编辑器
- 巡检任务调度
- 报告生成（HTML/PDF）
- 驱动下载和 ODBC 检测
