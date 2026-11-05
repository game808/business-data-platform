# -*- mode: python ; coding: utf-8 -*-
"""业务数据分析平台 macOS 桌面版打包配置。

在项目根目录用打包虚拟环境运行：
    ../.packenv/bin/python -m PyInstaller DataPlatform.spec --noconfirm
产物：dist/数据分析平台.app
"""
import os
import sys
from pathlib import Path

macos = sys.platform == "darwin"

block_cipher = None
project_root = os.path.abspath(SPECPATH)

# 全部本地业务模块（显式收集，避免函数内/条件 import 被漏）
hiddenimports = [
    'app_paths',
    'app',
    'storage',
    'dashboards',
    'settlement',
    'analytics',
    'ai_analysis',
    'business_rules',
    'configuration',
    'configuration_store',
    'rights_penalties',
    'business_inputs',
    'channel_filter',
    'channel_allocation',
    'rights_retention',
    'refund_sync',
    'web_security',
    'xlsx_export',
    'statement_export',
    'voucher_recognition',
    'dashboard_cache',
    # pywebview 的 macOS 后端（系统 WebKit/WKWebView）
]

hiddenimports += ['webview.platforms.cocoa', 'objc'] if macos else ['webview.platforms.winforms', 'webview.platforms.edgechromium', 'clr']

# 只读资源（相对 sys._MEIPASS 保持与源码一致的布局）
datas = [
    ('web', 'web'),
    ('business_rules.json', '.'),
    ('channel_whitelist.json', '.'),
    ('statement-template.xlsx', '.'),
    ('voucher_ocr.swift', '.'),
]

a = Analysis(
    ['desktop.py'],
    pathex=[project_root],
    binaries=[(str(Path(project_root) / 'build' / 'native' / 'voucher_ocr'), '.')] if macos and (Path(project_root) / 'build' / 'native' / 'voucher_ocr').is_file() else [],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'tests'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='DataPlatform',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity='-' if macos else None,
    icon='app.icns' if macos else ('app.ico' if Path('app.ico').exists() else None),
    contents_directory='.',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='DataPlatform',
)

if macos:
    app = BUNDLE(
        coll,
        name='数据分析平台.app',
        icon='app.icns',
        bundle_identifier='com.zhonghengjia.dataplatform',
        short_version='1.0.0',
        version='1.0.0',
        info_plist={
            'CFBundleDisplayName': '数据分析平台',
            'NSHighResolutionCapable': True,
            'LSMinimumSystemVersion': '11.0',
            'NSHumanReadableCopyright': '四川中恒佳科技有限公司',
        },
    )
