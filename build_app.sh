#!/bin/bash
# ============================================================
# 业务数据分析平台 · macOS 桌面版一键打包脚本
#
# 用法：
#   cd data_growth_dashboard
#   bash build_app.sh
#
# 产物：dist/数据分析平台.app
#
# 说明：
#   最后一步必须对整个 .app 做一次统一的 ad-hoc 深度签名。否则打进包里的
#   系统 Python3.framework 保留 Apple 原始签名（有 Team ID），与主程序的
#   ad-hoc 签名（无 Team ID）不一致，从 Finder/双击启动时会因
#   “different Team IDs” 拒绝加载 Python（终端直接运行可执行文件则不会）。
# ============================================================
set -euo pipefail

cd "$(dirname "$0")"
export PYTHONPYCACHEPREFIX="$PWD/build/python-cache"
export PYINSTALLER_CONFIG_DIR="$PWD/build/pyinstaller-cache"

VENV_PY="../.packenv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  VENV_PY="$(command -v python3)"
fi

ARCH="$(uname -m)"
OUT="${BUILD_OUTPUT_DIR:-dist/macos-$ARCH}"
APP="$OUT/数据分析平台.app"

echo "==> 1/3 语法检查（桌面入口）"
"$VENV_PY" -m py_compile desktop.py

echo "==> 2/3 PyInstaller 打包"
mkdir -p build/native
swiftc -target "$ARCH-apple-macosx11.0" -module-cache-path build/swift-cache voucher_ocr.swift -o build/native/voucher_ocr
"$VENV_PY" -m PyInstaller DataPlatform.spec --noconfirm --distpath "$OUT" --workpath "build/macos-$ARCH"

echo "==> 3/3 统一 ad-hoc 深度签名并校验"
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

echo ""
echo "完成 ✅  $APP"
echo "安装时将 .app 拖入 Applications。应用尚未使用 Apple 开发者证书公证。"
