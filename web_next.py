"""Primary web UI and the shared embedded business modules."""
from mimetypes import guess_type
from pathlib import Path
from urllib.parse import unquote, urlparse, parse_qs
from app_paths import resource_root

SOURCE_SUFFIXES = {'.ts', '.tsx', '.css', '.json', '.html'}


def frontend_is_stale(root=None):
    """前端源码是否比 dist 构建产物新；为真说明当前运行的是旧界面。"""
    root = Path(root or resource_root())
    frontend = root / 'frontend-next'
    source, bundle = frontend / 'src', frontend / 'dist' / 'index.html'
    if not source.is_dir() or not bundle.is_file():
        return False
    built = bundle.stat().st_mtime
    candidates = [path for path in source.rglob('*') if path.is_file() and path.suffix in SOURCE_SUFFIXES]
    candidates += [path for path in (frontend / 'package.json', frontend / 'vite.config.ts') if path.is_file()]
    return any(path.stat().st_mtime > built for path in candidates)


def serve_next(handler, path):
    if path in {'/', '/index.html'}:
        if parse_qs(urlparse(handler.path).query).get('next') == ['1']:
            target = resource_root() / 'web' / 'rights-workspace.html'
            handler._send(200, target.read_bytes(), 'text/html; charset=utf-8')
            return True
        handler._send(302, b'', 'text/plain', {'Location': '/next/#/'})
        return True
    if path in {'/next-module.js','/next-module.css'}:
        target=resource_root() / 'web' / path[1:]
        handler._send(200,target.read_bytes(),'text/javascript; charset=utf-8' if path.endswith('.js') else 'text/css; charset=utf-8')
        return True
    if path == '/next':
        handler._send(302, b'', 'text/plain', {'Location': '/next/'})
        return True
    if not path.startswith('/next/'):
        return False
    root = (resource_root() / 'frontend-next' / 'dist').resolve()
    relative = unquote(path[len('/next/'):]) or 'index.html'
    target = (root / relative).resolve()
    if not target.is_relative_to(root) or target.suffix not in {'.html', '.js', '.css', '.svg', '.png', '.ico', '.woff', '.woff2'}:
        handler._error(404, '找不到网页资源')
        return True
    if not target.is_file():
        handler._error(404, '网页资源不存在，请先构建网页版')
        return True
    mime = 'text/javascript' if target.suffix == '.js' else guess_type(target.name)[0] or 'application/octet-stream'
    if target.suffix in {'.html', '.js', '.css'}:
        mime += '; charset=utf-8'
    handler._send(200, target.read_bytes(), mime)
    return True


def embed_module_html(payload, request_path):
    """Load the theme bridge on standalone and embedded module pages."""
    embedded = parse_qs(urlparse(request_path).query).get('next') == ['1']
    if not embedded and b'href="/theme.css"' not in payload:
        return payload
    text = payload.decode('utf-8')
    assets = '<script defer src="/next-module.js"></script>'
    if embedded:
        text = text.replace('<script type="module" src="/dashboard.js"></script>', '<script defer src="/dashboard.js"></script>')
        text = text.replace('<html', '<html data-next-embedded="1"', 1)
        assets = '<link rel="stylesheet" href="/next-module.css">' + assets
    if '</head>' in text:
        text = text.replace('</head>', assets + '</head>', 1)
    else:
        text = text.replace('</html>', assets + '</html>', 1)
    return text.encode('utf-8')
