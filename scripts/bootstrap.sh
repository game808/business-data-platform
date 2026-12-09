#!/bin/zsh
# 首次运行准备：安装前端依赖并构建 dist/（构建产物不进版本库）。
set -e
cd "$(dirname "$0")/.." || exit 1

if command -v npm >/dev/null 2>&1; then
  PM=npm
elif command -v pnpm >/dev/null 2>&1; then
  PM=pnpm
else
  echo "未找到 npm 或 pnpm：请先安装 Node.js 20+（自带 npm）后重新运行本脚本。" >&2
  exit 1
fi

cd frontend-next
if [ ! -d node_modules ]; then
  echo "· 使用 $PM 安装前端依赖（首次约 1–2 分钟）…"
  "$PM" install
fi
echo "· 构建前端…"
if [ "$PM" = "npm" ]; then npm run build; else pnpm run build; fi
cd ..
echo "完成：现在可以运行 python3 -B start_web_next.py 启动平台。"
