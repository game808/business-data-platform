"""Open the local website without a terminal window (macOS launcher helper)."""
import os
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen
from app_paths import source_revision

ROOT = Path(__file__).resolve().parent
URL = 'http://127.0.0.1:8766'
PORT = '8766'


def state():
    """识别平台及其权限接口版本。"""
    try:
        with urlopen(URL + '/api/health', timeout=1) as response:
            result = json.load(response)
        if result.get('ok') is True and result.get('storage') == 'sqlite':
            return 'current' if result.get('sourceRevision') == source_revision() else 'stale'
    except (OSError, ValueError):
        pass
    return 'down'


def stop_stale():
    """只关闭占用本端口的旧版平台，避免双击后仍停留在旧界面。"""
    listing = subprocess.run(['/usr/sbin/lsof', '-tiTCP:' + PORT, '-sTCP:LISTEN'],
                             capture_output=True, text=True)
    for pid in listing.stdout.split():
        subprocess.run(['/bin/kill', pid], check=False)
    for _ in range(20):
        if state() != 'stale':
            return
        time.sleep(.25)
    raise RuntimeError('旧版本平台仍在运行，请手动结束占用 ' + PORT + ' 端口的进程后重试。')


def _clean_environment():
    """去掉沙箱注入的 PYTHONPATH，避免 sitecustomize hook 文件读取后随会话失效。"""
    env = dict(os.environ)
    for name in ('PYTHONPATH', 'WORKBUDDY_EXTRA_PATHS', 'CODEBUDDY_SHELL_PREPEND_PATH'):
        env.pop(name, None)
    return env


def start():
    logs = Path.home() / 'Library' / 'Logs' / 'BusinessDataPlatform'
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / 'startup.log'
    with log_path.open('ab') as log:
        process = subprocess.Popen(
            [sys.executable, '-B', str(ROOT / 'start_web_next.py'), '--host', '127.0.0.1', '--port', PORT, '--no-browser'],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            start_new_session=True, env=_clean_environment(),
        )
    for _ in range(60):
        if state() == 'current':
            return
        if process.poll() is not None:
            raise RuntimeError('平台未能启动，请查看启动日志：' + str(log_path))
        time.sleep(.5)
    raise RuntimeError('平台启动超时，请查看启动日志：' + str(log_path))


def main():
    current = state()
    if current == 'stale':
        stop_stale()
        current = 'down'
    if current == 'down':
        start()
    subprocess.run(['/usr/bin/open', URL + '/next/'], check=True)


if __name__ == '__main__':
    main()
