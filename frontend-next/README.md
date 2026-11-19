# 平台网页前端

此目录是当前唯一的 React 前端。生产入口由项目根目录的 `start_web_next.py` 提供，访问 `/next/`。

```sh
npm ci
npm test
npm run build
```

开发时可执行 `npm run dev`，接口代理见 `vite.config.ts`；后台请使用根目录统一启动器。`dist/` 为运行必需的构建结果。

权益明细、财务、配置与凭证仍调用根目录 `web/` 下的共享模块。它们与此目录组成同一套网站，不能单独删除。业务计算和数据保存由 Python 后台负责。

### 结算页面切换

财务待办、凭证中心和版本记录默认使用 React 页面。要在当前浏览器窗口回到单个旧页面，在 `/next/` 后、`#` 前分别加上 `?react-finance-todo=0`、`?react-finance-documents=0` 或 `?react-finance-versions=0`。多个开关可用 `&` 连接，开关在当前标签页会话内生效，将对应开关设为 `1` 即可恢复 React 页面。
