# 文颜 Markdown 排版器 · md2wechat — Agent Context

> 本文件由 Agent 维护，记录项目架构、决策和进展。

## 📐 排版规范（改动前必读）

**微信公众平台编辑器插件开发规范**
<https://developers.weixin.qq.com/doc/service/guide/product/plugin_spec.html>

公众号编辑器会校验粘贴进去的 HTML。本项目所有「导出 HTML」的改动都必须对照此规范：

| 节 | 要点 |
|---|---|
| §1.3 | `line-height` 不要用会叠字的值 |
| §1.4 / §1.5 | 不内联固定 `width` / `height`（居中不一致、移动端被裁切） |
| **§1.6** | **`text-align` 只接受 `left`/`center`/`right`/`justify`**；`start`/`end` 是逻辑值，各端不一致（**本项目历史主诉 bug**） |
| §1.7 | SVG `<animate>` 的 `begin` 写法 |
| §1.8 | `<pre>` 用法 |
| §3 | **不建议设置任何 `font-family`**，平台默认字体栈已最优 |
| §4.1.1 | 颜色对比度（Dark Mode 可读性） |
| §4.5.2 | 不输出 `!important` |

自检：`python scripts/check_wechat_spec.py out.html --contrast`（退出码 0/1/2）。
完整审计报告：`docs/微信编辑器规范合规-2026-10-12.md`。

### 微信原生样式开关（2026-11-19，默认开）

`state.wxNative` / 工具栏「微信原生样式」按钮，只影响 `copyHtml()` 导出，**不改预览主题**。

- **痛点**：主题代码块/表格粘到公众号能显示，但长行/宽表会被截断拖不动。
- **做法**：`adaptToWechatNative()` 在样式内联 + 伪元素注入之后跑——
  - 代码块 `pre>code` → `section.code-snippet__fix` + `pre.code-snippet__js[data-lang]`
    （`overflow-x:auto` 横滑）；每行一个 `code>span.code-snippet_outer`，行号作为
    **纯文本前缀内联**（`span.code-snippet_line-num`，形如 ` 1 │ `）。
  - 🔴 **禁用任何双列布局（2026-11-26 两次实测）**：微信剥 `display:flex`，
    什么值得买连 `float` / `width` / `list-style` 一并剥掉（表现为 bullet 圆点 + 数字飘右 +
    代码掉到下方）。唯一稳的是**单列 + 行号内联**：行号与代码同处一个文本节点，
    CSS 全剥也不会分离；行号 span 的淡色只是渐进增强，被剥则变同色、文本仍在原位。
    取代码文本前先剔除主题伪元素 span（`.pseudo-before/.pseudo-after`），否则 cli 等主题的
    终端提示符会混进首行。
  - 表格 `.table-wrap` → `overflow-x:auto` + `min-width`（按列数估算，上限 900px）。
  - 两者都加 **`data-ignore-width`** —— 这是 §1.4.4 明确认可的「横向滚动容器」豁免，
    自检脚本第 122 行已支持。白名单 `WX_ALLOWED_ATTRS` 已放行该属性与 `data-lang`。
  - 🔴 **表格的 `<table>` 自身也必须加 `data-ignore-width`（11-19 官方 CLI 实测）**：只加在
    父 `.table-wrap` 时，微信仍报「第 32 段 / 存在溢出问题」。官方引擎 `width.js` 对 table
    走专门分支（收集 thead th），布局实测阶段按 violationId 取克隆节点，`closest()` 到父
    section 的豁免链会断。**验收必须跑官方 CLI，不能只靠本仓 `check_wechat_spec.py`。**
- **配色（11-19 用户拍板改为全原生）**：代码块/表格**不再继承主题配色**，统一用公众号原生观感——
  - 代码块：底 `#f7f7f7`（= 官方 `rgba(0,0,0,.03)` 叠文章白底的计算值）、边 `#f0f0f0`、字 `#333`、
    行号 `rgba(0,0,0,.15)`（官方淡化值，官方 CLI 放行）、14px 等宽字体、行高 26px。
  - 表格：无官方组件，用通用朴素样式——表头 `#f7f7f7` 底、单元格白底、`#333` 字、`1px solid #dfdfdf` 边。
  - 🔴 底色必须用**实色**不能用半透明：`rgba(0,0,0,.03)`/transparent 在深色主题下会透出深色父容器，
    配 `#333` 深字 → 深底深字不可读。实色是微信文章白底环境下的等效结果。
  - 只覆盖配色类声明，保留主题给的 padding / font-size / text-align 布局属性。
  - `check_wechat_spec.py` 的 ContrastWalker 已对 `code-snippet__line-index` 子树放行对比度（与官方口径对齐）。
- **验收**：`export_all.mjs` 第 6 参 `native=0` 可关开关导主题原样，与改前字节一致 → 改动隔离可证。
  `compare_preview_export.mjs` 遇到元素数变化会跳过该项，原生结构不会造成误报。
  实测（375px 窄屏 + 超长样稿）：开关开时 code `scrollWidth 1886 > client 333`、
  table `900 > 375` 均可横滑；关时 `overflow:hidden` 且 scrollWidth≈clientWidth（截断）。
  规范自检开/关同为 1 项既有违规（主题装饰色），无新增。

## 🔀 提交约定（用户 2026-10-12 定）

- 🔴 **改动后不要自行提交** —— 先**提醒用户确认**；用户确认后才提交并推送到 Gitea。
- 推送用 `python scripts/commit_and_push.py -m "提交说明"`：
  读 `D:/aiwork/services/credentials.env` 的 `GITEA_TOKEN`，走 `http.extraheader`
  （**token 不落盘到 `.git/config`**），网络操作前**剔除代理变量**，多通道自动回退。
- 不带 `-m` = 预览模式，只列出待提交改动，不写任何东西。

## 项目定位

微信公众号 Markdown 排版工具。核心能力：Markdown → 带主题样式的 HTML → 复制到微信公众号编辑器。
**同一份源码同时支持「Windows 桌面端」与「Docker 容器」两种运行方式。**

## 架构决策

### 前后端分离

- `frontend/`：纯前端，唯一外部依赖 marked.js CDN
- `backend/`：Flask API 服务，提供 Markdown 解析、主题 CSS 文件服务
- `scripts/`：本地脚本（html2png.mjs 截图、规范自检、提交推送、主题批量验收）

### 两种使用模式（2026-10-12 合并为单仓库）

1. **Windows 桌面端**：双击 `文颜排版器.bat`（托盘）或运行 `run.bat`，默认端口 **18888**
2. **Docker 容器**：`docker compose up -d`，容器内监听 **8080**，映射到宿主 `18888:8080`

> ⚠️ 独立版 `standalone.html` **已于 2026-10-12 弃用并删除**（用户决定，避免双入口歧义）。
> `frontend/index.html` 是**唯一**前端交付物。

### 单仓库的由来（2026-10-12）

原先拆成 `wenyan-editor-win` / `wenyan-editor-docker` 两个仓库，靠脚本
`sync_docker_from_win.py` 手工同步。实测两仓库**约 95% 的文件完全相同**，
真正有差异的只有 6 个文件（`backend/app.py` 的 2 个值 + `Dockerfile` +
`docker-compose.yml` + 3 个文档）。手工同步**没有任何东西会拦截漂移**，已合并为单仓库。

合并时做的 3 处收敛（**容器运行时行为零变化**）：

| 项 | 处理 |
|---|---|
| `Dockerfile` / `docker-compose.yml` | 原 win 侧的是「WSL 版」遗留物（自带文档标注「旧版，可忽略」），已删除；统一用薄容器版 |
| `backend/app.py` | 端口仍默认 18888（桌面端），容器靠 compose 传 `PORT=8080` 覆盖；playwright 路径改为**自动探测** |
| `.dockerignore` | 新增 —— 挡掉 `.venv`（5.4 MB）、`*.bak`、桌面端启动器等，避免污染构建上下文 |

### 容器（薄镜像）

- 镜像名 **写死在 workflow 里**（`IMAGE_NAME: liumeixin/designgeek-md2wechat`），
  不用 `${{ github.repository }}` —— 这样仓库改名后镜像名保持稳定，下游无需跟着改。
- 镜像只打包 `backend/` + `frontend/`；`frontend/`、`backend/` 以**只读卷**挂载，
  `wenyan-data/` 为读写卷。**改主题 CSS 不需要重建镜像。**
- 🔴 `scripts/` **刻意不打进镜像也不挂载** —— `backend/app.py` 里 playwright 路径
  会自动回落到容器内置路径 `/opt/data/scripts_node/pw_runtime/html2png.mjs`。
  **不要**给镜像加 `COPY scripts/` 或给 compose 加 `./scripts` 挂载，否则容器内会
  去找一个没有 Playwright 的本地脚本。

### 截图 API

使用 Playwright + Chromium：
- 脚本：`scripts/html2png.mjs`
- Chromium 路径：自动检测（支持环境变量 `CHROME_PATH` 覆盖）
- 用法：`node scripts/html2png.mjs input.html output.png [width] [height]`

## 文件说明

| 文件 | 用途 |
|------|------|
| `frontend/index.html` | 编辑器主页面（Flask 模板）——**唯一**前端交付物 |
| `frontend/themes.json` | 59 个主题的完整 CSS（15 个主题的**真源**，见下） |
| `frontend/dimensions.json` | 18 个维度的混搭 CSS 片段 |
| `frontend/build.py` | 从 CSS 源文件构建 JSON（输出 `indent=2`，幂等） |
| `backend/app.py` | Flask 服务（API + 前端托管），桌面端/容器共用 |
| `backend/markdown_parser.py` | 正则 Markdown 解析器 |
| `backend/static/css/themes/` | 59 个主题 CSS 文件（其中 44 个是**真源**，见下） |
| `scripts/html2png.mjs` | Playwright 截图脚本（桌面端） |
| `scripts/export_all.mjs` | 一次启动批量导出全部/指定前缀主题的真实复制产物（改主题后必跑）；第 6 参 `native=0` 可关微信原生样式做保真对照 |
| `scripts/compare_preview_export.mjs` | 校验「导出 == 预览」：逐元素比对计算样式，实质差异非 0 时退出码 1（元素数不同会跳过该项，**不会**因原生适配的结构变化误报） |
| `scripts/_pw.mjs` | 上面两个脚本共用的 Playwright 启动/Chromium 探测 helper |
| `scripts/check_wechat_spec.py` | 产出 HTML 的微信规范静态自检（§1.3–§1.6/§3/§4.1.1/§4.5.2）。⚠️ 静态自检不覆盖真实布局测量（width 溢出/居中差异），**width 类问题必须另跑微信官方 CLI** |
| 微信官方 CLI `verify-article-structure`（npm 公网包） | 真实浏览器布局检测，与公众号编辑器「内容结构检测」同源。`PUPPETEER_SKIP_DOWNLOAD=1 npm i verify-article-structure` + `PUPPETEER_EXECUTABLE_PATH=<chrome> node_modules/.bin/verify-article-structure check <file.html> --json`；`isValid:false` 即会被公众号拦。本地临时安装目录 `D:/aiwork/scripts/_out/wxverify`（非交付物） |
| `scripts/commit_and_push.py` | 提交并推送到 Gitea（多通道回退，token 不落盘） |
| `Dockerfile` | 薄容器定义 |
| `docker-compose.yml` | 容器编排（`image:` + `build:` 同时提供，可拉可建） |
| `.dockerignore` | 构建上下文排除规则 |
| `文颜排版器.bat` / `.vbs` | 双击启动脚本（托盘、静默） |
| `run.bat` | 命令行启动脚本（前台） |
| `start.vbs` / `install-autostart.bat` / `uninstall-autostart.bat` | 开机自启（`schtasks`，需管理员） |
| `tray.py` | 系统托盘程序 |
| `requirements.txt` | Python 依赖 |

> ⚠️ **主题「双源」陷阱**：`frontend/themes.json` 与 `backend/static/css/themes/*.css`
> 谁是权威取决于主题——
> **15 个主题**（claude/cli/color-pop/cyber/default/fireworks/girl-pink/grass/lavender-purple/
> macarons/newyear/parrotalk/purple-yellow-pop/sunrise/winter）的 CSS 是 `--wy-*` 占位文件，
> **themes.json 才是真源**；
> **4 个主题**（dark-green/notebook-blue/notebook-purple/ugreen）、
> **5 套 `wedraft-*`**、**35 套 `zt-*`**（共 44 套）的 CSS 是真文件，
> **CSS 才是真源**，`build.py` 会用 CSS 覆盖 themes.json。
> 改配色前先确认，否则会被 `build.py` 冲掉。
> 详见 `docs/微信编辑器规范合规-2026-10-12.md` §七.5。
> （原第 5 个 `grass-nobg` 是零样式坏主题，已于 2026-10-12 删除。）

## 变更日志

### 2026-12-01：绿联社区图片预传（上传链路已实测跑通，待提交）
- 目标：论坛开了 `downremoteimg`，外链 `[img]` 被抓成附件却不换标签 → 正文丢图。
  先调论坛上传接口拿 `aid`，BBCode 改输出 `[attachimg]aid[/attachimg]`。
- 🔴 **凭据落点（容器版）**：`/volume1/docker/designgeek-md2wechat/wenyan-data/ugreen.env`
  → 容器内 `/app/data/ugreen.env`，权限 `0600`。该目录是 NAS 上 compose 项目的可写卷，
  **不在 git 仓库内**（仓库是 `/volume1/docker/ai/repos/designgeek-md2wechat`），
  也不进镜像；不经过 CodeBuddy，编辑器后端自己读。`.gitignore` 补 `wenyan-data/` 作防御。
  键：`UGREEN_COOKIE` / `UGREEN_FID` / `UGREEN_UA` / `UGREEN_UPLOAD_URL` / `UGREEN_UPLOAD_FIELDS`。
  改值即时生效（每次请求重读文件），无需重启容器。
- 🔴 **上传协议（2026-12-01 真实抓包 + 探针实测，别照抄通用 swfupload 教程）**：
  - 端点 `POST https://club.ugnas.com/misc.php?mod=swfupload&action=swfupload&operation=upload&fid={fid}`；
    **与页面 `imageUpload` 配置里的 `operation=pasteimage` 不是同一个**，别混用。
  - multipart 字段：`uid` / `hash` / `type=image` / `posttime` / `filetype` / `size` / `Filedata`。
    `filetype` 是 **MIME**（`image/png`）不是扩展名；`size` 是文件字节数。
    **没有 formhash 字段**，但 formhash 仍用来判断登录态。
  - 动态字段来自发帖页：`formhash`(8 hex) 与 `posttime`(10 位) 是 hidden input，
    `uid` 在 JS 变量 `discuz_uid`，`hash`(32 hex) 同时在 hidden input 和 WebUploader 配置里。
    每次上传前重新 GET 发帖页解析；`hash` 跨请求稳定，`posttime` 每次页面秒级变化、
    与 hash 无绑定。只认一种 HTML 形态会拿到空值，故 `_ugreen_hidden()` 用多套正则兜底。
  - 上传响应是**纯文本 aid**（实测返回 `15395`），不是 JSON；解析优先纯数字。
  - Cookie 不绑出口 IP（桌面端与用户浏览器出口不同仍成功）；SLB 的 `SERVERID` 会刷新，
    必须靠 `UgreenSession` 按名合并 `Set-Cookie`。
  - 端点/字段仍留在 `ugreen.env` 里作配置项，论坛改版时只改 env 不动代码。
- `backend/app.py`：`_load_ugreen_env()` + `UgreenSession` + `_ugreen_hidden()` +
  `GET /api/ugreen/status`、`POST /api/ugreen/upload`；token 支持
  `@uid/@hash/@posttime/@formhash/@fid/@filename/@filetype/@mime/@ext/@size/@file`。
  `/api/ugreen/status` 实测三项全 True（configured / logged_in / upload_ready）。
- `frontend/index.html`：新增「预传绿联图片」按钮（Alt+点击清除映射）；
  内存 `ugreenAttachMap` 存 `原图URL → aid`，**不改源 Markdown、不改预览 src**，
  所以「复制 HTML」「绿联 MD」完全不受影响；`buildUgreenBBCode` 的 img 分支查表，
  查不到就回退 `[img]`；串行上传 + 800ms 间隔 + 单图失败不整篇中断。
- ⚠️ **唯一未验证项**：预传附件是 `pid=0` 的「未使用」状态。Discuz 靠提交时扫描正文里的
  `[attachimg]` 标签做 `convertunusedattach` 绑定，但 **BBCode 纯文本模式粘贴能否触发**
  必须真实发一帖实测；不行就退到「发帖页附件列表逐张点使用」。
  另：探针已产生两个无主附件（用户抓包 `15394`、自动探针 `15395`），论坛会定期清理。
- ⚠️ 部署：前端刷新即生效，`backend/app.py` 改动需**重启容器**（Python 进程已加载模块）。
  NAS 侧代码副本归 CodeBuddy 维护（只拉不推），须走 Gitea 同步。
- ⚠️ 未提交，等用户确认（按下方提交约定）。

### 2026-11-24：绿联社区一键复制（BBCode + MD）
- 新增工具栏两个按钮（在 `copyHtml` 之后）：
  - `buildUgreenBBCode` / `copyUgreenBBCode`（「绿联 BBCode」）—— 把预览 DOM 转成 Discuz BBCode，
    **保留颜色/字号/对齐/加粗/表格等主题样式**，粘到绿联发帖的 BBCode 模式。
  - `copyUgreenMarkdown`（「绿联 MD」）—— 复制原始 Markdown 源码，粘到 Markdown 模式。
- 🔴 **方向修正（用户 2026-11-24 提醒）**：初版误做成「绿联兼容 HTML + MD 双格式」，是错的。
  探针确认绿联发帖底层存 **BBCode**（`forum_post.js:65` `html2bbcode(getEditorContents())`），
  另装 `MarkdownToastEditor.syncAll()` 提供 Markdown 模式 —— **两种模式都不收内联样式 HTML**，
  这才是「公众号格式粘过去全变」的根因。BBCode 能带 `[color][size][align][table]`，是唯一能保住
  样式的路径。已整体重写为 BBCode 方案，`buildUgreenHtml` 已删除。
- 转换规则：`getComputedStyle` 读主题计算样式，以 `#wenyan` 为基准只输出「与基准不同」的声明
  （字号→`[size=Npx]`、颜色→`[color=#hex]`、加粗/斜体/下划线/删除线、块级→`[align=center|right]`）；
  语义标签（strong/em/u/del）做兜底映射防 jsdom/浏览器解析缺失；h1-6→`[size]+[b]`、列表→`[list]/[list=1]+[*]`、
  表格→`[table][tr][td]`、引用→`[quote]`、pre→`[code]`、hr/a/img→`[hr]/[url]/[img]`；
  行内 code（`` ` ``）→ `[backcolor=#EEF4EE][color=#12803A]...[/color][/backcolor]`（浅绿底深绿字，取 ugreen 主题
  行内代码配色；2026-11-24 初版为浅红底深红字，**2026-11-30 用户改回绿**）；表格：首行 `[b]` 加粗 + 每个单元格文字左右各 `&nbsp;&nbsp;`
  （普通空格在渲染 HTML 里会折叠，起不到拉开列距的作用，必须用 nbsp）——均用户实测后要求；
  丢弃图片占位框，文本里的 `[` 转 `&#91;`。
- 🔴 **图片（用户实测确认）**：绿联开了 `downremoteimg`，把正文外链图抓成论坛附件，但没把 `[img]外链[/img]`
  换成 `[attachimg]aid[/attachimg]`，附件就挂在"未被使用"列表。用户决定**手动插图**，所以 BBCode 里的
  `[img]...[/img]` 段建议贴之前删掉。`pasteWord`（editor.js:419）粘贴 HTML 时会 `replace(/<img[^>]*>/gi,"")`
  删光图片 —— 这是复制 HTML 丢图的根因。
- 🔴 **表格线改不了黑**：绿联帖子 CSS 写死 `.t_table{border:1px solid #E3EDF5}` / `.t_table td{...#E3EDF5}`
  （style_3_forum_viewthread.css），线很浅所以"看着没有但实际有"。`[table]` BBCode 只支持宽度+背景色两个参数，
  **没有边框颜色语法**，非宽度问题，复制格式侧无解，需绿联后台改 CSS。
- 验证：`node --check` 通过；jsdom 跑带样式样本，15 项 BBCode 映射 + 行内代码转换全 PASS。本环境无浏览器、
  发帖页需登录，未做真实站点粘贴实测 —— 用户用一次即可确认。
- ⚠️ 未提交，等用户确认（按下方提交约定）。

### 2026-10-12（傍晚）：合并为单仓库 `designgeek-md2wechat`

- 仓库由 `wenyan-editor-win` + `wenyan-editor-docker` 合并为单仓库
  **`designgeek-md2wechat`**，镜像名同步为 `ghcr.io/liumeixin/designgeek-md2wechat`。
- 删除 win 侧的 WSL 遗留 `Dockerfile` / `docker-compose.yml`，改用薄容器版。
- `backend/app.py`：playwright 路径改自动探测（桌面端/容器共用一份）。
- 新增 `.dockerignore`；`.gitignore` 补 `.venv/`。
- 修正 `文颜排版器.bat`：原指向已退役的 Hermes venv 路径（**文件已不存在，启动器是坏的**），
  改为优先用仓库 `.venv`、回落到系统 `python`。
- 补 `requirements.txt` 缺失的托盘依赖（`pystray` / `pillow`）——
  原文件只有 `flask`，这正是旧 `.bat` 要去借 Hermes venv 的原因。
- 删除 `scripts/sync_docker_from_win.py`（合并后不再需要）。
- 删除历史备份 `frontend/themes.json.bak`、`frontend/index.html.bak.202607051732`。
- 新增 `scripts/commit_and_push.py`。
- 旧仓库 `wenyan-editor-docker` 已删除。

### 2026-10-12（下午）：删除 standalone 与坏主题

- **删除 `standalone.html`**（及生成脚本 `frontend/build-static.py`）：双入口易引起歧义，
  用户决定弃用，只保留 `frontend/index.html` 单入口。
- **删除坏主题 `grass-nobg`**：其 CSS 与 themes.json 条目只有 `--wy-*` 变量、
  无任何实际样式，渲染为裸排版。已从 `backend/static/css/themes/`、
  `build.py` 显示名表、`themes.json`/`dimensions.json`/`manifest.json` 全部移除。
  主题总数 **20 → 19**，真源主题 **5 → 4**。

### 2026-10-12（上午）：微信编辑器规范合规 + docker 同步

按[微信公众平台编辑器插件开发规范](https://developers.weixin.qq.com/doc/service/guide/product/plugin_spec.html)
做了一轮合规改造（用户主诉：公众号提示「文字对齐属性使用了非标准值」）：

- **§1.6 text-align**：`copyHtml()` 新增 `cleanValue()` 归一化，
  `start→left` / `end→right` / `match-parent→left`，只放行 `left/center/right/justify`。
  导出 HTML 里 `text-align:start` **666 → 0**（根因：`getComputedStyle()` 对未设对齐的
  元素返回初始值 `start`）。
- **§3 font-family**：正文一律不内联字体族（仅保留 `code/pre` 等宽例外）。
- **§1.4/§1.5**：不再内联固定 `width`/`height`；**§4.5.2**：不输出 `!important`。
- **§4.1.1 颜色对比度**：修 8 处（grass/color-pop 正文强调色 + macarons/grass/girl-pink/
  winter 序号徽章 + ugreen 强调绿），见报告 §六。
- **修既有严重缺陷**：`injectPseudoElements()` 的 `url()` 提取正则会把
  `content: url(data:image/svg+xml,…)` 的整条 URI 当正文文字输出（187 处 → 0）。
- **构建**：`build.py` 输出改 `indent=2`（幂等）；补 `notebook-purple` 主题（原缺 CSS 源）。
- **新增**：`scripts/check_wechat_spec.py`（规范自检）。

详见 `docs/微信编辑器规范合规-2026-10-12.md`。

### 2026-07-15：Windows 改造

- 从 WSL 环境迁移到 Windows 本地运行
- 修改 `scripts/html2png.mjs`，自动检测 Chromium 路径（兼容 Windows/Linux/Mac）
- 修改 `文颜排版器.bat`，去掉 WSL 调用，直接运行本地 Python
- 新增 `run.bat` 命令行启动脚本
- 新增自动依赖检查（首次运行自动安装 Flask、Playwright）
- 更新 README.md 和 Agent.md
- 删除 WSL 专用脚本（install.sh、uninstall.sh）
