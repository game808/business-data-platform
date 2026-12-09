"""Web platform launcher."""
import argparse
import os
import sys
import threading
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path
if not os.environ.get('DASHBOARD_DB') and not os.environ.get('DASHBOARD_DATA_DIR') and sys.platform=='darwin':
    previous=Path.home()/'Library'/'Application Support'/'数据分析平台'
    if (previous/'dashboard.db').is_file():os.environ['DASHBOARD_DATA_DIR']=str(previous)
import app
import account_store
import settlement
from storage import init_storage
from web_next import frontend_is_stale


def main():
    parser=argparse.ArgumentParser(description='经营分析平台')
    parser.add_argument('--host',default=os.environ.get('DASHBOARD_HOST','127.0.0.1'))
    parser.add_argument('--port',type=int,default=int(os.environ.get('DASHBOARD_PORT','8766')))
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    root=Path(__file__).parent
    if not (root/'frontend-next'/'dist'/'index.html').is_file():
        raise SystemExit(
            '前端构建产物缺失：frontend-next/dist/index.html 不存在。\n'
            '请在项目目录执行一次构建后重新启动：\n'
            '  cd frontend-next\n'
            '  npm install     # 首次需要\n'
            '  npm run build\n'
            '（构建产物不进版本库，克隆或清理后都需要重新构建。）'
        )
    if frontend_is_stale(root):
        print('提示：frontend-next/src 比 dist 构建产物新，当前打开的是旧界面。',file=sys.stderr,flush=True)
        print('      请先执行 cd frontend-next && npm run build，再重启本服务。',file=sys.stderr,flush=True)
    init_storage();settlement.init_settlement();account_store.initialize()
    try:
        server=ThreadingHTTPServer((args.host,args.port),app.DashboardHandler)
    except OSError:
        raise SystemExit(f'端口 {args.port} 已被占用，请关闭占用该端口的服务或使用 --port 指定其他端口。')
    url=f'http://{args.host}:{server.server_port}/next/'
    print('平台入口：'+url,flush=True)
    from storage import DB_PATH
    print('数据文件：'+str(DB_PATH),flush=True)
    print('按 Ctrl+C 停止服务。',flush=True)
    if not args.no_browser:threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
