"""Server-side access rules for the main application and embedded modules."""
import json
from ipaddress import ip_address
from urllib.parse import parse_qs, urlsplit

import account_store as accounts

DASHBOARD_READS = {
    '/rights-workspace', '/api/fixed-dashboards',
    '/api/business-analysis', '/api/calculation-details', '/api/export-summary',
}
OPERATOR_READS = {
    '/finance-center', '/settlement', '/settlement-statements', '/settlement-prices',
    '/settlement-penalties', '/settlement-preview', '/api/datasets', '/api/monthly-datasets', '/api/dataset',
    '/api/deletion-backups', '/api/upload-progress',
    '/api/finance/overview', '/api/finance/history', '/api/finance/version',
    '/api/settlement', '/api/settlement/statements', '/api/settlement/statement-export',
    '/api/settlement/prices', '/api/settlement/penalties', '/api/settlement/payouts',
    '/api/settlement/voucher', '/api/settlement/preview',
}
OPERATOR_WRITES = {
    '/api/upload', '/api/manual-entry', '/api/refund-review', '/api/datasets/delete',
    '/api/deletion-backups/restore', '/api/settlement', '/api/settlement/channel-company',
    '/api/settlement/prices', '/api/settlement/prices/delete', '/api/settlement/prices/restore',
    '/api/settlement/penalties', '/api/settlement/payouts', '/api/settlement/recognize',
    '/api/settlement/voucher',
}
PUBLIC_WRITES = {'/api/auth/login', '/api/auth/setup'}


class AccountAccess:
    def _session_token(self):
        return accounts.token_from_cookie(self.headers.get('Cookie'))

    def _authorize(self, method, path):
        self.account = accounts.current(self._session_token())
        if not self.account:
            self.close_connection = True
            self._error(401, '请先登录')
            return False
        role = self.account['role']
        if role == 'admin' or path in {'/api/auth/logout', '/api/auth/password'}:
            return True
        sections = self.account['sections']
        if path == '/api/rights-profit':
            return ('/rights' in sections and (method == 'GET' or role == 'operator')) or self._section_denied()
        if path == '/api/rights-forecast':
            return ('/rights' in sections and (method == 'GET' or role == 'operator')) or self._section_denied()
        if method == 'GET' and path == '/api/ui-info':
            return True
        if method == 'GET' and path in DASHBOARD_READS:
            if path == '/rights-workspace':
                return '/rights' in sections or self._section_denied()
            business_type = parse_qs(urlsplit(self.path).query).get('businessType', [''])[0]
            section = accounts.BUSINESS_SECTIONS.get(business_type)
            if section:
                return section in sections or self._section_denied()
            return True  # The endpoint validates unknown or missing business types.
        if role == 'operator':
            if method == 'GET' and path in OPERATOR_READS:
                if path == '/api/upload-progress':
                    return '/upload' in sections or self._section_denied()
                section = '/finance' if path.startswith(('/finance', '/settlement', '/api/finance/', '/api/settlement')) else '/history'
                return section in sections or self._section_denied()
            if method == 'POST' and path in OPERATOR_WRITES:
                if path in {'/api/upload', '/api/manual-entry'}:
                    return '/upload' in sections or self._section_denied()
                if path == '/api/refund-review':
                    return '/rights' in sections or self._section_denied()
                section = '/finance' if path.startswith('/api/settlement') else '/history'
                return section in sections or self._section_denied()
            if method == 'DELETE' and path == '/api/dataset':
                return '/history' in sections or self._section_denied()
        return self._section_denied()

    def _section_denied(self):
        self.close_connection = True
        self._error(403, '当前账号没有此操作权限')
        return False

    def _auth_status(self):
        account = accounts.current(self._session_token())
        setup = not account and ip_address(self.client_address[0]).is_loopback and accounts.needs_setup()
        self._json(200, {'account': account, 'setup': setup,
                         'setupFile': str(accounts.setup_path().resolve()) if setup else None})

    def _auth_cookie(self, token=''):
        lifetime = accounts.SESSION_SECONDS if token else 0
        self._send(200, b'{"ok":true}', 'application/json; charset=utf-8', {
            'Set-Cookie': f'{accounts.COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={lifetime}',
        })

    def _handle_auth_post(self, path, payload):
        body = json.loads(payload)
        if not isinstance(body, dict):
            raise ValueError('请求格式无效')
        try:
            if path == '/api/auth/setup':
                if not ip_address(self.client_address[0]).is_loopback:
                    raise PermissionError('请在运行平台的电脑上完成初始化')
                self._auth_cookie(accounts.setup(body))
            elif path == '/api/auth/login':
                self._auth_cookie(accounts.login(body, self._session_token()))
            elif path == '/api/auth/logout':
                accounts.logout(self._session_token())
                self._auth_cookie()
            elif path == '/api/auth/password':
                self._auth_cookie(accounts.change_password(self.account, body))
            elif path in {'/api/auth/accounts/create', '/api/auth/accounts/update'}:
                accounts.save_account(self.account, body, create=path.endswith('/create'))
                self._json(200, {'ok': True})
            else:
                self._error(404, '接口不存在')
        except accounts.TooManyAttempts:
            self._error(429, '尝试次数过多，请稍后再试')
        except PermissionError as exc:
            self._error(403, str(exc))
