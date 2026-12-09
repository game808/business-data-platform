"""带登录态的 UI 冒烟：复制真实库到临时目录 → 起服务 → 无头 Chrome 逐页加载 → 收集控制台错误。

用法：python3 -B scripts/smoke_ui.py [--port 8899]
退出码 0 表示所有页面无 JavaScript 错误；非 0 时打印每个页面的错误明细。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
NODE = os.environ.get('SMOKE_NODE') or '/Users/laoqiu/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/node/bin/node'
PAGES = [
    ('首页', '/next/#/'),
    ('权益产品', '/next/#/rights'),
    ('权益产品·退费核对', '/next/#/rights?tab=refund'),
    ('权益产品·留存分析', '/next/#/rights?tab=retention'),
    ('权益产品·利润预估', '/next/#/rights?tab=profit'),
    ('青海话费', '/next/#/qinghai'),
    ('小额话费', '/next/#/micro'),
    ('客户经理话费', '/next/#/manager'),
    ('结算中心', '/next/#/finance'),
    ('配置中心', '/next/#/configuration'),
    ('上传数据', '/next/#/upload'),
    ('历史数据', '/next/#/history'),
    ('账号设置', '/next/#/account'),
]
CDP_CLIENT = r'''
const pages = JSON.parse(process.env.SMOKE_PAGES);
const cookie = process.env.SMOKE_COOKIE;
const port = process.env.SMOKE_CDP_PORT;
const errors = [];
function targetUrl(){return `http://127.0.0.1:${port}/json/new?about:blank`;}
async function createTarget(){
  const response = await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, {method:'PUT'});
  return response.json();
}
function connect(wsUrl){
  return new Promise((resolve, reject) => {
    const socket = new WebSocket(wsUrl);
    let id = 0; const pending = new Map(); const listeners = [];
    socket.addEventListener('message', event => {
      const message = JSON.parse(event.data);
      if (message.id && pending.has(message.id)) { pending.get(message.id)(message); pending.delete(message.id); return; }
      listeners.forEach(fn => fn(message));
    });
    socket.addEventListener('open', () => resolve({
      send(method, params = {}) {
        const messageId = ++id;
        return new Promise(res => { pending.set(messageId, res); socket.send(JSON.stringify({id: messageId, method, params})); });
      },
      on(fn){ listeners.push(fn); },
      close(){ socket.close(); },
    }));
    socket.addEventListener('error', reject);
  });
}
(async () => {
  const target = await createTarget();
  const client = await connect(target.webSocketDebuggerUrl);
  let collected = [];
  const requests = new Map();
  let warnings = [];
  client.on(message => {
    if (message.method === 'Runtime.exceptionThrown') {
      const detail = message.params.exceptionDetails || {};
      collected.push('未捕获异常：' + ((detail.exception && (detail.exception.description || detail.exception.value)) || detail.text));
    }
    if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') {
      collected.push('console.error：' + message.params.args.map(arg => arg.value || arg.description || '').join(' ').slice(0, 300));
    }
    if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') {
      warnings.push('日志错误：' + String(message.params.entry.text).slice(0, 200));
    }
    if (message.method === 'Network.responseReceived' && message.params.response.status >= 400) {
      collected.push('HTTP ' + message.params.response.status + '：' + message.params.response.url.replace(/^http:\/\/[^/]+/, '').slice(0, 160));
    }
    if (message.method === 'Network.requestWillBeSent') {
      requests.set(message.params.requestId, message.params.request.url);
    }
    if (message.method === 'Network.loadingFailed' && !message.params.canceled) {
      const text = String(message.params.errorText || '');
      const where = String(requests.get(message.params.requestId) || '').replace(/^http:\/\/[^/]+/, '').slice(0, 160);
      const line = '请求失败：' + text.slice(0, 90) + ' → ' + where;
      if (/ERR_CONNECTION_RESET|ERR_ABORTED|ERR_SOCKET_NOT_CONNECTED|ERR_EMPTY_RESPONSE|ERR_NETWORK_CHANGED/.test(text)) warnings.push(line); else collected.push(line);
    }
  });
  await client.send('Runtime.enable');
  await client.send('Log.enable');
  await client.send('Network.enable');
  await client.send('Page.enable');
  const [host, portText] = (process.env.SMOKE_HOST || '127.0.0.1:0').split(':');
  await client.send('Network.setCookie', {name: cookie.split('=')[0], value: cookie.slice(cookie.indexOf('=') + 1), domain: host, path: '/', httpOnly: true});
  for (const [label, path] of pages) {
    collected = [];
    warnings = [];
    await client.send('Page.navigate', {url: 'http://' + process.env.SMOKE_HOST + path});
    await new Promise(res => setTimeout(res, Number(process.env.SMOKE_WAIT || 3800)));
    if (collected.length) errors.push({label, path, messages: [...new Set(collected)]});
    console.log('  已加载 ' + label + (collected.length ? '（有错误）' : warnings.length ? '（有取消请求）' : ''));
  }
  // 头像菜单必须真的可见且在最上层（历史上被侧栏层叠上下文盖住过）
  await client.send('Page.navigate', {url: 'http://' + process.env.SMOKE_HOST + '/next/#/'});
  await new Promise(res => setTimeout(res, 3200));
  await client.send('Runtime.evaluate', {expression: `(()=>{
    const toggle=document.querySelector('.mobile-nav-toggle');
    const btn=document.querySelector('.sidebar-profile');
    if(btn&&btn.getBoundingClientRect().x<0&&toggle)toggle.click();
    return true;
  })()`});
  await new Promise(res => setTimeout(res, 400));
  await client.send('Runtime.evaluate', {expression: `document.querySelector('.sidebar-profile')?.click()`});
  await new Promise(res => setTimeout(res, 500));
  const probe = await client.send('Runtime.evaluate', {expression: `(()=>{
    const menu=document.querySelector('.sidebar-account-menu');
    if(!menu) return JSON.stringify({ok:false,reason:'菜单没有出现'});
    const r=menu.getBoundingClientRect();
    const top=document.elementFromPoint(Math.round(r.x+r.width/2),Math.round(r.y+r.height/2));
    const inside=r.width>100&&r.height>60&&r.bottom<=window.innerHeight+1&&r.right<=window.innerWidth+1;
    return JSON.stringify({ok:inside&&!!top&&menu.contains(top),reason:inside?'':'菜单超出视口',w:Math.round(r.width),h:Math.round(r.height)});
  })()`, returnByValue: true});
  const menuState = JSON.parse(probe.result.result.value || '{}');
  if (!menuState.ok) errors.push({label: '账号菜单', path: '/next/#/', messages: ['头像菜单不可见：' + (menuState.reason || '未知')]});
  console.log(JSON.stringify({errors}, null, 2));
  client.close();
  await fetch(`http://127.0.0.1:${port}/json/close/${target.id}`);
  process.exit(0);
})().catch(error => { console.error(String(error)); process.exit(1); });
'''


def prepare_data_dir() -> Path:
    temp = Path(tempfile.mkdtemp(prefix='smoke-ui-'))
    folder = Path(os.path.expanduser('~/Library/Application Support/数据分析平台'))
    source = folder / 'dashboard.db'
    if source.is_file():
        # 连同 WAL/SHM 一起复制，否则最近写入的数据可能还留在 wal 里，冒烟会看到旧数据
        shutil.copy2(source, temp / 'dashboard.db')
        for suffix in ('-wal', '-shm'):
            sidecar = folder / ('dashboard.db' + suffix)
            # WAL/SHM 在写入过程中可能瞬时消失，复制失败时忽略即可
            try:
                if sidecar.is_file():
                    shutil.copy2(sidecar, temp / ('dashboard.db' + suffix))
            except OSError:
                pass
    os.environ['DASHBOARD_DATA_DIR'] = str(temp)
    sys.path.insert(0, str(ROOT))
    import storage
    import account_store
    storage.DB_PATH = temp / 'dashboard.db'
    storage.init_storage()
    # 账号存在独立的 *.auth.sqlite3 里，必须通过 account_store 建号，写 dashboard.db 无效
    account_store.initialize()
    with account_store.connect() as db:
        db.execute('DELETE FROM sessions')
        db.execute('DELETE FROM accounts')
        db.execute('INSERT INTO accounts (username,password,role,enabled,sections) VALUES (?,?,?,1,?)',
                   ('smoke', account_store.password_hash('smoke-pass-123'), 'admin', None))
    return temp


def login(port: int) -> str:
    request = urllib.request.Request(
        f'http://127.0.0.1:{port}/api/auth/login',
        data=json.dumps({'username': 'smoke', 'password': 'smoke-pass-123'}).encode(),
        headers={'Content-Type': 'application/json', 'X-Dashboard-Request': '1'}, method='POST')
    with urllib.request.urlopen(request, timeout=10) as response:
        cookie = response.headers.get('Set-Cookie') or ''
    if '=' not in cookie:
        raise SystemExit('登录失败：没有拿到会话 Cookie')
    return cookie.split(';')[0]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8899)
    parser.add_argument('--cdp-port', type=int, default=9223)
    args = parser.parse_args()
    if not Path(CHROME).is_file():
        raise SystemExit('未找到 Chrome，无法执行带登录态的 UI 冒烟')
    print('· 准备临时数据目录…', flush=True)
    temp = prepare_data_dir()
    print('  完成:', temp, flush=True)
    env = {**os.environ, 'DASHBOARD_DATA_DIR': str(temp), 'DASHBOARD_PORT': str(args.port)}
    server_log = Path(temp) / 'server.log'
    server_handle = server_log.open('w')
    server = subprocess.Popen([sys.executable, '-B', 'start_web_next.py', '--no-browser', '--port', str(args.port)],
                              cwd=str(ROOT), env=env, stdout=server_handle, stderr=subprocess.STDOUT, text=True)
    print('· 启动服务与无头 Chrome…', flush=True)
    profile = Path(tempfile.mkdtemp(prefix='smoke-chrome-'))
    chrome = subprocess.Popen([CHROME, '--headless=new', f'--remote-debugging-port={args.cdp_port}',
                               f'--user-data-dir={profile}', '--no-first-run', '--no-default-browser-check',
                               '--disable-gpu', '--disable-dev-shm-usage', 'about:blank'],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        cookie = ''
        for _ in range(80):
            if server.poll() is not None:
                break
            try:
                health = urllib.request.Request(f'http://127.0.0.1:{args.port}/api/health',
                                                headers={'X-Dashboard-Request': '1'})
                urllib.request.urlopen(health, timeout=2).read()
                cookie = login(args.port)
                break
            except Exception:
                time.sleep(0.5)
        if not cookie:
            print('服务未能就绪，日志如下：', flush=True)
            print(server_log.read_text()[-3000:], flush=True)
            return 2
        for _ in range(40):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{args.cdp_port}/json/version', timeout=2).read()
                break
            except Exception:
                time.sleep(0.25)
        print('· 已登录，开始逐页加载…', flush=True)
        script = Path(temp) / 'cdp-smoke.mjs'
        script.write_text(CDP_CLIENT)
        result = subprocess.run([NODE, str(script)], cwd=str(ROOT), capture_output=True, text=True, timeout=180,
                                env={**os.environ, 'SMOKE_PAGES': json.dumps(PAGES), 'SMOKE_COOKIE': cookie,
                                     'SMOKE_HOST': f'127.0.0.1:{args.port}', 'SMOKE_CDP_PORT': str(args.cdp_port)})
        if result.returncode != 0:
            print(result.stdout[-4000:]); print(result.stderr[-2000:]); return 3
        payload = json.loads(result.stdout[result.stdout.index('{'):])
        failures = payload.get('errors') or []
        if not failures:
            print(f'UI 冒烟通过：{len(PAGES)} 个页面无 JavaScript 错误')
            return 0
        print('服务端日志尾部：', flush=True)
        print(server_log.read_text()[-1500:], flush=True)
        for item in failures:
            print(f'✗ {item["label"]}（{item["path"]}）')
            for message in item['messages']:
                print('   ', message)
        return 1
    finally:
        chrome.terminate(); server.terminate()
        try:
            server_handle.close()
        except Exception:
            pass
        for process in (chrome, server):
            try:
                process.wait(timeout=5)
            except Exception:
                process.kill()


if __name__ == '__main__':
    raise SystemExit(main())
