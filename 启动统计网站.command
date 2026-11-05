#!/bin/zsh

APP_DIR=${0:A:h}
cd "$APP_DIR" || exit 1

APP_URL="http://127.0.0.1:8765"
# 每次启动都重载当前代码，避免浏览器连接到仍在运行的旧版本。
OLD_PID=$(/usr/sbin/lsof -tiTCP:8765 -sTCP:LISTEN 2>/dev/null | /usr/bin/head -n 1)
if [[ -n "$OLD_PID" ]]; then
  /bin/kill "$OLD_PID" 2>/dev/null
  /bin/sleep 1
fi

echo "正在启动业务数据分析平台……"
echo "浏览器将自动打开；这个窗口运行期间请不要关闭。"
exec /usr/bin/env python3 app.py
