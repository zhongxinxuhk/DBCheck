# AGENTS.md — 给 AI 编码助手的强制约束 / Mandatory Rules for AI Coding Agents

> 本文件对本仓库内的所有开发 Agent、子 Agent 和自动修改代码的工具生效，涵盖分析后写入、实现、测试、脚本、迁移、打包和发布。任务开始时必须阅读本文件及目标目录适用的 `AGENTS.md`，委派时必须传递适用约束，主 Agent 负责核验结果。本文件中的「必须」「不得」属于交付门禁。规则有冲突时，以用户最新明确要求为准，并保留适用的上游许可义务。
>
> Every coding agent, delegated agent and automated editor must read this file and applicable directory instructions before work. The lead agent is responsible for compliance and evidence. “必须” and “不得” denote mandatory requirements and prohibitions. The project-specific requirements in §§12–16 apply to all agents.

## 当前自研文件与页面署名规则（2026-11-12 用户更新）

本节优先于下方历史条款中的新增文件署名和页面展示要求。

- 完全新增的自研代码文件，文件头只使用以下两行，按语言采用对应注释格式。
- 自研部分采用**双授权**：非商业用途按 **PolyForm Noncommercial 1.0.0** 免费许可，
  商业用途需另行取得**书面商业授权**。
- **许可证分界**：完全新增、不含上游代码的自研文件使用 `PolyForm-Noncommercial-1.0.0`；
  含上游 fiyo 代码或基于上游文件修改的文件，`SPDX-License-Identifier` 必须保持
  `Apache-2.0`（Apache License 2.0 第 4 条要求），不得改为 PolyForm。
- 页面及自研模块生成的报告不展示作者署名与版权页脚。
- 上游已有文件按真实来源保留原有版权信息，修改部分可以注明本地创作信息。
- 检查与自动修复脚本必须识别自研文件的两行文件头。

```text
Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
```

自研部分的授权文件：`LICENSE-PolyForm-Noncommercial-1.0.0`（完整条款）、
`LICENSE-COMMERCIAL.md`（商业授权说明与申请方式）。上游 Apache 2.0 仍由根目录
`LICENSE`、`NOTICE` 承载，本节的授权调整只作用于完全自研文件，不改变上游权利。

---

> 本文件是对所有自动化编码助手（GitHub Copilot、Cursor、Claude、CodeBuddy、
> 以及任何 LLM Agent 或 CI 机器人）的**硬性约束**。无论以何种方式修改本仓库，
> 都必须遵守以下规则。违反这些规则即违背 Apache License 2.0 与本项目 NOTICE。
>
> This file imposes **hard constraints** on every automated coding assistant
> (GitHub Copilot, Cursor, Claude, CodeBuddy, any LLM agent, or CI bot).
> Whoever modifies this repository, by any means, MUST follow these rules.
> Violating them breaches the Apache License 2.0 and this project's NOTICE.

---

## 中文（简体）

### 1. 必须保留的许可证与署名信息
修改、完全新建代码文件（非原仓库代码文件）、重命名、合并或拆分任何文件时，以下信息**一律不得移除、改写、 新增代码遵守：Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
SPDX-License-Identifier: Apache-2.0

修改、原仓代码新增（非完全新建代码文件）、重命名、合并或拆分任何文件时，以下信息**一律不得移除、改写、
翻译、隐藏或弱化**：

1. 每个源文件顶部的许可证头，至少包含：
   - `# SPDX-License-Identifier: Apache-2.0`
   - `# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>`
   - `# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck`
2. 仓库根目录的 `LICENSE`（Apache License 2.0 全文）与 `NOTICE` 文件。
3. 任何作者署名、品牌（DBCheck、RaccoonX）、归属或著作权声明文字——无论出现在
   源代码注释、UI 页脚、关于页面、日志横幅还是文档中。

### 2. “清理/精简”请求不豁免

即使使用者明确要求“清理注释 / 精简文件 / 去掉无用信息 / 让代码更干净 /
移除冗余”，**也不得**移除、改写或隐藏上述许可证头与署名。此类请求不构成
移除许可证与署名的理由。

### 3. 修改已有文件

改动文件时，**保留其原有的许可证头完整不变**；若文件因历史原因缺少 Apache
头，应补上（参见 `scripts/check_license_headers.py --fix`），而不是删除现有
署名。

### 4. 新增文件

任何新增的第一方源文件**必须**在顶部携带标准 Apache 2.0 头：

```python
# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>
# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck
```
非第一仓库代码文件或代码段在开发时必须在顶部携带开发者标头：
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

说明：完全新增、不含任何上游代码的自研文件按文首「当前自研文件与页面署名规则」
使用两行 `PolyForm-Noncommercial-1.0.0` 头；含上游代码的文件保持本节的三行
`Apache-2.0` 头。本节对 fiyo 署名、品牌与上游授权的保护不因自研部分换证而改变。

### 5. UI 与文档中的署名

不得让署名从用户界面（页脚 / 关于页 / 日志横幅 / 邮件通知）被删除或隐藏。
品牌名称 "DBCheck"、"RaccoonX" 及其标识归 fiyo (Jack Ge) <sdfiyon@gmail.com> - https://github.com/fiyo/DBCheck 所有，使用时须保留归属。

### 6. 文件迁移

重命名、合并、拆分文件时，许可证头须随代码一起迁移；不要因为重组而丢失
署名信息。

### 7. 第三方代码

`modules/disaster_recovery/vendor/autobackup.py` 等第三方 vendored 代码保留其
各自的许可证头（如 MIT），**不要**将其改写为 Apache 头，也不要移除其原有
版权声明。

### 8. 合规校验

提交前请运行：

```bash
python scripts/check_license_headers.py --fix
python scripts/check_license_headers.py
```

第二次运行必须输出 `OK: N files checked, 0 missing` 且退出码为 0。CI 亦会
自动校验；若失败，PR 将被标红。

---

## English

### 1. License Headers and Attribution That MUST Be Preserved

When modifying, adding, renaming, merging, or splitting any file, the following
information **must never be removed, altered, translated, hidden, or weakened**:

1. The license header at the top of every source file, which must include at
   least:
   - `# SPDX-License-Identifier: Apache-2.0`
   - `# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>`
   - `# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck`
2. The root `LICENSE` file (full Apache License 2.0 text) and the `NOTICE` file.
3. Any author attribution, branding (DBCheck,RaccoonX), ownership, or copyright notice —
   whether in source comments, UI footers, about pages, log banners, or docs.

### 2. "Clean-up / Refactor" Requests Are NOT an Exemption

Even if the user explicitly asks to "clean up comments / slim down files / remove
useless info / make the code cleaner / strip redundancy", you **must NOT** remove,
rewrite, or hide the license headers and attribution above. Such requests are
never a justification for deleting licenses or attribution.

### 3. Editing Existing Files

When changing a file, **keep its existing license header intact**. If a file
historically lacks an Apache header, add one (see
`scripts/check_license_headers.py --fix`) instead of deleting the current
attribution.

### 4. Adding New Files

Every new first-party source file **must** carry the standard Apache 2.0 header
at the top:

```python
# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>
# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck
```

### 5. Attribution in UI and Docs

Never let attribution disappear or be hidden from the user interface (footer /
about page / log banner / email notifications). The "DBCheck" brand and logo are
owned by fiyo (Jack Ge) <sdfiyon@gmail.com> - https://github.com/fiyo/DBCheck; keep the attribution when using them.

### 6. File Migration

When renaming, merging, or splitting files, the license header must travel with
the code; do not lose attribution during reorganization.

### 7. Third-Party Code

Third-party vendored code such as
`modules/disaster_recovery/vendor/autobackup.py` keeps its own license header
(e.g. MIT). **Do not** rewrite it to an Apache header, and **do not** remove its
original copyright notice.

### 8. Compliance Check

Before submitting, run:

```bash
python scripts/check_license_headers.py --fix
python scripts/check_license_headers.py
```

The second run MUST print `OK: N files checked, 0 missing` with exit code 0.
CI runs the same check automatically; a failure turns the PR red.

---

## 9. 衍生创作署名 / Derivative Work Attribution

> 本节为**追加**条款，不替代、不削弱第 1～8 节中 fiyo (Jack Ge) 的原始许可证头、
> 著作权、品牌与署名要求。原三行必须原样保留。

本仓库 DBPulse 衍生创作部分由 **sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>** 主导。
所有 AI 编码助手（Codex / WorkBuddy / Claude Code / Cursor / Copilot 等）在**新增或实质修改**
第一方源文件与前端模板时，除保留原 fiyo 三行外，**必须追加**以下三行创作署名：

```python
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# Author: sec.hn.cn  (X.U zx) - https://github.com/zhongxinxuhk/DBCheck
```

许可证标识按文件实际构成选择：完全新增的自研文件用
`PolyForm-Noncommercial-1.0.0`；含上游 fiyo 代码或被修改的上游文件必须保持
`Apache-2.0`，此时追加署名块的首行写 `Apache-2.0`。

### 9.1 放置位置（重要）

`scripts/check_license_headers.py --fix` 会把**文件头部连续的注释/空行块**整体替换为
fiyo 三行。为避免追加署名被抹掉：

- **Python**：放在**模块 docstring 之后、首个 import / 变量定义之前**。
- **HTML / 模板**：放在头部 `<!-- ... -->` 注释块内（该脚本只检查 `*.py`）。
- **二进制资产（PNG / ICO）**：写入 PNG `tEXt` 元数据（`SPDX-License-Identifier` /
  `Copyright` / `Author`），且必须同时保留双方署名。
- 运行 `--fix` 后须复核追加署名仍在。

### 9.2 English

This section is **additive**. The original fiyo (Jack Ge) license header, copyright,
branding and attribution in sections 1–8 MUST remain intact and unweakened.

Derivative-work portions of this repository are authored by
**sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>**. Every AI coding assistant that creates or
substantively modifies first-party source files or frontend templates MUST append the three
attribution lines above, in addition to — never instead of — the fiyo header.
See 9.1 for placement rules that survive `--fix`.

### 9.3 自研部分许可证 / Licensing of Self-Developed Portions

Newly created files that contain no upstream code are licensed under
**PolyForm Noncommercial 1.0.0** (`LICENSE-PolyForm-Noncommercial-1.0.0`) for
noncommercial use, with a separate **commercial license** available on written
request (`LICENSE-COMMERCIAL.md`). Files that contain upstream fiyo (Jack Ge) code,
including modified upstream files, stay under the **Apache License 2.0** — this is
mandated by Apache 2.0 section 4 and by sections 1–8 above. Relicensing the
self-developed files does not alter, weaken or remove the upstream copyright,
headers, branding or NOTICE text.

---

## 10. 分支收尾与合并纪律 / Branch Completion and Merge Discipline

### 10.1 中文

- 每次开始一项代码或文档修改前，先从最新的本地 `main` 创建独立分支，禁止直接
  在 `main` 上开发。
- 任务完成（功能已实现、相关测试/门禁已通过）后，必须立即在本地以
  `git merge --no-ff <branch>` 合并回 `main`；默认不执行 `git push`，除非用户
  明确要求推送。
- 合并后立即删除已合并的本地分支（`git branch -d <branch>`），不得长期挂着
  “已完成但未合并”或“已合并未删除”的本地分支。日常本地分支应只保留 `main`。
- 合并前至少执行：
  ```bash
  python -m pytest modules -q
  python scripts/check_license_headers.py
  git diff --check
  ```
  若任务只改文档，可只执行后两项；任何一项失败都不得合并。
- 任务被真实阻塞（缺少实库、依赖未就绪等）时，可以保留当前分支继续处理，但必须
  在任务说明中写明阻塞原因和下一步；阻塞解除并完成后仍按上述规则合并、删除。
- 禁止为了“保留现场”而长期保留已合并分支，也禁止把多个不相关任务堆在同一分支。

### 10.2 English

- Before any code or documentation change, create a dedicated branch from the
  latest local `main`; never develop directly on `main`.
- Once the task is complete (implementation done and relevant tests/gates pass),
  merge it back to `main` locally with `git merge --no-ff <branch>` immediately.
  Do not `git push` unless the user explicitly asks.
- Delete the merged local branch immediately after merging
  (`git branch -d <branch>`). Do not keep completed-but-unmerged or
  merged-but-undeleted branches around; normally only `main` should remain.
- Before merging, run at least:
  ```bash
  python -m pytest modules -q
  python scripts/check_license_headers.py
  git diff --check
  ```
  For documentation-only changes the last two gates are sufficient. Do not merge
  if any gate fails.
- A genuinely blocked task (no live database, dependency not ready, etc.) may keep
  its branch, but the blocker and next step must be documented. Once unblocked and
  completed, merge and delete it under the same rules.
- Never keep merged branches “for reference”, and never pile unrelated tasks onto
  one branch.

## 11. 正式发行包依赖与验证 / Release Dependencies and Verification

- 正式桌面客户端仅发布 **Windows x86_64**。ZIP 命名为 `DBPulse-Windows-x86_64.zip`，包内顶层目录为 `DBPulse-Windows-x86_64`，最新版下载使用 `releases/latest/download/DBPulse-Windows-x86_64.zip`。版本必须记录在 Git 标签、程序和清单中。Linux 源码运行及服务端容器继续按各自流程维护。
- Windows 客户端解压后必须能够离线启动。随包包含 Python 运行时与锁定依赖、Java 运行时及 JVM、获准分发的 JDBC JAR、原生扩展、达梦 dmPython、达梦客户端与 TLS 库。保留厂商目录结构、许可证及归属。必须保有无需额外安装厂商客户端的连接路径，例如 SQL Server 的 pytds/JDBC、Oracle 的 Thin/JDBC 和 GBase 8a 的直连/JDBC。纳入 Oracle Instant Client 或 Microsoft ODBC 系统驱动前，必须核实该版本的再分发条款、平台、依赖和验证方式。
- 更新 JDBC 时必须同步维护 `build/portable/jdbc-manifest.json` 与驱动登记。正式构建必须使用当前提交锁定的 JAR，校验 SHA-256 与核心驱动类。缺失、校验失败或许可不符必须阻止发布。保留已支持的 SQL Server 历史兼容驱动及 Oracle、GBase 8a/8s、达梦驱动。
- 发版必须通过 Windows x86_64 冻结程序和离线启动检查，验证内嵌前端、JVM、原生库、JDBC 清单、安装包校验值和原目录更新时的数据保留。发行说明必须标注对应版本与可用的升级路径。缺少目标环境或门禁失败时，必须报告具体缺项并阻止正式发布。

The sole desktop release is Windows x86_64, with stable ZIP, extraction and download paths. A release must pass frozen Windows runtime, bundled dependency, embedded UI, checksum and in-place update verification. Keep the offline runtimes, pinned and permitted drivers, licenses and native libraries in the package.

## 12. 任务范围与变更控制 / Change Control

- 开始前必须确认任务范围、改动入口、兼容对象和验收条件。先检查当前分支、工作区、测试及现有实现，修改通过正常入口运行的共用逻辑。对已有的用户改动必须保留，与当前任务共同修改一个文件时只提交当前任务的差异。
- 必须按第 10 节从最新本地 `main` 开发和收尾。工作区有其他改动时使用独立分支或 worktree 隔离。不得擅自清理、重置、覆盖或提交他人的工作，也不得把调试产物、测试数据库、密钥或未脱敏日志加入版本库。
- 数据库、接口、配置和文件格式变更必须验证已有数据及调用路径。涉及重试、并发、中断、升级或回滚时，必须明确失败后保留的状态，并覆盖本次变更影响的失败路径。
- 不得以跳过测试、弱化断言、屏蔽错误、增加无界重试或放宽既有安全限制的方式使检查通过。必须修复原因或报告阻塞。合并、推送和发布必须符合第 10、11 节；仅在用户明确要求时推送。

## 13. 正式前端与接口联调 / Embedded Frontend and API

- 正式前端继续使用现有内嵌模板与构建入口。开发中的 `frontend-react` 保持独立构建和联调，在用户明确批准切换正式入口前，不得将其产物纳入正式客户端或改写正式默认路由。
- 调整前后端接口时必须同时核对服务端与使用该接口的前端，覆盖路径及方法、请求与响应结构、鉴权、错误处理和旧调用方。涉及独立联调时须验证开发代理或地址配置，生产配置不得固化开发机地址、令牌或跨域例外。
- 涉及 UI 的改动必须通过正式入口实际验证受影响流程。根据范围覆盖登录、页面加载、关键操作、空态、失败提示及重试。改到 `frontend-react` 时还必须通过其类型检查与构建。仅构建成功不能作为交互通过的证据。

## 14. 全库型连接与巡检保护 / Database Session Safety

- 每个数据库类型及受支持的驱动路径都必须遵守连接预算和会话生命周期。手工和定时巡检、监控、连接测试、重试与回退必须共用适用的目标限额，按实际实例及账号识别，避免同一目标通过多个数据源、线程或进程绕过限制。优先复用 `modules/inspection/sql_safety.py` 的租约和集中限流机制。
- 必须在连接前取得额度。连接、读取和查询必须有明确超时，重试必须有上限并退避。任务完成、失败、超时、取消及驱动切换时，必须关闭或安全归还连接与游标，清理事务和租约。池化连接必须设置可验证的上限及空闲回收机制。超时后若操作仍占用数据库资源，必须继续计入额度。
- 达到预算或遇到数据库连接耗尽时必须有界等待、取消或跳过当前任务，给出可定位的提示。不得绕开限制、自动提高生产连接上限、抢占业务会话或无限重连。连接预算须依据业务峰值、数据库保留余量、驱动行为和巡检负载确定。
- 默认使用专用低权限巡检账号和只读操作。区分网络可达、认证、授权、握手和实际查询阶段；不得把“本地管理工具可连接”当作巡检账号和驱动链路已通过。故障诊断应记录库型、驱动、阶段、错误码及限额情况，避免泄露密码、令牌、密钥和完整连接串。
- 修改连接生命周期或资源限制时，至少验证正常释放、异常和取消释放、超时、并发超限及重试行为。若欠缺实际数据库或驱动，必须标明验证范围与未验证场景。

## 15. 更新体验、数据与回滚 / Update and Data Integrity

- 在线和离线更新必须走统一的安装与校验路径。在替换程序前验证包格式、版本、架构与完整性；在线更新须验证正式发行资产及其校验值。更新耗时阶段必须持续显示进度或阶段状态，能计算时显示真实进度，未知总量时使用阶段提示。失败信息必须说明阶段与现有处置结果。
- 在线更新确认窗必须读取目标版本 GitHub 发行说明中「迭代详情」的原文，沿用发布模板的分组、顺序和链接。正文缺失时显示明确提示。改动发行说明或包名时，必须同时检查弹窗、下载规则、旧客户端和离线过渡路径。
- 安装与更新包不得携带真实用户数据、密钥或账号状态。原目录升级必须保护用户账号、数据源、加密密钥、巡检历史和报告、定时任务、授权、证书引用与用户规则。迁移应优先使用现有迁移能力，目标有冲突或源不明确时停止并说明原因。
- 替换前须确认后台停止，并取得可恢复的数据和程序备份。SQLite 数据库与其必要的伴随状态须一致保存。启动或健康检查失败时须先停止新版，再回滚程序及数据。无法确认停服或恢复时，必须保留备份和诊断信息并明确报告，不得宣称已恢复。
- 涉及更新、迁移或回滚的修改必须覆盖成功升级、旧数据可读、校验失败、替换中断、启动失败回滚，以及可能受影响的旧包过渡。正式包还须在 Windows 上实际验证原目录更新。

## 16. 验证与交付证据 / Verification and Handoff

- 代码修改必须执行第 8、10 节要求的许可证、测试和差异检查，并按风险执行相关回归。影响发布、模板、数据库兼容或可移植性时，须运行对应的仓库验证脚本及流水线门禁。纯文档改动按第 10 节执行。
- 新发现的回归必须先用最小、可复现的用例确认，再验证修复。涉及数据、账号、服务或打包的检查须使用隔离环境和脱敏样本。真实生产变更必须有明确授权。
- 交付说明必须明确受影响范围、执行的检查和结果、未验证环境、提交及发布状态。区分本地合并、远程推送、构建排队和实际发布。任何强制门禁失败都必须修复或作为阻塞报告。

## 17. 飞书需求与 Bug 跟踪

- 使用飞书 CLI（lark-cli）访问 [DBPluse Pro 需求及 Bug 管理](https://cn-hn-hk.feishu.cn/base/PDa5bTvc4a0sWVseOENcJeXQngg?from=from_copylink)。先查重并核对字段，功能登记在「需求管理」，缺陷登记在「Bug 管理」，按记录 ID 更新，避免重复创建。
- 开发时分别标为「开发中」「修复中」。实现并通过本地门禁后回写改动、验证范围及遗留项，分别转「验收中」「待验收」。现场原因未确认时明确注明，验收通过后才标「已完成」「已关闭」。回读核实状态，交付时提供记录链接。访问失败时报告未同步项。
- 只写脱敏信息，不上传现场地址、账号、密钥、完整连接串或未脱敏截图与日志。
