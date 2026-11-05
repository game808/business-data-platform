"""业务数据分析平台 · macOS 桌面应用入口。

- 后台线程启动内置 HTTP 服务（127.0.0.1 + 随机空闲端口）。
- 主线程用 pywebview 打开原生窗口（系统 WebKit/WKWebView）加载本地页面，不依赖浏览器。
- 数据写入 ~/Library/Application Support/数据分析平台（更新 App 不丢数据），关闭窗口即退出。

仅打包/桌面运行时使用；命令行仍可用 `python3 app.py`。
启动日志写入数据目录 launch.log，便于在无控制台（双击 .app）时排查问题。
"""
from __future__ import annotations

import base64
import binascii
import os
import shutil
import socket
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

import app_paths  # 先初始化资源/数据目录定位，再导入业务模块

APP_TITLE = "业务数据分析平台"
HOST = "127.0.0.1"


class _Tee:
    """同时写入日志文件与原始 stdio（windowed 下原始 stdio 可能为 None）。"""

    def __init__(self, file_handle, original):
        self._file = file_handle
        self._orig = original if original is not None and hasattr(original, "write") else None

    def write(self, data):
        try:
            self._file.write(data)
            self._file.flush()
        except Exception:
            pass
        if self._orig is not None:
            try:
                self._orig.write(data)
            except Exception:
                pass

    def flush(self):
        for stream in (self._file, self._orig):
            try:
                if stream is not None:
                    stream.flush()
            except Exception:
                pass


def _setup_runtime():
    """把 stdout/stderr 落到数据目录 launch.log，避免窗口化启动时静默失败。"""
    try:
        data_dir = app_paths.data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        log_path = data_dir / "launch.log"
        log_fh = open(log_path, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None or not hasattr(sys.stdout, "write"):
            sys.stdout = log_fh
        else:
            sys.stdout = _Tee(log_fh, sys.stdout)
        if sys.stderr is None or not hasattr(sys.stderr, "write"):
            sys.stderr = log_fh
        else:
            sys.stderr = _Tee(log_fh, sys.stderr)

        def _excepthook(exc_type, exc, tb):
            try:
                traceback.print_exception(exc_type, exc, tb)
            except Exception:
                pass

        sys.excepthook = _excepthook
    except Exception:
        pass


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def pick_free_port() -> int:
    """向系统申请一个当前空闲端口，避免固定端口被占用。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def _bootstrap_data() -> None:
    """首次运行：确保数据目录存在；若随 .app 旁提供了初始 dashboard.db 则导入。"""
    data_dir = app_paths.data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "dashboard.db"
    if target.exists():
        return
    candidates = []
    if app_paths.is_frozen():
        exe_dir = Path(sys.executable).resolve().parent  # .../App.app/Contents/MacOS
        if sys.platform == 'darwin':
            bundle = exe_dir.parent.parent  # .../App.app
            candidates.append(bundle.parent / "dashboard.db")
        candidates.append(exe_dir / "dashboard.db")
        candidates.append(app_paths.resource_path("dashboard.db"))
    for src in candidates:
        try:
            if src and src.exists() and src.resolve() != target.resolve():
                import sqlite3
                source = sqlite3.connect(src.resolve().as_uri() + '?mode=ro', uri=True)
                destination = sqlite3.connect(target)
                try:
                    source.backup(destination)
                finally:
                    destination.close()
                    source.close()
                log(f"已从 {src} 导入初始数据库")
                return
        except OSError:
            continue


def start_http_server(port: int):
    """在后台线程启动现有 HTTP 服务，返回 server 实例以便关闭。"""
    import storage
    import settlement
    from http.server import ThreadingHTTPServer
    import app

    # 桌面窗口下放宽 CSP 的 unsafe-eval，pywebview 才能注入 JS API（导出下载桥依赖）。
    app.DESKTOP_MODE = True

    storage.init_storage()
    settlement.init_settlement()
    server = ThreadingHTTPServer((HOST, port), app.DashboardHandler)
    thread = threading.Thread(target=server.serve_forever, name="http-server", daemon=True)
    thread.start()
    return server


def wait_until_ready(port: int, timeout: float = 30.0) -> bool:
    """轮询健康检查，确认服务真正就绪再开窗口。"""
    deadline = time.time() + timeout
    url = f"http://{HOST}:{port}/api/health"
    last_error = None
    while time.time() < deadline:
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception as exc:  # 服务尚未就绪
            last_error = exc
            time.sleep(0.2)
    log(f"本地服务未就绪，最后错误：{last_error!r}")
    return False


class DownloadApi:
    """暴露给前端的 JS 桥：保存导出文件到“下载”目录。"""

    def save_download(self, filename: str, data_b64: str) -> dict:
        name = os.path.basename(filename or "download")
        name = name.replace("/", "_").replace("\\", "_").strip() or "download"
        try:
            data = base64.b64decode(data_b64, validate=False)
        except (binascii.Error, ValueError):
            return {"ok": False, "error": "decode"}
        downloads = Path.home() / "Downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        target = downloads / name
        stem, suffix = target.stem, target.suffix
        index = 1
        while target.exists():
            target = downloads / f"{stem} ({index}){suffix}"
            index += 1
        try:
            with open(target, "wb") as fh:
                fh.write(data)
        except OSError:
            return {"ok": False, "error": "write"}
        log(f"导出文件已保存：{target.name}")
        return {"ok": True, "name": target.name, "path": str(target)}

    def open_download(self, filename: str) -> dict:
        import subprocess
        if not isinstance(filename, str) or Path(filename).name != filename or '/' in filename or '\\' in filename:
            return {'ok': False, 'error': '文件名无效'}
        target = Path.home() / 'Downloads' / filename
        if target.suffix.lower() != '.xlsx' or not target.is_file():
            return {'ok': False, 'error': '找不到账单文件，请检查下载文件夹'}
        try:
            if sys.platform == 'win32':
                os.startfile(str(target))
            else:
                subprocess.run(['open', str(target)], check=True)
        except (OSError, subprocess.SubprocessError):
            return {'ok': False, 'error': '无法打开，请安装Excel或WPS后在下载文件夹打开'}
        return {'ok': True}


def main() -> None:
    _setup_runtime()
    log(f"启动：frozen={app_paths.is_frozen()} 资源根={app_paths.resource_root()} 数据目录={app_paths.data_dir()}")
    _bootstrap_data()
    if '--smoke-test' in sys.argv:
        server = start_http_server(0)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for route in ('/api/health', '/', '/dashboard.js', '/theme.css', '/icons.svg', '/settlement',
                          '/configuration', '/configuration.js', '/configuration.css', '/api/configuration',
                          '/workspace.js', '/workspace.css', '/settlement-penalties',
                          '/penalties.js', '/settlement-penalty-hooks.js', '/api/settlement/penalties'):
                with opener.open(f'http://{HOST}:{server.server_port}{route}', timeout=10) as response:
                    if response.status != 200:
                        raise RuntimeError('应用资源检查失败：' + route)
            log('PACKAGED_SMOKE_TEST_OK')
        finally:
            server.shutdown()
            server.server_close()
        return

    import webview

    try:
        server = start_http_server(0)
        port = server.server_port
        log(f"获得端口 {port}")
    except Exception:
        log("启动 HTTP 服务失败：")
        traceback.print_exc()
        return

    if not wait_until_ready(port):
        log("服务未就绪，放弃打开窗口。")
        try:
            server.shutdown()
        except Exception:
            pass
        return
    log("本地服务已就绪，创建窗口。")

    # 下载桥逻辑由同源静态脚本 web/desktop-bridge.js 加载（页面 CSP 为 script-src 'self'，
    # 无法用 evaluate_js 注入字符串）；这里只暴露 Python 端保存接口 DownloadApi。
    window = webview.create_window(
        APP_TITLE,
        url=f"http://{HOST}:{port}",
        js_api=DownloadApi(),
        width=1440,
        height=900,
        min_size=(1100, 720),
        text_select=True,
    )

    try:
        webview.start(gui='edgechromium' if sys.platform == 'win32' else None,
                      private_mode=False, storage_path=str(app_paths.data_dir() / 'webview'))
    except Exception:
        log("窗口运行异常：")
        traceback.print_exc()
    finally:
        log("窗口已关闭，停止服务。")
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
