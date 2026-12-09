# 经营分析平台

当前项目只维护网页版。首页、四类业务看板、数据导入、历史数据与配置中心由同一个网站提供；权益明细、财务结算与凭证模块由网站内部调用。

## 配置与脱敏

仓库只包含脱敏样例配置：`business_rules.sample.json`、`channel_whitelist.sample.json`。
首次部署时把它们复制为 `business_rules.json`、`channel_whitelist.json` 再按实际情况填写；
这两个真实配置文件已被 `.gitignore` 排除，不会进版本库。程序在缺少真实文件时会回退读取样例。

## 启动

前端源码在 `frontend-next/`，构建产物 `frontend-next/dist/` **不进版本库**，首次运行前需要构建一次：

```sh
cd frontend-next
npm install          # 首次安装依赖
npm run build        # 生成 dist/，启动脚本依赖它
```

首次准备也可以直接运行 `./scripts/bootstrap.sh`（缺少依赖时自动安装并构建）。

构建完成后，双击 `启动网页版.command`，或在项目目录运行：

```sh
python3 -B start_web_next.py
```

默认入口：http://127.0.0.1:8766/next/ 。启动后自动打开浏览器。停止服务使用 Ctrl+C。

```sh
python3 -B start_web_next.py --port 8766 --no-browser
```


之后修改前端源码，重新执行 `npm run build` 即可（`web/` 下的旧看板脚本是静态文件，改完刷新页面就生效，不需要构建）。
服务器入口同样是 `start_web_next.py`，通过 `--host` 和 `--port` 设置监听地址；外网部署需另行配置身份认证、HTTPS 和访问限制。

## 登录与账号权限

首次启动后打开平台，按「创建管理员账号」页面上的路径在本机找到初始化码文件，用文本编辑器打开并复制内容。填写账号和至少 12 个字符的密码后即可登录，初始化码随即失效。初始化需要访问运行平台电脑上的 `127.0.0.1` 页面。

登录后从侧栏打开「账号设置」。管理员可新增、停用账号，调整角色、重设其他账号的密码，或在「权限设置」勾选该账号可访问的板块。所有账号都可修改自己的密码。修改角色或板块权限、停用账号或重设密码时，账号已有会话会失效。

| 角色 | 权限 |
| --- | --- |
| 管理员 | 全部业务功能、配置中心和账号权限管理 |
| 业务操作员 | 看板、退费处理、结算、上传和历史数据管理 |
| 只读用户 | 看板、计算明细和看板摘要导出 |

账号及会话数据库与业务数据库放在同一目录，文件名以 `.auth.sqlite3` 结尾。角色决定可分配权限的上限。四个产品看板可分别授权，首页只展示已授权的看板。结算中心和历史数据包含跨产品资料，拥有各自独立的授权。默认服务使用本机 HTTP。

## 数据与配置

- 默认使用本项目 `data/` 中的 SQLite 数据库。Mac 上若已存在 `~/Library/Application Support/数据分析平台/dashboard.db`，启动器会继续使用该位置，避免切换版本后看不到原有数据。
- 可通过 `DASHBOARD_DATA_DIR` 指定数据目录，或通过 `DASHBOARD_DB` 指定数据库文件。启动时会打印实际数据文件位置。
- 客户经理话费统计全部地市和客户经理，小额话费排除历史记录中仅有指定进货渠道（见渠道白名单配置）的分销商，保留同时存在其他进货渠道的分销商。在配置中心的对应页按完整地市或渠道名称分配负责人，看板支持全部、指定负责人和未分配筛选，导出与计算明细沿用所选负责人。归属按当前配置应用于各统计期间。
- 业务价格、名称映射、负责人归属、调价与计算规则在配置中心维护。已保存的月度核算使用保存时的快照，价格变化后按页面流程重新核算并保存。
- 数据、凭证、备份、真实业务规则与密钥不应提交到代码仓库。备份应同时保留数据库和附件文件。

## 代码目录

| 目录或文件 | 用途 |
| --- | --- |
| `frontend-next/src/` | 当前网页的 React + TypeScript 源码 |
| `frontend-next/dist/` | 网页构建产物，运行时需要；由 `npm run build` 生成，不进版本库 |
| `web/` | 网站使用的权益、结算、配置、凭证和共享样式模块 |
| `start_web_next.py` | 唯一启动入口 |
| `app.py`、`web_next.py` | HTTP 服务与网页路由 |
| `analytics.py`、`dashboards.py` 等 | 业务统计与看板计算 |
| `storage.py`、`settlement*.py` 等 | 数据保存、核算、付款分配及账单 |
| `tests/` | 后台和共享网页模块的回归测试 |

`frontend-next` 是当前前端目录名称，并不代表同时维护另一套旧前端。`web/rights-workspace.html` 等是实际被调用的业务模块，不是备用界面。

## 前端开发

安装 Node.js 后：

```sh
cd frontend-next
npm ci
npm run build
npm test
```

前端使用 React、TypeScript、Vite、TanStack Query/Table、Radix 组件和 Lucide 图标。后台无必需的第三方 Python 依赖；安装 openpyxl 时可使用其读取 Excel，否则使用内置读取器。凭证识别按运行环境提供的识别能力执行。

## 验证

```sh
python3 -B -m unittest discover -s tests -q
```

共享网页脚本另有 `tests/*.cjs` 检查，使用 Node.js 执行；前端测试与类型检查通过 `npm test`、`npm run build` 执行。清理界面代码时应保留业务统计口径及金额精度，避免把仍在嵌入调用的模块当成旧界面删除。

## 无终端启动（Mac）

双击项目里的 `打开数据平台.app`，会后台启动网站并打开浏览器。已经运行时直接打开现有网站，不重复启动服务。可将它拖入 Dock 方便日常使用。

这只是网页版的启动快捷方式，需要与项目目录一起保留；不是独立安装的桌面版。启动异常日志位于 `~/Library/Logs/BusinessDataPlatform/startup.log`。
