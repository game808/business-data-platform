"""Browser-only preview launcher; existing app and default URL stay available."""
import argparse
import os
import sys
import threading
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path
# Reuse the established desktop data directory when no explicit override exists.
if not os.environ.get('DASHBOARD_DB') and not os.environ.get('DASHBOARD_DATA_DIR') and sys.platform=='darwin':
    previous=Path.home()/'Library'/'Application Support'/'数据分析平台'
    if (previous/'dashboard.db').is_file():os.environ['DASHBOARD_DATA_DIR']=str(previous)
import app
import settlement
from storage import init_storage


def main():
    parser=argparse.ArgumentParser(description='新网页版预览')
    parser.add_argument('--port',type=int,default=8766)
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    if not (Path(__file__).parent/'frontend-next'/'dist'/'index.html').is_file():
        raise SystemExit('请先构建 frontend-next，再启动新网页版。')
    init_storage();settlement.init_settlement()
    try:
        server=ThreadingHTTPServer(('127.0.0.1',args.port),app.DashboardHandler)
    except OSError:
        raise SystemExit(f'端口 {args.port} 已被占用，请关闭旧预览服务或使用 --port 指定其他端口。')
    url=f'http://127.0.0.1:{server.server_port}/next/'
    print('平台入口：'+url,flush=True)
    from storage import DB_PATH
    print('数据文件：'+str(DB_PATH),flush=True)
    print('按 Ctrl+C 停止服务。',flush=True)
    if not args.no_browser:threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
